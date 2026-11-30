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
REAUTH = "/_allauth/browser/v1/auth/reauthenticate"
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
    # Email changes need a recent password check (ACCOUNT_REAUTHENTICATION_REQUIRED), as after a normal login.
    assert post_json(c, REAUTH, {"password": PASSWORD}).status_code == 200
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
    # Cancelled at period end can still be un-cancelled in Polar's portal and bill again: revoked too.
    Subscription.objects.create(
        user=user, provider="polar", provider_subscription_id="sub_cancelled", plan="pro", variant_id="p", status="cancelled"
    )
    revoked = []

    def down(sub_id):
        raise polar.ProviderUnavailable("Couldn't cancel your plan with the payment provider. Please try again.")

    monkeypatch.setattr(polar, "revoke_subscription", down)
    r = _delete(c, {"password": PASSWORD})
    assert r.status_code == 503 and User.objects.filter(pk=user.pk).exists()

    monkeypatch.setattr(polar, "revoke_subscription", revoked.append)
    assert _delete(c, {"password": PASSWORD}).status_code == 204
    assert sorted(revoked) == ["sub_cancelled", "sub_live"]  # everything not known to be over
    assert not Subscription.objects.filter(user_id=user.pk).exists()


class _Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx

            req = httpx.Request("DELETE", "https://sandbox-api.polar.sh/v1/subscriptions/x")
            raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, request=req))


@pytest.mark.parametrize(
    ("reply", "ok"),
    [
        (_Resp(200), True),
        (_Resp(404), False),  # maybe the wrong organization or environment: never assume the plan is gone
        (_Resp(403, {"error": "AlreadyCanceledSubscription"}), True),
        (_Resp(403, {"error": "InsufficientScope"}), False),  # a token without permission must not look "done"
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


# --- Security review fixes ----------------------------------------------------------------------


def test_google_sign_in_never_lands_in_an_account_that_only_has_the_address_pending(member, make_user, monkeypatch):
    """Someone adds your address as a pending change; your "Continue with Google" must not sign you into their
    account (account fixation)."""
    from allauth.socialaccount.models import SocialAccount, SocialLogin

    from accounts.adapter import SocialAccountAdapter

    # Email authentication is on for Google in settings; skip the provider-app lookup tests don't configure.
    monkeypatch.setattr(SocialAccountAdapter, "can_authenticate_by_email", lambda self, login, email: True)
    c, attacker = member
    post_json(c, EMAILS, {"email": "victim@example.com"})
    assert EmailAddress.objects.filter(user=attacker, email="victim@example.com", verified=False).exists()
    login = SocialLogin(
        user=User(email="victim@example.com"),
        account=SocialAccount(provider="google", uid="g-1"),
        email_addresses=[EmailAddress(email="victim@example.com", verified=True, primary=True)],
    )
    assert SocialAccountAdapter().authenticate_by_email(login) is None
    victim = make_user("victim2@example.com")
    EmailAddress.objects.create(user=victim, email="victim2@example.com", verified=True, primary=True)
    login.email_addresses = [EmailAddress(email="victim2@example.com", verified=True, primary=True)]
    assert SocialAccountAdapter().authenticate_by_email(login) == (victim, "victim2@example.com")


def test_a_pending_claim_never_blocks_the_real_owner_from_signing_up(member):
    c, attacker = member
    post_json(c, EMAILS, {"email": "owner@example.com"})
    owner = Client()
    r = post_json(owner, SIGNUP, {"email": "owner@example.com", "password": PASSWORD})
    assert r.status_code == 200, r.content
    assert User.objects.filter(email="owner@example.com").exists()
    assert not EmailAddress.objects.filter(user=attacker, email__iexact="owner@example.com").exists()


def test_changing_email_needs_a_recent_password_check(member, settings):
    c, user = member
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = -1  # the sign-in is "too old"
    r = post_json(c, EMAILS, {"email": "new@example.com"})
    assert r.status_code == 401 and any(f["id"] == "reauthenticate" for f in r.json()["data"]["flows"])
    assert not EmailAddress.objects.filter(email="new@example.com").exists()
    settings.ACCOUNT_REAUTHENTICATION_TIMEOUT = 300
    assert post_json(c, REAUTH, {"password": "nope"}).status_code == 400
    assert post_json(c, REAUTH, {"password": PASSWORD}).status_code == 200
    assert post_json(c, EMAILS, {"email": "new@example.com"}).status_code == 200


def test_unverified_addresses_are_never_retired(db, settings):
    """Signing up as someone else's address (unverified) and deleting must not cost them their free credit."""
    settings.ACCOUNT_EMAIL_VERIFICATION = "optional"
    squatter = User.objects.create_user("sq", "victim@example.com", PASSWORD)
    EmailAddress.objects.create(user=squatter, email="victim@example.com", verified=False, primary=True)
    c = Client()
    c.force_login(squatter)
    assert _delete(c, {"password": PASSWORD}).status_code == 204
    assert not RetiredEmail.objects.exists()


def test_deleting_keeps_published_test_page_addresses_from_being_reused(member):
    from django.utils import timezone

    from lab.models import LabPage, RetiredSlug, Survey

    c, user = member
    project = Project.objects.create(owner=user, name="Lab")
    LabPage.objects.create(project=project, title="Live", slug="my-live-page", published_at=timezone.now(), blocks=[])
    LabPage.objects.create(project=project, title="Draft", blocks=[])
    Survey.objects.create(project=project, title="S", slug="my-survey", published_at=timezone.now(), questions=[])
    assert _delete(c, {"password": PASSWORD}).status_code == 204
    assert set(RetiredSlug.objects.values_list("slug", flat=True)) == {"my-live-page", "my-survey"}


def test_deleting_a_project_also_retires_its_published_addresses(api, user):
    from django.utils import timezone

    from lab.models import LabPage, RetiredSlug

    project = Project.objects.create(owner=user, name="Lab")
    LabPage.objects.create(project=project, title="Live", slug="proj-live", published_at=timezone.now(), blocks=[])
    assert api.delete(f"/api/projects/{project.id}").status_code == 204
    assert RetiredSlug.objects.filter(slug="proj-live").exists()


def test_account_without_a_password_or_email_cant_be_deleted_by_an_empty_confirmation(user):
    user.set_unusable_password()
    user.email = ""
    user.save()
    c = Client()
    c.force_login(user)
    assert _delete(c, {"confirm_email": ""}).status_code == 400
    assert User.objects.filter(pk=user.pk).exists()


def test_delete_requires_the_csrf_token(member):
    c, user = member
    strict = Client(enforce_csrf_checks=True)
    strict.cookies = c.cookies
    r = strict.post("/api/me/delete", json.dumps({"password": PASSWORD}), content_type="application/json")
    assert r.status_code == 403 and User.objects.filter(pk=user.pk).exists()


def test_signed_subscription_for_a_deleted_account_is_revoked(db, settings, monkeypatch):
    from billing.services import checkout_sig, handle_webhook

    settings.SUBSCRIPTION_PLANS = [{"id": "founder", "monthly_product_id": "pf", "monthly_credits": 4}]
    revoked = []
    monkeypatch.setattr(polar, "revoke_subscription", revoked.append)
    event = {
        "type": "subscription.created",
        "data": {
            "id": "sub_ghost",
            "status": "active",
            "product_id": "pf",
            "metadata": {"user_id": "999999", "plan": "founder", "sig": checkout_sig(999999, "founder")},
        },
    }
    assert handle_webhook(event) == "revoked subscription of a deleted account"
    assert revoked == ["sub_ghost"] and not Subscription.objects.exists()
