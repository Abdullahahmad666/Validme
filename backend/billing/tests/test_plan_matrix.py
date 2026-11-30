"""Every plan, end to end, with the real limits: what the pricing page promises is what the server enforces.

The expected numbers mirror frontend/src/content/pricing.ts (PLAN_PRICES, PACK_PLAN) and the plan comparison in
frontend/src/content/marketing.ts. If you change a limit, change it in all three places.
"""

import importlib.util
import os
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest
from django.utils import timezone

from billing.models import Purchase, Subscription
from billing.plans import limits_for, plan_for

ALL = ["quick", "standard", "deep"]
# plan -> (depths, jobs at once, launches/day, watches, cadences, AI summaries/day, keyword look-ups/month,
#          Lab pages, Lab surveys, full evidence explorer)
EXPECTED = {
    "free": (["quick"], 1, 3, 3, ["weekly"], 10, 10, 1, 1, False),
    "paid": (ALL, 3, 20, 3, ["weekly"], 10, 10, 1, 1, True),  # bought a credit pack, no subscription
    "founder": (ALL, 3, 20, 20, ["daily", "weekly"], 100, 100, 3, 3, True),
    "pro": (ALL, 5, 40, 50, ["daily", "weekly"], 300, 300, 10, 10, True),
}


def _real_settings():
    """config/settings.py as it runs in development (tests use relaxed limits in config/test_settings.py)."""
    path = Path(__file__).resolve().parents[2] / "config" / "settings.py"
    spec = importlib.util.spec_from_file_location("validme_real_settings", path)
    module = importlib.util.module_from_spec(spec)
    env = {"DEBUG": "True", "POLAR_SERVER": "sandbox"}
    with mock.patch.dict(os.environ, env):
        for name in (
            "PLAN_LIMITS",
            "MONITORING_AI_DAILY",
            "KEYWORD_LOOKUPS_MONTHLY",
            "LAB_PAGES",
            "LAB_SURVEYS",
            "EVIDENCE_PREVIEW_LIMIT",
        ):
            os.environ.pop(name, None)  # defaults, not whatever a local .env overrides
        spec.loader.exec_module(module)
    return module


REAL = _real_settings()


def test_server_limits_match_the_pricing_page():
    for plan, (depths, running, daily, watches, cadences, ai, keywords, pages, surveys, _) in EXPECTED.items():
        lim = REAL.PLAN_LIMITS[plan]
        assert (lim["depths"], lim["max_running"], lim["daily_launches"]) == (depths, running, daily), plan
        assert (lim["max_watches"], lim["cadences"]) == (watches, cadences), plan
        assert REAL.MONITORING_AI_DAILY[plan] == ai, plan
        assert REAL.KEYWORD_LOOKUPS_MONTHLY[plan] == keywords, plan
        assert (REAL.LAB_PAGES[plan], REAL.LAB_SURVEYS[plan]) == (pages, surveys), plan
    assert REAL.CREDITS_PER_DEPTH == {"quick": 1, "standard": 2, "deep": 4}
    assert REAL.FREE_SIGNUP_CREDITS == 1  # "1 Quick report after you verify your email"
    assert REAL.EVIDENCE_PREVIEW_LIMIT == 10


@pytest.fixture
def real_limits(settings):
    for name in ("PLAN_LIMITS", "MONITORING_AI_DAILY", "KEYWORD_LOOKUPS_MONTHLY", "LAB_PAGES", "LAB_SURVEYS"):
        setattr(settings, name, getattr(REAL, name))
    settings.EVIDENCE_PREVIEW_LIMIT = 2


def _give_plan(user, plan):
    if plan == "paid":
        Purchase.objects.create(user=user, provider="polar", pack_id="starter", credits=6, status="paid")
    elif plan in ("founder", "pro"):
        Subscription.objects.create(
            user=user, provider="polar", provider_subscription_id=f"sub_{plan}", plan=plan, variant_id="p", status="active"
        )


def _project(api, name="P"):
    body = {"name": f"Idea {name}", "description": "A stock counting app for small independent restaurants.", "audiences": ["owners"]}
    return api.post("/api/projects", body, format="json").json()["id"]


