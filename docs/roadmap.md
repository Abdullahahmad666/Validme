# Roadmap (one developer: v1 Weeks 0–6, v2 Weeks 7–15)

Tick boxes as you go — Claude Code reads this file to know what's next.

## Week 0 — Setup ✅
- [x] Repo, CLAUDE.md, skills, agents, MCP config
- [x] Docs: PRD, architecture, data sources, design system, screens
- [x] Backend skeleton with models + provider interface + tests
- [x] Frontend shell (sidebar layout, tokens, dashboard placeholder)
- [x] MCP server with mock mode

## Week 1 — Foundation
- [x] `npx shadcn@latest init` in frontend/ and add base components (button, card, tabs, input, textarea, badge, sheet, skeleton)
- [x] docker compose up: Postgres + Redis (healthchecks); Django settings from env — *verify `migrate` on Postgres once Docker runs locally*
- [x] Auth: email + Google (django-allauth headless), session + CSRF via Next proxy, API keys for MCP — *Google needs real OAuth creds to test*
- [x] Projects CRUD API + permissions (owner-only) + tests
- [x] Frontend: auth pages, app shell responsive (mobile bar / tablet rail / desktop sidebar), dashboard wired to API, wizard step 1 saves a draft
- Milestone: user signs up and creates a draft project ✅ (verified in browser on SQLite)

## Week 2 — Idea analysis & providers
- [x] Dashboard: plan badge, recent activity, recommended next actions, stages covered on project cards; project detail route (cards link to it)
- [x] `research/ai` LLM client with JSON-schema validation (Anthropic SDK, structured outputs, jsonschema check + one retry, refusal fallback, cost on the ledger)
- [x] Interpret idea + generate queries endpoints (versioned prompts; query CRUD; AI throttle) — *needs `ANTHROPIC_API_KEY` to run live*
- [x] Providers: Brave web search, HN Algolia, Stack Exchange, user URLs, competitor page fetcher (SSRF-safe, robots.txt) — *Exa not added; Brave needs `BRAVE_SEARCH_API_KEY`*
- [x] Celery job orchestration + JobStage tracking + 7-day search cache
- [x] Wizard steps 1–4 (RHF + Zod, 800ms autosave, idempotent launch) + research progress page
- Milestone: submit idea → real results stored ✅ (verified in browser: HN + Stack Exchange evidence stored, 1 credit charged once)
- [x] Playwright test for the wizard flow (CLAUDE.md convention): `frontend/e2e/wizard.spec.ts`, real API, launch intercepted
- [x] Verify migrations on local Postgres (all tests pass on Postgres 18)

## Week 3 — Evidence intelligence
- [x] Normalize, dedupe (URL + simhash), classify (7 categories), cluster — *classify/cluster need `ANTHROPIC_API_KEY`; without it evidence is stored unclassified and says so*
- [x] Evidence explorer UI (search, category/source/saved filters, themes, duplicates merged, save, CC BY-SA attribution)
- Milestone: traceable evidence ✅ (verified on Postgres with live Hacker News results)

## Week 4 — Competitors & opportunity
- [x] Competitor profiles + pricing extraction with dates
- [x] Scoring model + confidence + "what would change the score"
- [x] Report tabs: Overview, Demand, Pain points, Competitors, Market gaps

