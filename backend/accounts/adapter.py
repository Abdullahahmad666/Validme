from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from allauth.core import context
from django import forms

from accounts.models import User


class AccountAdapter(DefaultAccountAdapter):
    def clean_email(self, email: str) -> str:
        """Changing the sign-in email: refuse an address another account already uses. Otherwise allauth would
        send that account's owner a confirmation link that attaches their address to someone else's account.
        (Signup already says an address is taken, so this reveals nothing new.)"""
        email = super().clean_email(email)
        request = context.request
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            taken = (
                User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
                or EmailAddress.objects.filter(email__iexact=email).exclude(user_id=user.pk).exists()
            )
            if taken:
                raise forms.ValidationError("Another account already uses this email.")
        return email