@pytest.mark.parametrize("plan", list(EXPECTED))
def test_each_plan_gets_exactly_what_it_pays_for(plan, api, user, real_limits, monkeypatch):
    from evidence.models import Evidence
    from monitoring import views as mviews
    from projects.models import Project
    from research.models import ResearchJob

    depths, running, _, watches, cadences, _, keywords, pages, surveys, full_evidence = EXPECTED[plan]
    # Hourly anti-abuse throttles aren't plan limits; switch them off to reach the plan caps.
    from rest_framework.throttling import ScopedRateThrottle

    monkeypatch.setattr(ScopedRateThrottle, "allow_request", lambda self, request, view: True)
    _give_plan(user, plan)
    user.credits = 100
    user.save()
    assert plan_for(user) == plan and limits_for(user)["depths"] == depths
    me = api.get("/api/me").json()
    assert me["plan"] == plan and me["allowed_depths"] == depths
    assert me["monitoring"]["max_watches"] == watches and me["monitoring"]["cadences"] == cadences

    # Research depth: locked depths are refused before any credit is charged.
    for depth in ALL:
        r = api.post(
            "/api/research/jobs", {"project": _project(api, depth), "depth": depth}, format="json", HTTP_IDEMPOTENCY_KEY=depth
        )
        if depth in depths:
            assert r.status_code in (201, 429), (depth, r.json())  # 429 = this plan's jobs-at-once cap reached
        else:
            assert r.status_code == 403 and r.json()["error"]["code"] == "plan_depth"
        assert api.get(f"/api/research/estimate?depth={depth}").json()["allowed"] is (depth in depths)

    # Jobs at once: the plan's cap, then 429.
    ResearchJob.objects.filter(project__owner=user).delete()
    for i in range(running + 1):
        r = api.post(
            "/api/research/jobs", {"project": _project(api, f"r{i}"), "depth": "quick"}, format="json", HTTP_IDEMPOTENCY_KEY=f"r{i}"
        )
        assert r.status_code == (201 if i < running else 429), i

    # Evidence explorer: free sees the preview, every paying user sees everything.
    project = Project.objects.create(owner=user, name="E", status="COMPLETED")
    job = ResearchJob.objects.create(project=project, idempotency_key="e", status="COMPLETED", config_snapshot={})
    for i in range(5):
        Evidence.objects.create(
            project=project,
            job=job,
            provider="hackernews",
            source_url=f"https://news.ycombinator.com/item?id={i}",
            title=f"t{i}",
            excerpt=f"pain {i}",
            retrieved_at=timezone.now(),
            content_hash=f"h{i}",
            relevance=i / 10,
            category="pain_point",
            classifier_version="v",
        )
    body = api.get(f"/api/evidence?project={project.id}").json()
    assert body["count"] == (5 if full_evidence else 2) and ("preview" in body) is (not full_evidence)

    # Monitoring: daily checks only where the plan allows them; the account-wide watch cap.
    monkeypatch.setattr(mviews, "check_url", lambda url: "93.184.216.34")
    watch_url = f"/api/projects/{project.id}/watches"
    daily = api.post(watch_url, {"url": "https://daily.test/", "cadence": "daily"}, format="json")
    assert daily.status_code == (201 if "daily" in cadences else 400)
    made = 1 if daily.status_code == 201 else 0
    per_project = 20
    for i in range(made, min(watches, per_project)):
        assert api.post(watch_url, {"url": f"https://w{i}.test/"}, format="json").status_code == 201
    if watches <= per_project:
        r = api.post(watch_url, {"url": "https://over.test/"}, format="json")
        assert r.status_code == 400 and ("Founder and Pro" in str(r.json()) or plan == "pro")

    # Validation Lab: pages and surveys per account.
    for i in range(pages):
        assert api.post(f"/api/projects/{project.id}/lab-pages", {"title": f"p{i}", "blocks": []}, format="json").status_code == 201
    assert api.post(f"/api/projects/{project.id}/lab-pages", {"title": "over", "blocks": []}, format="json").status_code == 403
    for i in range(surveys):
        assert (
            api.post(f"/api/projects/{project.id}/lab-surveys", {"title": f"s{i}", "questions": []}, format="json").status_code == 201
        )
    assert api.post(f"/api/projects/{project.id}/lab-surveys", {"title": "over", "questions": []}, format="json").status_code == 403

    # Keyword data and AI summaries follow the plan too.
    from distribution.keywords import monthly_allowance

    assert monthly_allowance(user) == keywords


def test_a_cancelled_plan_keeps_access_until_it_ends_then_drops_to_free(user, real_limits):
    sub = Subscription.objects.create(
        user=user,
        provider="polar",
        provider_subscription_id="sub_c",
        plan="pro",
        variant_id="p",
        status="cancelled",
        ends_at=timezone.now() + timedelta(days=3),
    )
    assert plan_for(user) == "pro"
    sub.ends_at = timezone.now() - timedelta(minutes=1)
    sub.save()
    assert plan_for(user) == "free"
    for status in ("unpaid", "expired", "incomplete", "paused"):
        sub.status = status
        sub.save()
        assert plan_for(user) == "free", status


def test_a_refunded_pack_no_longer_unlocks_paid_depths(user, real_limits):
    p = Purchase.objects.create(user=user, provider="polar", pack_id="starter", credits=6, status="paid")
    assert plan_for(user) == "paid"
    p.status = "refunded"
    p.save()
    assert plan_for(user) == "free"
