from allauth.account.models import EmailAddress
from allauth.account.signals import email_changed, email_confirmed, user_signed_up
from django.conf import settings
from django.dispatch import receiver

from billing.services import grant_credits


def grant_signup_credits_once(user) -> bool:
    """Free credits once per account, and only for a verified email (stops throwaway-address farming).
    Idempotency key makes repeat signals (re-verification, Google + email) a no-op."""
    verified = EmailAddress.objects.filter(user=user, verified=True).exists()
    if not verified and settings.ACCOUNT_EMAIL_VERIFICATION != "none":
        return False
    from accounts.services import uses_retired_email

    if uses_retired_email(user):
        return False  # this address already belonged to an account (and its free credits) before
    return grant_credits(user, settings.FREE_SIGNUP_CREDITS, "signup_grant", idempotency_key=f"signup_grant:{user.pk}")


@receiver(user_signed_up)
def on_signed_up(sender, request, user, **kwargs) -> None:
    # Google signups arrive with a provider-verified email; email signups wait for confirmation.
    grant_signup_credits_once(user)


@receiver(email_confirmed)
def on_email_confirmed(sender, request, email_address, **kwargs) -> None:
    grant_signup_credits_once(email_address.user)


@receiver(email_changed)
def on_email_changed(sender, request, user, from_email_address, to_email_address, **kwargs) -> None:
    # The replaced address can't be used to sign up again for another free credit.
    from accounts.services import retire_email

    if from_email_address is not None and from_email_address.verified:
        retire_email(from_email_address.email)