## Week 5 — Distribution & reports
- [x] Audience segments, channel recommendations (researched vs hypothesis), first-10 plan
- [x] Report history, Markdown/PDF export (PDF via the browser's print → Save as PDF)
- [x] MCP server against live API; install instructions in Settings and `mcp-server/README.md` (a public install page waits for a published package)

## Week 6 — Billing, hardening, deploy
- [x] Credits, packs, server-side limits, payment provider (merchant of record: Polar, replacing Lemon Squeezy, which closed to new sign-ups; packs + prices configured there), free-plan evidence preview, partial refunds
- [x] Error handling, job recovery, security review, analytics (first-party)
- [x] Pre-deploy gate: dependency scans (pip-audit, npm audit) and `perf_check` (p95 + query budgets) in every ship-check; vitest 5
- [x] Pre-deploy: hashed Python lockfile (`backend/requirements.lock`, installed with `--require-hashes`)
- [x] Deploy readiness: gunicorn + WhiteNoise, `render.yaml` blueprint for Render's free plan (web server, Celery worker and scheduler in one service via `backend/bin/render-start.sh`, ~306 MB of 512 MB; free Key Value; Postgres at Neon), keep-alive GitHub Action, admin user from env; PostgreSQL `perf_check --evidence 2000 --strict` passed
- [ ] Deploy (Vercel + Render): create the services from the blueprint and point the domains

## Marketing site
- [x] Landing page (hero with animated preview, sources, problem, how it works, features, evidence-first, TAM/SAM/SOM, use cases, pricing, FAQ, final CTA)
- [x] Pricing, sample report, about, contact, glossary, privacy/terms/cookies (drafts), coming-soon blog/guides/feedback
- [x] SEO: metadata, OG image, sitemap, robots, JSON-LD; analytics abstraction (no vendor)
- [x] Product walkthrough animation for the demo slot (code-drawn, sample data labelled, pausable; a real video still plugs in via `DEMO_VIDEO` in `frontend/src/content/marketing.ts`)
- [x] Real 45 s demo video in the demo slot (`frontend/public/demo/`, real app screens on an example project with illustrative data, labelled; music credited; no autoplay; text alternative under the player; `VideoObject` structured data). The code-drawn walkthrough stays as the fallback when `DEMO_VIDEO.src` is unset.
- [x] App polish: Account links pinned to the sidebar bottom; billing toggle centred, leaner plan cards, yearly price with the twelve-month price struck through; wizard marks required vs optional fields with hints; geography picker with every country plus regions and a styled, keyboard-friendly suggestion list; delete project (card menu + overview, confirmation, refused while research runs); profile page (name, password change/set, plan summary, log out); account data held until hydration (fixes hydration mismatches)
- [x] Change sign-in email from the profile (allauth change-email: verified by a link to the new address, old address notified, taken addresses refused) and delete account (password or typed email, refused while research runs, Polar plan revoked first, retired-email fingerprint so the free credit can't be collected twice)
- [ ] Narrated, audio-described cut of the demo video (WCAG 2.2 AA 1.2.5; the current cut is music only with a text alternative, which meets 1.2.3 but not 1.2.5), plus a WebVTT captions track for the narration
- [x] Final plan prices + allowances: both — Founder $19/mo, Pro $39/mo subscriptions plus $19/$49 credit packs (Week 10)
- [x] Privacy policy lists the service providers (Vercel, Render, Neon, Resend, Anthropic, Brave/Exa, PostHog, Turnstile) and product analytics; cookie page says analytics use no cookies
- [ ] Real support inbox (`NEXT_PUBLIC_CONTACT_EMAIL`), social links (`SOCIAL_LINKS`), legal review of policies
- [x] Analytics: first-party events copied server-side to PostHog when `POSTHOG_API_KEY` is set (no browser script, no cookies, no IP, pseudonymous ids, personless anonymous events, sent after commit via Celery); `first_research_started`, `first_report_completed`, `subscription_started` recorded server-side

## UI v2: glass and charts
- [x] Glass app shell (frosted cards, AA contrast kept, solid fallback for reduced transparency)
- [x] Charts on every data screen: report (score ring, breakdown, demand, themes, prices, assumption statuses), evidence, Radar, monitoring (weekly), compare, Lab page and survey results, predicted vs actual, customers, billing, dashboard
- [x] Shared chart components + validated colour tokens (`docs/design/design-system.md` → Charts)

## v2: continuous intelligence (plan in `docs/strategy-v2.md`)
Every week ends with a **gate day**: security-reviewer, research-quality/ui reviewer, performance (query counts, p95, LLM cost per unit), exposure check, tests + build, docs. Nothing is pushed before the gate passes.

### Week 7 — Decision workspace (quick wins) ✅
- [x] D1 Pricing & feature gap matrix (`/reports/{id}/competitive-matrix`, Competitors tab v2)
- [x] D2 Assumption tracker (separate from evidence; status + linked evidence; backfilled from existing reports)
- [x] D3 Score history chart + compare 2–4 ideas
- [x] D4 Unit economics simulator (deterministic, founder inputs) + public `/tools/unit-economics`
- [x] D5 Gate: security-reviewer (6 should-fix + nits fixed), ui-reviewer (3 blockers + should-fix fixed), query-count test for compare, bundle scan

### Week 8 — Monitoring engine ✅ (runs locally via `manage.py monitor`; production needs worker + beat + Redis)
- [x] D1 `monitoring` app: Watch, Observation, Change, indexes
- [x] D2 Scheduler: beat + skip_locked claims (leased) + per-host politeness lock; local runner `manage.py monitor [--loop]`
- [x] D3 Conditional GET, robots, SSRF re-check, normalize, hash, retention; error backoff + auto-pause
- [x] D4 Deterministic diffs (prices, text blocks) → Change; watches API (CRUD, check now, from report) + changes feed
- [x] D5 Gate: security-reviewer (1 blocker + 6 should-fix fixed: linear diff, leases, per-IP politeness, safe validators, capped changes, read-only API keys), 1k-watch claim test, live local run. Dependency lockfile still pending (PyPI timeouts)

### Week 9 — Change intelligence & alerts ✅
- [x] D1 LLM summary on diffs only (labelled, escaped input, no invented prices, daily cap per plan) + deterministic significance
- [x] D2 Watch management UI (`/projects/[id]/monitoring`: add, from report, cadence, check now, pause, remove)
- [x] D3 Competitor change timeline UI (per project + `/competitors` across projects)
- [x] D4 In-app notifications (bell, mark read) + entitlements v1 (watches per plan, cadence; downgrades wait)
- [x] D5 Gate: security-reviewer (1 blocker + 8 should-fix fixed: AI daily cap, throttled resume, escaped prompt, price check, notify isolation, downgrade limits, user-row lock, internal links, lighter feed) and ui-reviewer (1 blocker + 10 should-fix fixed)

### Week 10 — Weekly digest, new competitors, subscriptions
- [x] D1 Email provider (console / Gmail SMTP / Resend) + digest builder (every item linked to evidence)
- [x] D2 Preferences, signed unsubscribe (one-click), idempotent sends, bounces
- [x] D3 New-competitor detection (saved queries vs recent Show HN; user confirms)
- [x] D4 Subscriptions → entitlements (now on Polar); payments UI; prices decided (Founder $19, Pro $39, packs $19/$49)
- [x] D5 Gate (billing focus)

### Week 11 — Opportunity Radar
- [x] D1 Signal model + generators (complaint themes, competitor changes, own discussion trends, new competitors)
- [x] D2 Deterministic relevance/impact/confidence; AI rationale labelled
- [x] D3 Radar UI (evidence, source, date, action; dismiss/acted; feedback)
- [x] D4 Revalidation + score snapshots; Radar in digest
- [x] D5 Gate (research-quality focus)

### Week 12 — Distribution data v2
- [x] D1 YouTube Data API provider (size / relevance / activity separate; 30-day expiry)
- [x] D2 Licensed keyword demand provider (DataForSEO; cached, cost-capped)
- [x] D3 GitHub issues provider
- [x] D4 "Where to find your customers" UI v2
- [x] D5 Gate

### Week 13 — Validation Lab 1: landing page + waitlist
- [x] D1 Separate origin, structured-block pages, publish rules
- [x] D2 Block editor UI (AI copy suggestions labelled)
- [x] D3 Waitlist form (honeypot, rate limits, consent, encrypted emails, retention)
- [x] D4 First-party page analytics
- [x] D5 Gate (XSS, abuse, PII, origin isolation)

### Week 14 — Validation Lab 2: surveys + price tests
- [x] D1 Survey builder + public survey page
- [x] D2 Pricing smoke test (variants, honest "not available yet")
- [x] D3 Results dashboard with sample-size warnings
- [x] D4 Export, deletion, respondent data requests
- [x] D5 Gate

### Week 15 — Close the loop
- [x] D1 Experiment results as tier-1 evidence in scoring
- [x] D2 Predicted vs actual panel
- [x] D3 Assumptions auto-marked supported/contradicted (founder can override)
- [x] D4 MCP tools for watches, Radar, Lab (scoped keys)
- [x] D5 Gate + full regression/performance pass (PostgreSQL perf run done 8 Dec)

### Payments: move to Polar (Lemon Squeezy closed to new sign-ups)
- [x] Polar provider: checkout, Standard Webhooks verification, order/subscription events, customer portal, sandbox/production switch
- [ ] Sandbox run: create the packs and plan products in sandbox.polar.sh, point the webhook at the backend, buy/renew/refund/cancel with test cards
- [ ] Production: payout account approved (Pakistani bank account in PKR), production products + token + webhook, `POLAR_SERVER=production`

### Later (Phase D, on demand)
- [ ] Agency workspaces · licensed Reddit/G2/Crunchbase/Similarweb (business decisions) · evidence-first GTM generator if asked

## Weeks 7–8 — Private beta
- [ ] 20-idea quality test set reviewed by a human
- [ ] 10–20 founders; survey "hours saved" + "would pay for another report"
