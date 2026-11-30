"""Changing the sign-in email (allauth change-email flow) and deleting the account."""

import json

import pytest
from allauth.account.models import EmailAddress
from django.core import mail
from django.test import Client
from rest_framework.test import APIClient

from accounts.models import ApiKey, RetiredEmail, User
from accounts.services import email_fingerprint, issue_api_key
from accounts.signals import grant_signup_credits_once
from accounts.tests.test_auth import SIGNUP, VERIFY, post_json, verification_key_from_outbox
from billing.models import Purchase, Subscription, UsageTransaction
from billing.providers import polar
from projects.models import Project
from research.models import ResearchJob

EMAILS = "/_allauth/browser/v1/account/email"
PASSWORD = "a-strong-pass-123"


@pytest.fixture(autouse=True)
def _fresh_rate_limits():
    """allauth rate-limits verification emails per address/IP in the cache; keep tests independent."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def member(db, settings):
    """A signed-up, verified email account with a browser session."""
    settings.FREE_SIGNUP_CREDITS = 1
    c = Client()
    assert post_json(c, SIGNUP, {"email": "old@example.com", "password": PASSWORD}).status_code == 200
    assert post_json(c, VERIFY, {"key": verification_key_from_outbox()}).status_code == 200
    mail.outbox.clear()
    return c, User.objects.get(email="old@example.com")


# --- Change email ------------------------------------------------------------------------------


def test_change_email_takes_effect_only_after_the_new_address_is_verified(member):
    c, user = member
    r = post_json(c, EMAILS, {"email": "new@example.com"})
    assert r.status_code == 200, r.content
    listed = {e["email"]: e for e in r.json()["data"]}
    assert listed["new@example.com"]["verified"] is False and listed["old@example.com"]["primary"] is True
    user.refresh_from_db()
    assert user.email == "old@example.com"  # still signs in with the old address
    assert mail.outbox[-1].to == ["new@example.com"]  # the link goes to the new address

    assert post_json(c, VERIFY, {"key": verification_key_from_outbox()}).status_code == 200
    user.refresh_from_db()
    assert user.email == "new@example.com"
    assert list(EmailAddress.objects.filter(user=user).values_list("email", "primary", "verified")) == [
        ("new@example.com", True, True)
    ]
    assert any(m.to == ["old@example.com"] for m in mail.outbox)  # the old address is told about the change
    assert user.credits == 1  # verifying the new address doesn't grant the signup credit again
    # The replaced address can't sign up again for another free credit.
    again = User.objects.create_user("again", "old@example.com", PASSWORD)
    EmailAddress.objects.create(user=again, email="old@example.com", verified=True, primary=True)
    assert grant_signup_credits_once(again) is False
    assert c.get("/api/me").json()["email"] == "new@example.com"


def test_pending_change_can_be_cancelled(member):
    c, user = member
    post_json(c, EMAILS, {"email": "new@example.com"})
    r = c.delete(EMAILS, json.dumps({"email": "new@example.com"}), content_type="application/json")
    assert r.status_code == 200
    assert [e["email"] for e in r.json()["data"]] == ["old@example.com"]


def test_cant_take_another_accounts_email(member, make_user):
    c, _ = member
    make_user("taken@example.com")
    r = post_json(c, EMAILS, {"email": "taken@example.com"})
    assert r.status_code == 400 and "Another account already uses this email." in r.content.decode()
    assert not mail.outbox  # nothing is sent to the other account's owner
    assert not EmailAddress.objects.filter(email__iexact="taken@example.com", user__email="old@example.com").exists()
    assert User.objects.get(email="taken@example.com").email == "taken@example.com"


# --- Delete account -----------------------------------------------------------------------------


def _delete(c, body):
    return c.post("/api/me/delete", json.dumps(body), content_type="application/json")


def test_delete_needs_the_password_then_removes_everything(member, make_user):
    c, user = member
    other = make_user("bob@example.com")
    Project.objects.create(owner=user, name="Mine")
    Project.objects.create(owner=other, name="Theirs")
    issue_api_key(user, "mcp")
    Purchase.objects.create(user=user, provider="polar", pack_id="starter", credits=6, status="paid")

    r = _delete(c, {"password": "not-it"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "wrong_password"
    assert User.objects.filter(pk=user.pk).exists()

    assert _delete(c, {"password": PASSWORD}).status_code == 204
    assert not User.objects.filter(pk=user.pk).exists()
    assert not Project.objects.filter(name="Mine").exists() and not ApiKey.objects.filter(user_id=user.pk).exists()
    assert not UsageTransaction.objects.filter(user_id=user.pk).exists()
    assert Project.objects.filter(name="Theirs").exists()  # nobody else's data is touched
    assert RetiredEmail.objects.filter(fingerprint=email_fingerprint("OLD@example.com ")).exists()
    assert not RetiredEmail.objects.filter(fingerprint__contains="old@").exists()  # only a fingerprint, no address
    assert c.get("/api/me").status_code in (401, 403)  # logged out


def test_signing_up_again_with_a_deleted_address_gets_no_free_credits(member):
    c, user = member
    assert _delete(c, {"password": PASSWORD}).status_code == 204
    again = User.objects.create_user("again", "old@example.com", PASSWORD)
    EmailAddress.objects.create(user=again, email="old@example.com", verified=True, primary=True)
    assert grant_signup_credits_once(again) is False
    again.refresh_from_db()
    assert again.credits == 0


def test_accounts_without_a_password_confirm_by_typing_their_email(user):
    user.set_unusable_password()  # e.g. signed up with Google
    user.save()
    c = Client()
    c.force_login(user)
    assert _delete(c, {"confirm_email": "someone@else.com"}).json()["error"]["code"] == "confirm_email"
    assert _delete(c, {"confirm_email": f"  {user.email.upper()} "}).status_code == 204
    assert not User.objects.filter(pk=user.pk).exists()


def test_api_keys_cannot_delete_the_account(user):
    _, raw = issue_api_key(user, "mcp")
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Api-Key {raw}")
    assert c.post("/api/me/delete", {"confirm_email": user.email}, format="json").status_code == 403
    assert User.objects.filter(pk=user.pk).exists()


def test_refused_while_research_runs(member):
    c, user = member
    project = Project.objects.create(owner=user, name="Running", status="RESEARCHING")
    ResearchJob.objects.create(project=project, idempotency_key="k", status="RUNNING", config_snapshot={})
    r = _delete(c, {"password": PASSWORD})
    assert r.status_code == 409 and r.json()["error"]["code"] == "research_running"
    assert User.objects.filter(pk=user.pk).exists()


def test_paid_plan_is_revoked_first_and_a_provider_failure_deletes_nothing(member, monkeypatch):
    c, user = member
    Subscription.objects.create(
        user=user, provider="polar", provider_subscription_id="sub_live", plan="pro", variant_id="p", status="active"
    )
    Subscription.objects.create(
        user=user, provider="polar", provider_subscription_id="sub_old", plan="pro", variant_id="p", status="expired"
    )
    revoked = []

    def down(sub_id):
        raise polar.ProviderUnavailable("Couldn't cancel your plan with the payment provider. Please try again.")

    monkeypatch.setattr(polar, "revoke_subscription", down)
    r = _delete(c, {"password": PASSWORD})
    assert r.status_code == 503 and User.objects.filter(pk=user.pk).exists()

    monkeypatch.setattr(polar, "revoke_subscription", revoked.append)
    assert _delete(c, {"password": PASSWORD}).status_code == 204
    assert revoked == ["sub_live"]  # only plans that could still bill
    assert not Subscription.objects.filter(user_id=user.pk).exists()


class _Resp:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx

            req = httpx.Request("DELETE", "https://sandbox-api.polar.sh/v1/subscriptions/x")
            raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        (_Resp(200), True),
        (_Resp(404), True),
        (_Resp(403, '{"error":"AlreadyCanceledSubscription"}'), True),
        (_Resp(403, '{"error":"InsufficientScope"}'), False),  # a token without permission must not look "done"
        (_Resp(500), False),
    ],
)
def test_polar_revoke_only_treats_real_answers_as_done(reply, ok, settings, monkeypatch):
    import httpx

    settings.POLAR_ACCESS_TOKEN, settings.POLAR_WEBHOOK_SECRET, settings.POLAR_SERVER = "t", "whsec_x", "sandbox"
    seen = []
    monkeypatch.setattr(httpx, "delete", lambda url, **kw: seen.append(url) or reply)
    if ok:
        polar.revoke_subscription("sub_1")
    else:
        with pytest.raises(polar.ProviderUnavailable):
            polar.revoke_subscription("sub_1")
    assert seen == ["https://sandbox-api.polar.sh/v1/subscriptions/sub_1"]
