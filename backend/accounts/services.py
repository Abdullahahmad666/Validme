from django.db import transaction

from accounts.models import ApiKey, User

MAX_ACTIVE_API_KEYS = 10


class TooManyApiKeys(Exception):
    pass


@transaction.atomic
def issue_api_key(user: User, name: str, scopes: list[str] | None = None) -> tuple[ApiKey, str]:
    User.objects.select_for_update().filter(pk=user.pk).first()  # serialize concurrent creates for the cap
    if ApiKey.objects.filter(user=user, revoked=False).count() >= MAX_ACTIVE_API_KEYS:
        raise TooManyApiKeys(f"You can have at most {MAX_ACTIVE_API_KEYS} active API keys.")
    return ApiKey.issue(user, name, scopes)


def notify_write_scopes(key: ApiKey, added: list[str]) -> None:
    """Email the account owner when a key gains a scope that can change data, so an unexpected change is noticed.
    The email names the key (name and prefix, never the key) and how to undo it."""
    import logging

    from django.conf import settings
    from django.core.mail import send_mail

    from accounts.scopes import SCOPES

    if not added or not key.user.email:
        return
    brand = settings.VALIDME_BRAND
    lines = "\n".join(f"- {SCOPES[s]}" for s in added)
    body = (
        f"Your {brand} API key “{key.name}” ({key.prefix}…) can now:\n{lines}\n\n"
        "If you didn't do this, open Settings → API keys, remove the permission or revoke the key, and change your password.\n"
        f"{settings.FRONTEND_URL.rstrip('/')}/settings\n"
    )
    try:
        send_mail(f"An API key can now change data ({brand})", body, settings.DEFAULT_FROM_EMAIL, [key.user.email])
    except Exception:  # noqa: BLE001 - never fail the change because the email couldn't be sent
        logging.getLogger(__name__).warning("api key permission email could not be sent")


def revoke_api_key(key: ApiKey) -> None:
    key.revoked = True
    key.save(update_fields=["revoked"])


# --- Account deletion ----------------------------------------------------------------------------


class ResearchStillRunning(Exception):
    pass


def email_fingerprint(email: str) -> str:
    """HMAC of the normalised address. Survives as the only trace of a deleted account (see RetiredEmail)."""
    import hashlib
    import hmac

    from django.conf import settings

    key = (settings.LAB_HASH_KEY or settings.SECRET_KEY).encode()
    return hmac.new(key, b"deleted-email|" + email.strip().lower().encode(), hashlib.sha256).hexdigest()


def retire_email(email: str) -> None:
    from accounts.models import RetiredEmail

    if email:
        RetiredEmail.objects.get_or_create(fingerprint=email_fingerprint(email))


def uses_retired_email(user: User) -> bool:
    """True when any of this user's addresses belonged to another account before (deleted, or changed away from)."""
    from allauth.account.models import EmailAddress

    from accounts.models import RetiredEmail

    emails = {user.email, *EmailAddress.objects.filter(user=user).values_list("email", flat=True)}
    prints = [email_fingerprint(e) for e in emails if e]
    return RetiredEmail.objects.filter(fingerprint__in=prints).exists()


def delete_account(user: User) -> None:
    """Delete the account and everything it owns (projects, evidence, reports, watches, Lab pages and their
    responses, API keys, ledger). Refused while research is running. An active paid plan is revoked at Polar
    first, so a deleted account is never billed again; if Polar can't be reached nothing is deleted."""
    from allauth.account.models import EmailAddress

    from billing.models import Subscription
    from billing.providers import polar
    from research.models import ResearchJob

    if ResearchJob.objects.filter(project__owner=user, status__in=(ResearchJob.Status.PENDING, ResearchJob.Status.RUNNING)).exists():
        raise ResearchStillRunning("Wait for your running research to finish, then delete your account.")
    billable = Subscription.objects.filter(user=user, status__in=("on_trial", "active", "past_due", "unpaid"))
    for sub in billable:
        polar.revoke_subscription(sub.provider_subscription_id)  # raises ProviderUnavailable: nothing deleted
    emails = {user.email, *EmailAddress.objects.filter(user=user).values_list("email", flat=True)}
    with transaction.atomic():
        for e in emails:
            retire_email(e)
        user.delete()
