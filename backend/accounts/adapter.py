from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.core import context
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django import forms

from accounts.models import User

EMAIL_MANAGE_PATH = "/account/email"


def release_pending(email: str, keep_user_id=None) -> None:
    """Drop other accounts' *pending* (unverified, non-primary) claims on an address. A pending change proves
    nothing, so it must never stop the address's real owner from signing up, or from adding it themselves."""
    qs = EmailAddress.objects.filter(email__iexact=email, verified=False, primary=False)
    if keep_user_id is not None:
        qs = qs.exclude(user_id=keep_user_id)
    qs.delete()


class AccountAdapter(DefaultAccountAdapter):
    def clean_email(self, email: str) -> str:
        email = super().clean_email(email)
        request = context.request
        user = getattr(request, "user", None)
        signed_in = user is not None and user.is_authenticated
        release_pending(email, keep_user_id=user.pk if signed_in else None)
        # Changing the sign-in email: refuse an address another account uses (its sign-in address, or one it has
        # verified). Otherwise allauth would send that owner a link that attaches their address elsewhere. Signup
        # already says an address is taken, so this reveals nothing new. Only on the add-email endpoint, so other
        # forms (password reset, social connect) behave as allauth intends.
        if signed_in and request.path.rstrip("/").endswith(EMAIL_MANAGE_PATH):
            taken = (
                User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
                or EmailAddress.objects.filter(email__iexact=email, verified=True).exclude(user_id=user.pk).exists()
            )
            if taken:
                raise forms.ValidationError("Another account already uses this email.")
        return email


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def authenticate_by_email(self, sociallogin):
        """ "Continue with Google" signs into an existing account only through an address that account has
        *verified*. allauth's default falls back to unverified addresses, which would let someone who merely added
        your address as a pending change receive your Google sign-in (and your data)."""
        emails = [e.email for e in sociallogin.email_addresses if e.verified]
        for email in emails:
            if not self.can_authenticate_by_email(sociallogin, email):
                continue
            match = EmailAddress.objects.filter(email__iexact=email, verified=True).select_related("user").first()
            if match is not None and match.user.is_active:
                return match.user, email
        return None
