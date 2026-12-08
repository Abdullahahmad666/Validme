"""Forward recorded product events to PostHog (optional; set POSTHOG_API_KEY).

Only what's already in our own analytics table goes out: the event name, its cleaned props (short slugs and
numbers, never free text or email), the page path and the time. No cookies, no browser script, no IP address
(GeoIP is turned off), and no user identity: signed-in users get a pseudonymous id (a keyed hash of the account
number) so funnels work, and anonymous events create no person profile in PostHog.
"""

from __future__ import annotations

import hashlib
import hmac
import logging

import httpx
from celery import shared_task
from django.conf import settings

logger = logging.getLogger(__name__)


def enabled() -> bool:
    return bool(settings.POSTHOG_API_KEY)


def distinct_id(user_id: int | None) -> str:
    if user_id is None:
        return "anonymous"
    key = (settings.LAB_HASH_KEY or settings.SECRET_KEY).encode()
    return "u_" + hmac.new(key, f"posthog-user|{user_id}".encode(), hashlib.sha256).hexdigest()[:24]


def payload(name: str, user_id: int | None, props: dict, source: str, path: str, timestamp: str) -> dict:
    return {
        "api_key": settings.POSTHOG_API_KEY,
        "event": name,
        "distinct_id": distinct_id(user_id),
        "timestamp": timestamp,
        "properties": {
            **props,
            "source": source,
            "path": path or None,
            "$geoip_disable": True,  # we never send an IP; don't geolocate ours either
            "$process_person_profile": user_id is not None,  # anonymous events stay personless
            "$lib": "validme-server",
        },
    }


@shared_task(ignore_result=True, max_retries=2, default_retry_delay=60)
def send_event(name: str, user_id: int | None, props: dict, source: str, path: str, timestamp: str) -> None:
    try:
        resp = httpx.post(
            f"{settings.POSTHOG_HOST.rstrip('/')}/i/v0/e/",
            json=payload(name, user_id, props, source, path, timestamp),
            timeout=5,
            trust_env=False,
        )
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else type(exc).__name__
        logger.warning("posthog event %s not sent: %s", name, status)  # best-effort: never breaks the product
