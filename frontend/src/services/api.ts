import { getCsrfToken, UNSAFE_METHODS } from "@/lib/csrf";
import type { UnitInputs } from "@/lib/unitEconomics";
import type { AppNotification, Cadence, Change, CompetitorCandidate, Significance, Watch } from "@/types/monitoring";
import type { Distribution, RefreshResult } from "@/types/distribution";
import type { Block, DataNotice, LabPage, LabSignup, LabStats, Question, Survey, SurveyResponseRow, SurveyResults } from "@/types/lab";
import type { ScoreSnapshot, Signal, SignalFeedback, SignalType } from "@/types/radar";
import type { Assumption, CompareRow, CompetitiveMatrix, PredictedActual, Report, ReportVersion } from "@/types/report";
import type {
  ApiKey,
  BillingInterval,
  BillingPacks,
  EmailPreferences,
  DashboardSummary,
  Depth,
  Estimate,
  Evidence,
  EvidencePage,
  EvidenceFacets,
  EvidenceFilters,
  EvidenceTheme,
  Interpretation,
  Me,
  Paginated,
  Project,
  ProjectInput,
  ProjectPatch,
  ProjectStatus,
  QueryIntent,
  ResearchJob,
  ResearchQuery,
  ResearchSource,
  UsageEntry,
} from "@/types/api";

