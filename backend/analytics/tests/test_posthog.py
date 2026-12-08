"""PostHog forwarding: off without a key, server-side only, no personal data, never breaks the product."""

import httpx
import pytest
from django.db import transaction

from analytics import posthog
from analytics.models import AnalyticsEvent
from analytics.services import track


@pytest.fixture
def sent(monkeypatch, settings):
    settings.POSTHOG_API_KEY = "phc_test"
    settings.POSTHOG_HOST = "https://eu.i.posthog.com"
    calls = []

    def fake_post(url, json, **kw):
        calls.append((url, json))
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    return calls


def test_nothing_is_sent_without_a_key(db, settings, monkeypatch):
    settings.POSTHOG_API_KEY = ""
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("sent without a key"))
    track("pricing_viewed", props={"source": "landing"}, source="client", path="/pricing")
    assert AnalyticsEvent.objects.count() == 1  # our own record is unaffected


def test_events_go_out_cleaned_and_pseudonymous(user, sent, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        track("first_research_started", user=user, props={"depth": "standard", "idea": "my secret idea text"})
    ((url, body),) = sent
    assert url == "https://eu.i.posthog.com/i/v0/e/"
    assert body["event"] == "first_research_started" and body["api_key"] == "phc_test"
    assert body["distinct_id"].startswith("u_") and str(user.pk) not in body["distinct_id"]
    assert user.email not in str(body)
    props = body["properties"]
    assert props["depth"] == "standard" and "idea" not in props  # free text never leaves (clean_props)
    assert props["$geoip_disable"] is True and props["$process_person_profile"] is True
    assert "$ip" not in props


def test_anonymous_events_create_no_person(db, sent, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        track("pricing_viewed", props={"source": "landing"}, source="client", path="/pricing")
    body = sent[0][1]
    assert body["distinct_id"] == "anonymous" and body["properties"]["$process_person_profile"] is False


def test_a_rolled_back_action_sends_nothing(user, sent, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        try:
            with transaction.atomic():
                track("purchase_completed", user=user, props={"pack": "starter"})
                raise RuntimeError("payment step failed")
        except RuntimeError:
            pass
    assert sent == []


def test_posthog_being_down_never_breaks_anything(user, settings, monkeypatch, django_capture_on_commit_callbacks):
    settings.POSTHOG_API_KEY = "phc_test"

    def down(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "post", down)
    with django_capture_on_commit_callbacks(execute=True):
        track("report_viewed", user=user, props={"tab": "overview"})
    assert AnalyticsEvent.objects.filter(name="report_viewed").exists()


def test_same_user_same_id_different_users_different_ids(settings):
    settings.LAB_HASH_KEY = "k"
    assert posthog.distinct_id(1) == posthog.distinct_id(1) != posthog.distinct_id(2)
    assert posthog.distinct_id(None) == "anonymous"