// Same-origin by default: next.config.ts proxies /api to Django.
export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "/api";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (init.body !== undefined && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  if (UNSAFE_METHODS.has(method)) {
    const token = getCsrfToken();
    if (token) headers.set("X-CSRFToken", token);
  }
  const res = await fetch(`${API_URL}${path}`, { ...init, method, headers, credentials: "same-origin" });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const err = body?.error;
    throw new ApiError(res.status, err?.code ?? "error", err?.message ?? res.statusText, err?.details);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

const json = (body: unknown) => JSON.stringify(body);

/** Query string for the evidence explorer; empty filters are left out. */
export function evidenceQuery(f: EvidenceFilters): string {
  const q = new URLSearchParams();
  if (f.project) q.set("project", f.project);
  if (f.category?.length) q.set("category", f.category.join(","));
  if (f.provider) q.set("provider", f.provider);
  if (f.cluster) q.set("cluster", String(f.cluster));
  if (f.q?.trim()) q.set("q", f.q.trim());
  if (f.saved) q.set("saved", "1");
  if (f.page && f.page > 1) q.set("page", String(f.page));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export const api = {
  me: () => request<Me>("/me"),
  updateMe: (patch: Pick<Me, "first_name" | "last_name">) => request<Me>("/me", { method: "PATCH", body: json(patch) }),
  /** Deletes the account and everything it owns (revokes a paid plan first). Password, or the email for
   *  accounts without one (Google sign-in). */
  deleteAccount: (confirm: { password: string } | { confirm_email: string }) =>
    request<void>("/me/delete", { method: "POST", body: json(confirm) }),
  billingPacks: () => request<BillingPacks>("/billing/packs"),
  startCheckout: (pack: string) => request<{ url: string }>("/billing/checkout", { method: "POST", body: json({ pack }) }),
  subscribe: (plan: "founder" | "pro", interval: BillingInterval) =>
    request<{ url: string }>("/billing/subscribe", { method: "POST", body: json({ plan, interval }) }),
  billingPortal: () => request<{ url: string }>("/billing/portal", { method: "POST" }),
  emailPreferences: () => request<EmailPreferences>("/email/preferences"),
  unsubscribe: (token: string) =>
    request<{ unsubscribed: boolean }>(`/email/unsubscribe?${new URLSearchParams({ token })}`, { method: "POST" }),
  updateEmailPreferences: (body: { weekly_digest: boolean }) =>
    request<EmailPreferences>("/email/preferences", { method: "PATCH", body: json(body) }),
  sendEvent: (body: { event: string; props: Record<string, unknown>; path: string }) =>
    request<void>("/analytics/events", { method: "POST", body: json(body), keepalive: true }),
  usage: (page = 1) => request<Paginated<UsageEntry>>(`/billing/usage?page=${page}`),
  dashboardSummary: () => request<DashboardSummary>("/dashboard/summary"),

  listProjects: (params: { status?: ProjectStatus; page?: number } = {}) => {
    const q = new URLSearchParams();
    if (params.status) q.set("status", params.status);
    if (params.page) q.set("page", String(params.page));
    const qs = q.toString();
    return request<Paginated<Project>>(`/projects${qs ? `?${qs}` : ""}`);
  },
  getProject: (id: string) => request<Project>(`/projects/${id}`),
  createProject: (input: ProjectInput) => request<Project>("/projects", { method: "POST", body: json(input) }),
  updateProject: (id: string, input: ProjectPatch) =>
    request<Project>(`/projects/${id}`, { method: "PATCH", body: json(input) }),
  interpretProject: (id: string) =>
    request<{ ai_interpretation: Interpretation }>(`/projects/${id}/interpret`, { method: "POST" }),
  generateQueries: (id: string, intent?: QueryIntent) =>
    request<{ results: ResearchQuery[] }>(`/projects/${id}/keywords/generate`, {
      method: "POST",
      body: json(intent ? { intent } : {}),
    }),

  listQueries: (projectId: string) => request<ResearchQuery[]>(`/projects/${projectId}/queries`),
  createQuery: (projectId: string, input: Pick<ResearchQuery, "text" | "intent">) =>
    request<ResearchQuery>(`/projects/${projectId}/queries`, { method: "POST", body: json(input) }),
  updateQuery: (projectId: string, id: number, input: Partial<Pick<ResearchQuery, "text" | "enabled">>) =>
    request<ResearchQuery>(`/projects/${projectId}/queries/${id}`, { method: "PATCH", body: json(input) }),
  deleteQuery: (projectId: string, id: number) =>
    request<void>(`/projects/${projectId}/queries/${id}`, { method: "DELETE" }),

  getEstimate: (projectId: string, depth: Depth) =>
    request<Estimate>(`/research/estimate?project=${encodeURIComponent(projectId)}&depth=${depth}`),
  createJob: (projectId: string, idempotencyKey: string, depth?: Depth) =>
    request<ResearchJob>("/research/jobs", {
      method: "POST",
      body: json(depth ? { project: projectId, depth } : { project: projectId }),
      headers: { "Idempotency-Key": idempotencyKey },
    }),
  listJobs: (projectId: string) => request<Paginated<ResearchJob>>(`/research/jobs?project=${encodeURIComponent(projectId)}`),
  getJob: (id: string) => request<ResearchJob>(`/research/jobs/${id}`),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: "DELETE" }),

  listApiKeys: () => request<Paginated<ApiKey>>("/api-keys"),
  createApiKey: (name: string, scopes: string[]) =>
    request<ApiKey & { key: string }>("/api-keys", { method: "POST", body: json({ name, scopes }) }),
  updateApiKey: (id: number, body: { name?: string; scopes?: string[] }) =>
    request<ApiKey>(`/api-keys/${id}`, { method: "PATCH", body: json(body) }),
  revokeApiKey: (id: number) => request<void>(`/api-keys/${id}`, { method: "DELETE" }),

  getSources: () => request<{ results: ResearchSource[] }>("/research/sources"),

  listEvidence: (f: EvidenceFilters) => request<EvidencePage>(`/evidence${evidenceQuery(f)}`),
  evidenceFacets: (project?: string) =>
    request<EvidenceFacets>(`/evidence/facets${project ? `?project=${encodeURIComponent(project)}` : ""}`),
  listThemes: (project: string) => request<EvidenceTheme[]>(`/evidence/clusters?project=${encodeURIComponent(project)}`),
  getReport: (projectId: string, reportId?: number) =>
    request<Report>(`/reports/${encodeURIComponent(projectId)}${reportId ? `?report=${reportId}` : ""}`),
  competitiveMatrix: (projectId: string, reportId?: number) =>
    request<CompetitiveMatrix>(`/reports/${encodeURIComponent(projectId)}/competitive-matrix${reportId ? `?report=${reportId}` : ""}`),
  listAssumptions: (projectId: string) => request<Assumption[]>(`/projects/${encodeURIComponent(projectId)}/assumptions`),
  createAssumption: (projectId: string, body: { text: string; evidence_ids?: number[] }) =>
    request<Assumption>(`/projects/${encodeURIComponent(projectId)}/assumptions`, { method: "POST", body: json(body) }),
  updateAssumption: (
    projectId: string,
    id: number,
    body: Partial<Pick<Assumption, "status" | "note" | "text">> & { evidence_ids?: number[]; follow_experiments?: boolean },
  ) =>
    request<Assumption>(`/projects/${encodeURIComponent(projectId)}/assumptions/${id}`, { method: "PATCH", body: json(body) }),
  deleteAssumption: (projectId: string, id: number) =>
    request<void>(`/projects/${encodeURIComponent(projectId)}/assumptions/${id}`, { method: "DELETE" }),
  compareProjects: (ids: string[]) =>
    request<{ results: CompareRow[] }>(`/projects/compare?ids=${ids.map(encodeURIComponent).join(",")}`),
  listWatches: (projectId: string) => request<Watch[]>(`/projects/${encodeURIComponent(projectId)}/watches`),
  createWatch: (projectId: string, body: { url: string; label?: string; cadence?: Cadence }) =>
    request<Watch>(`/projects/${encodeURIComponent(projectId)}/watches`, { method: "POST", body: json(body) }),
  updateWatch: (projectId: string, id: number, body: Partial<Pick<Watch, "label" | "cadence" | "active">>) =>
    request<Watch>(`/projects/${encodeURIComponent(projectId)}/watches/${id}`, { method: "PATCH", body: json(body) }),
  deleteWatch: (projectId: string, id: number) =>
    request<void>(`/projects/${encodeURIComponent(projectId)}/watches/${id}`, { method: "DELETE" }),
  checkWatch: (projectId: string, id: number) =>
    request<{ queued: boolean; result: string | null; watch: Watch }>(`/projects/${encodeURIComponent(projectId)}/watches/${id}/check`, {
      method: "POST",
    }),
  watchFromReport: (projectId: string, competitorIds: number[]) =>
    request<{ created: number; skipped: number }>(`/projects/${encodeURIComponent(projectId)}/watches/from-report`, {
      method: "POST",
      body: json({ competitor_ids: competitorIds }),
    }),
  listChanges: (projectId: string, params: { watch?: number; significance?: Significance; page?: number } = {}) => {
    const q = new URLSearchParams();
    if (params.watch) q.set("watch", String(params.watch));
    if (params.significance) q.set("significance", params.significance);
    if (params.page && params.page > 1) q.set("page", String(params.page));
    return request<Paginated<Change>>(`/projects/${encodeURIComponent(projectId)}/changes${q.size ? `?${q}` : ""}`);
  },
  markChangeSeen: (projectId: string, id: number) =>
    request<Change>(`/projects/${encodeURIComponent(projectId)}/changes/${id}`, { method: "PATCH", body: json({ seen: true }) }),
  listCandidates: (projectId: string) =>
    request<CompetitorCandidate[]>(`/projects/${encodeURIComponent(projectId)}/candidates`),
  decideCandidate: (projectId: string, id: number, decision: "accept" | "dismiss") =>
    request<CompetitorCandidate>(`/projects/${encodeURIComponent(projectId)}/candidates/${id}/${decision}`, { method: "POST" }),
  listSignals: (projectId: string, params: { status?: string; type?: SignalType; page?: number } = {}) => {
    const q = new URLSearchParams();
    if (params.status) q.set("status", params.status);
    if (params.type) q.set("type", params.type);
    if (params.page && params.page > 1) q.set("page", String(params.page));
    return request<Paginated<Signal>>(`/projects/${encodeURIComponent(projectId)}/signals${q.size ? `?${q}` : ""}`);
  },
  updateSignal: (projectId: string, id: number, body: { status?: "seen" | "dismissed" | "acted"; feedback?: SignalFeedback }) =>
    request<Signal>(`/projects/${encodeURIComponent(projectId)}/signals/${id}`, { method: "PATCH", body: json(body) }),
  markSignalsSeen: (projectId: string, ids: number[]) =>
    request<{ updated: number }>(`/projects/${encodeURIComponent(projectId)}/signals/seen`, { method: "POST", body: json({ ids }) }),
  refreshRadar: (projectId: string) =>
    request<{ snapshot: number | null; new_signals: number }>(`/projects/${encodeURIComponent(projectId)}/signals/refresh`, {
      method: "POST",
    }),
  labPages: (projectId: string) => request<LabPage[]>(`/projects/${encodeURIComponent(projectId)}/lab-pages`),
  labPage: (projectId: string, id: number) => request<LabPage>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}`),
  createLabPage: (projectId: string, body: { title: string; blocks: Block[] }) =>
    request<LabPage>(`/projects/${encodeURIComponent(projectId)}/lab-pages`, { method: "POST", body: json(body) }),
  updateLabPage: (projectId: string, id: number, body: Partial<Pick<LabPage, "title" | "slug" | "blocks" | "retention_days">>) =>
    request<LabPage>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}`, { method: "PATCH", body: json(body) }),
  deleteLabPage: (projectId: string, id: number) =>
    request<void>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}`, { method: "DELETE" }),
  setLabPagePublished: (projectId: string, id: number, publish: boolean) =>
    request<LabPage>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}/${publish ? "publish" : "unpublish"}`, { method: "POST" }),
  labStats: (projectId: string, id: number) => request<LabStats>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}/stats`),
  labSignups: (projectId: string, id: number) =>
    request<{ results: LabSignup[] }>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}/signups`),
  deleteLabSignups: (projectId: string, id: number, body: { ids?: number[]; all?: boolean }) =>
    request<{ deleted: number }>(`/projects/${encodeURIComponent(projectId)}/lab-pages/${id}/signups/delete`, { method: "POST", body: json(body) }),
  labSuggest: (projectId: string) =>
    request<{ blocks: Block[]; ai: true }>(`/projects/${encodeURIComponent(projectId)}/lab-suggest`, { method: "POST" }),
  labSlug: (slug: string, own?: { page?: number; survey?: number }) =>
    request<{ available: boolean; reason: string }>(
      `/lab/slug?${new URLSearchParams({ slug, ...(own?.page ? { page: String(own.page) } : {}), ...(own?.survey ? { survey: String(own.survey) } : {}) })}`,
    ),
  labSurveys: (projectId: string) => request<Survey[]>(`/projects/${encodeURIComponent(projectId)}/lab-surveys`),
  labSurvey: (projectId: string, id: number) => request<Survey>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}`),
  createLabSurvey: (projectId: string, body: { title: string; questions: Question[] }) =>
    request<Survey>(`/projects/${encodeURIComponent(projectId)}/lab-surveys`, { method: "POST", body: json(body) }),
  updateLabSurvey: (
    projectId: string,
    id: number,
    body: Partial<Pick<Survey, "title" | "intro" | "slug" | "questions" | "ask_email" | "retention_days">>,
  ) => request<Survey>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}`, { method: "PATCH", body: json(body) }),
  deleteLabSurvey: (projectId: string, id: number) =>
    request<void>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}`, { method: "DELETE" }),
  setLabSurveyState: (projectId: string, id: number, action: "publish" | "close" | "unpublish") =>
    request<Survey>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}/${action}`, { method: "POST" }),
  labSurveyResults: (projectId: string, id: number) =>
    request<SurveyResults>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}/results`),
  labSurveyStats: (projectId: string, id: number) =>
    request<{ daily: { day: string; views: number; responses: number }[]; since: string }>(
      `/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}/stats`,
    ),
  labSurveyResponses: (projectId: string, id: number) =>
    request<{ results: SurveyResponseRow[] }>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}/responses`),
  deleteLabSurveyResponses: (projectId: string, id: number, body: { ids?: number[]; all?: boolean }) =>
    request<{ deleted: number }>(`/projects/${encodeURIComponent(projectId)}/lab-surveys/${id}/responses/delete`, { method: "POST", body: json(body) }),
  labSurveySuggest: (projectId: string) =>
    request<{ questions: Question[]; ai: true }>(`/projects/${encodeURIComponent(projectId)}/lab-survey-suggest`, { method: "POST" }),
  predictedVsActual: (projectId: string) => request<PredictedActual>(`/projects/${encodeURIComponent(projectId)}/predicted-vs-actual`),
  labNotices: (projectId: string) => request<{ results: DataNotice[] }>(`/projects/${encodeURIComponent(projectId)}/lab-notices`),
  markLabNoticesSeen: (projectId: string) =>
    request<{ marked: number }>(`/projects/${encodeURIComponent(projectId)}/lab-notices`, { method: "POST" }),
  distribution: (projectId: string) => request<Distribution>(`/projects/${encodeURIComponent(projectId)}/distribution`),
  refreshDistribution: (projectId: string, sources: ("youtube" | "keywords")[] = ["youtube", "keywords"]) =>
    request<RefreshResult>(`/projects/${encodeURIComponent(projectId)}/distribution/refresh`, {
      method: "POST",
      body: json({ sources }),
    }),
  scoreHistory: (projectId: string) =>
    request<{ count: number; results: ScoreSnapshot[] }>(`/projects/${encodeURIComponent(projectId)}/score-history`),
  changesWeekly: (projectId: string) =>
    request<{ results: { week: string; high: number; medium: number; low: number }[] }>(
      `/projects/${encodeURIComponent(projectId)}/changes/weekly`,
    ),
  usageMonthly: () => request<{ results: { month: string; used: number; added: number }[] }>("/billing/usage/monthly"),
  monitoringFeed: (page = 1) => request<Paginated<Change>>(`/monitoring/changes${page > 1 ? `?page=${page}` : ""}`),
  notifications: () => request<Paginated<AppNotification> & { unread: number }>("/notifications"),
  markNotificationsRead: (body: { ids?: number[]; all?: boolean }) =>
    request<{ updated: number }>("/notifications/read", { method: "POST", body: json(body) }),
  getUnitEconomics: (projectId: string) =>
    request<{ inputs: UnitInputs | null; updated_at: string | null }>(`/projects/${encodeURIComponent(projectId)}/unit-economics`),
  saveUnitEconomics: (projectId: string, inputs: UnitInputs) =>
    request<{ inputs: UnitInputs; updated_at: string }>(`/projects/${encodeURIComponent(projectId)}/unit-economics`, { method: "PUT", body: json(inputs) }),
  reportHistory: (projectId: string) => request<{ count: number; results: ReportVersion[] }>(`/reports/${encodeURIComponent(projectId)}/history`),
  saveEvidence: (id: number, saved: boolean) =>
    request<Evidence>(`/evidence/${id}`, { method: "PATCH", body: json({ saved_by_user: saved }) }),
};

/** Same-origin download link (session cookie travels with it); the browser saves the Markdown file. */
export const reportExportUrl = (projectId: string, reportId?: number) =>
  `/api/reports/${encodeURIComponent(projectId)}/export${reportId ? `?report=${reportId}` : ""}`;
