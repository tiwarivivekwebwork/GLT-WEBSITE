export type Role = "customer" | "advocate";
export type KycStatus = "not_submitted" | "pending" | "verified" | "rejected";
export type CertType = "certified" | "court_certified" | "advocate_translator";
export type ProviderType = CertType; // the three professional user types share names with the services they certify

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  tokens?: number;
  kyc_status?: KycStatus;
  provider_type?: ProviderType;
  country?: string;
  created_at: string;
}
export interface AuthResponse { token: string; user: User }
export interface VerificationStart { verification_required: true; email: string; delivery: "email" | "console"; expires_in: number; resend_after: number }

export interface Service { id: string; label: string; per_page: number; blurb: string }
export type Urgency = "normal" | "urgent" | "express";
export type ComplexityLevel = "simple" | "standard" | "complex";
export interface UrgencyOption { id: Urgency; label: string; multiplier: number; blurb: string }
export interface ComplexityOption { id: ComplexityLevel; label: string; blurb: string; multiplier_ai: number }
export interface Pricing {
  currency: string; symbol: string; advocate_share: number; payment_required: boolean; services: Service[];
  urgency?: UrgencyOption[]; complexity?: ComplexityOption[]; delivery?: Record<string, Record<Urgency, string>>;
}
/** Everything behind one price, decided on the server. */
export interface PriceBreakdown {
  service: string; label: string; pages: number; base_per_page: number; complexity: ComplexityLevel; complexity_multiplier: number;
  urgency: Urgency; urgency_multiplier: number; per_page: number; total: number; delivery: string; delivery_hours: number | null;
}
export interface ComplexityInfo { level: ComplexityLevel; score: number; words: number; factors: { key: string; label: string; detail: string; points: number }[] }
/** A short excerpt of a finished translation: the only part of its text the website ever receives. */
export interface TextPreview { text: string; truncated: boolean; shown_chars: number; total_chars: number; percent: number; preview: boolean; notice: string }

export interface QualityCheck { key: string; label: string; score: number | null; detail: string }
export interface Quality { score: number; label: "High" | "Good" | "Fair" | "Low"; checks: QualityCheck[]; notes: string[]; disclaimer: string }

export type RequestStatus = "processing" | "completed" | "failed" | "not_configured";
export interface TranslationRequest {
  id: string;
  original_filename: string;
  file_size: number;
  source_language: string | null;
  target_language: string;
  status: RequestStatus;
  progress?: number;
  pages?: number;
  price?: number;
  payment_status: "paid" | "unpaid";
  result_summary?: string;
  translation_error?: string;
  output_format?: "docx" | "pdf" | "txt";
  quality?: Quality;
  has_translation: boolean;
  created_at: string;
  urgency?: Urgency;
  complexity?: ComplexityInfo;
  price_breakdown?: PriceBreakdown;
  quotes?: Record<string, Record<Urgency, PriceBreakdown>>;   // professional services at every delivery speed
  tokens?: number;
  stage?: "compressing" | "translating";
  compression?: { used: boolean; original_bytes: number; compressed_bytes: number; saved_percent: number };
}

export interface Payment {
  id: string;
  kind: "translation" | "certification";
  label: string;
  document: string;
  pages: number;
  amount: number;
  method: string;
  txn_id: string;
  invoice_no: string;
  status: "succeeded" | "failed";
  urgency?: Urgency;
  complexity?: ComplexityLevel | null;
  failure_reason: string | null;
  created_at: string;
}
export interface PaymentHistory { payments: Payment[]; total_spent: number; count: number; symbol: string }
export interface CheckoutResult { payment: Payment; certification_id: string | null; message: string }

export interface CustomerSummary {
  documents: number; completed: number; avg_accuracy: number | null; total_spent: number; spent_this_month: number;
  certifications_active: number; certifications_done: number; symbol: string;
}

export interface Completion { statement?: string; court_name?: string; case_reference?: string; certifier_name?: string; certifier_type?: ProviderType; credential_body?: string | null; credential_no?: string | null }

export interface Certification {
  id: string;
  request_id: string;
  type: CertType;
  label: string;
  pages: number;
  amount: number;
  status: "open" | "assigned" | "in_progress" | "completed" | "cancelled";
  stage?: "pending" | "assigned" | "accepted" | "in_progress" | "completed" | "cancelled";
  ref?: string;
  original_filename: string;
  target_language: string;
  advocate_name?: string | null;
  notes?: string;
  completion?: Completion;
  has_file: boolean;
  created_at: string;
  urgency?: Urgency;
  delivery?: string;
  delivery_hours?: number;
  due_at?: string;
}

export interface Job {
  id: string;
  type: CertType;
  label: string;
  pages: number;
  source_language: string | null;
  target_language: string | null;
  accuracy: number | null;
  payout: number;
  status: string;
  stage?: string;
  ref?: string;
  offer_expires_at?: string | null;
  created_at: string;
  urgency?: Urgency;
  delivery?: string;
  due_at?: string | null;
  original_filename?: string;
  output_format?: string | null;
  customer_ref?: string;
  notes?: string;
  completion?: Completion | null;
  completed_at?: string | null;
}

export interface Earnings {
  total: number; this_month: number; jobs_completed: number; in_progress_jobs: number; in_progress_value: number;
  series: { month: string; label: string; amount: number }[];
  ledger: { id: string; label: string; gross: number; fee: number; amount: number; status: string; created_at: string }[];
  symbol: string; share: number;
}

export interface KycCheck { name: string; passed: boolean; detail: string }
export interface KycRecord {
  full_name: string; credential_body: string; credential_no: string; phone: string; city: string; id_type: string; id_masked: string;
  country?: string; country_name?: string; id_label?: string;
  status: KycStatus; checks: KycCheck[]; method: string; reviewer_note: string; submitted_at: string;
}

export interface CaseRecord { id: string; case_name: string; status: string; sealed: boolean; created_at: string }
export interface Lead {
  id: string; matter_ref: string; requirement: string; token_cost: number; unlocked: boolean;
  client_name: string | null; email: string | null; phone: string | null;
}
export interface Draft { id: string; instrument_type: string; context: string; generated_text: string; created_at: string }

export interface KycOptions {
  provider_type: ProviderType; provider_label: string; id_types: string[];
  body_label: string; body_options: string[]; number_label: string; number_placeholder: string; number_hint: string; doc_label: string;
  country?: string; phone_example?: string;
  id_type_info?: { id: string; label: string; placeholder: string; hint: string }[];
  countries?: { code: string; name: string; dial: string; phone_example: string }[];
}

export type AdminStatus = "pending" | "verified" | "rejected";
export interface AdminSubmission {
  user_id: string;
  account_name: string | null;
  account_email: string | null;
  role: string;
  provider_type: ProviderType;
  provider_label: string;
  full_name: string;
  credential_body?: string | null;
  credential_no?: string | null;
  phone: string;
  city: string;
  id_type: string;
  id_masked: string;
  country?: string;
  country_name?: string;
  id_label?: string;
  status: AdminStatus;
  checks: KycCheck[];
  method: string;
  reviewer_note: string;
  submitted_at: string;
  decided_at?: string | null;
}
export interface AdminList { submissions: AdminSubmission[]; counts: Record<AdminStatus, number> }
export interface AdminDecisionResult { user_id: string; status: AdminStatus; unchanged: boolean; released_jobs?: number }

// ---------- admin logs ----------
export type LogKind = "request" | "translation" | "payment" | "auth" | "security" | "error" | "system" | "admin";
export type LogLevel = "info" | "warn" | "error";
export interface LogEntry {
  id: string; at: string; kind: LogKind; level: LogLevel; message: string; user: string | null; role: string | null; ip: string | null;
  method: string | null; path: string | null; status: number | null; ms: number | null; meta?: Record<string, unknown> | null;
  event?: string | null; request_id?: string | null; user_name?: string | null;
}
export interface TokenRow { name: string; documents: number; tokens: number; pages: number; avg_tokens: number; tokens_per_page: number; cost_index: number | null; cache_hit_rate: number }
export interface LogList { logs: LogEntry[]; total: number; offset: number; limit: number; has_more: boolean; page?: number; pages?: number; restricted?: boolean }
export interface RouteStat { route: string; count: number; errors: number; avg_ms: number; max_ms: number }
export interface LogSummary {
  hours: number;
  requests: { total: number; errors: number; client_errors: number; error_rate: number; status_classes: Record<string, number>; avg_ms: number; p50_ms: number; p95_ms: number; p99_ms: number; slow: number; slow_threshold_ms: number };
  series: { start: string; requests: number; errors: number }[];
  slowest: RouteStat[]; busiest: RouteStat[];
  translations: {
    completed: number; failed: number; tokens_total: number; tokens_in: number; tokens_out: number; avg_tokens: number; avg_seconds: number; pages: number; estimated_tokens: boolean;
    by_complexity: Partial<Record<ComplexityLevel, { documents: number; tokens: number; pages: number; avg_tokens: number; avg_seconds: number }>>; by_urgency: Record<Urgency, number>;
    by_language?: TokenRow[]; by_doc_type?: TokenRow[]; segments?: number; cached_segments?: number;
  };
  payments: { count: number; failed: number }; recent_errors: LogEntry[];
  system: { uptime_seconds: number; memory_mb: number; load_avg: number[] | null; cpu_count: number | null; disk_free_gb: number; disk_total_gb: number; database: string; gemini_configured: boolean; translating_now: number; log_entries: number; retention_days: number; cache?: { backend: string; state: string; hits: number; misses: number; stored: number; errors: number; ttl_days: number } };
  security?: { events: number; failed_logins: number; blocked: number; denied: number };
}

// ---------- password reset, profile, languages ----------
export type ResetStatus = "valid" | "expired" | "invalid" | "used";
export interface ResetCheck { status: ResetStatus; message: string; minutes_left?: number }
export interface CompletionStep { id: string; label: string; done: boolean; hint: string; go: string | null }
export interface AccountProfile {
  name: string; email: string; role: Role; provider_type: ProviderType | null; country: string; country_name: string; created_at: string; email_verified: boolean;
  completion: { percent: number; steps: CompletionStep[] };
  countries: { code: string; name: string }[];
}
export interface LanguageSuggestions { basis: "usage" | "default"; popular_target: string[]; popular_source: string[]; recent_target: string[]; recent_source: string[] }

// ---------- admin accounts & operations ----------
export type AdminRole = "super_admin" | "admin";
export interface AdminMe { id: string | null; name: string; email: string | null; role: AdminRole; role_label: string; via: "key" | "account"; active: boolean; totp_enabled: boolean; setup_required?: "password" | "2fa" | null; must_change_password?: boolean; last_login_at?: string | null; created_at?: string | null; created_by?: string | null }
export interface AdminSession { token: string; admin: AdminMe; setup_required: "password" | "2fa" | null; expires_in: number }
export interface AdminPublicStatus { enabled: boolean; setup_required: boolean; key_login: boolean; two_factor_required: boolean }
export interface Paged<T> { items: T[]; total: number; page: number; pages: number }
export interface AdminOverview {
  users: { customers: number; professionals: number; suspended: number }; kyc: Record<"pending" | "verified" | "rejected" | "not_submitted", number>;
  orders: { total: number; processing: number; completed: number; failed: number }; jobs: { open: number; in_progress: number; completed: number }; stages?: Record<"pending" | "assigned" | "accepted" | "in_progress" | "completed", number>;
  payments: { succeeded: number; failed: number; revenue: number; currency: string; symbol: string }; admins: { total: number; active: number };
}
export interface AdminUserRow { id: string; name: string; email: string; role: "customer" | "advocate"; provider_type: string | null; country: string | null; kyc_status: string | null; suspended: boolean; created_at: string | null; last_login_at: string | null }
export interface AdminOrderRow { id: string; created_at: string | null; customer: string | null; customer_id: string; document: string; from: string | null; to: string | null; pages: number | null; status: string; urgency: string | null; payment_status: string | null; accuracy: number | null }
export interface AdminPaymentRow { id: string; at: string | null; customer: string | null; label: string; document: string | null; amount: number; status: string; method: string | null; invoice_no: string | null; failure_reason: string | null }
export interface AdminJobRow { ref?: string | null; stage?: string; attempts?: number; assigned_at?: string | null; offer_expires_at?: string | null; reassignments?: number; id: string; created_at: string | null; type: string; label: string; status: string; pages: number | null; amount: number | null; urgency: string | null; due_at: string | null; from: string | null; to: string | null; customer: string | null; professional: string | null; professional_id: string | null }
export interface AuditRow { id: string; at: string; action: string; actor_name: string; actor_role: string | null; target_type: string; target_id: string; target_label: string; detail: Record<string, unknown>; ip: string | null }

export interface Workload { offered: number; in_progress: number; limit: number; available: boolean }
export interface AppNotification { id: string; kind: string | null; title: string; body: string; job_id: string | null; read: boolean; created_at: string }
export interface DispatchCategory { type: string; label: string; translators: number; available: number; busy: number; unavailable: number; pending: number; assigned: number; in_progress: number; completed: number; avg_hours: number | null }
export interface DispatchOverview {
  stages: Record<"pending" | "assigned" | "accepted" | "in_progress" | "completed" | "failed", number>; requests: { total: number; processing: number; completed: number; failed: number }; jobs_total: number;
  categories: DispatchCategory[]; avg_hours: { order_to_complete: number | null; accept_to_complete: number | null; queue_wait: number | null }; avg_translation_seconds: number | null;
  reassignments: { at: string; job_id: string; ref: string | null; type: string; event: string; professional: string | null; by: string | null; note: string | null }[]; reassignment_total: number;
  failures: { id: string; ref: string | null; document: string; customer: string | null; error: string; at: string | null }[]; limits: { max_active: number; response_minutes: number; auto: boolean };
}
export interface TranslatorRow { id: string; name: string; type: string; provider_type: string; country: string | null; kyc_status: string | null; suspended: boolean; available: boolean; offered: number; in_progress: number; active: number; limit: number; state: string; completed: number; declined: number; timeouts: number; avg_hours: number | null; last_assigned_at: string | null }
export interface AdminTokenRow { id: string; ref: string | null; document: string; customer: string | null; customer_id: string; size_bytes: number | null; pages: number | null; from: string | null; to: string; type: string; status: string; input_tokens: number; output_tokens: number; total_tokens: number; basis: string; seconds: number | null; started_at: string | null; completed_at: string | null; created_at: string | null }
export interface TokenOverview extends Paged<AdminTokenRow> {
  totals: { documents: number; tokens: number; input: number; output: number; estimated_documents: number };
  by_customer: { customer_id: string; customer: string | null; documents: number; tokens: number; input: number; output: number; pages: number; estimated: number }[];
  by_translator: { professional_id: string; professional: string | null; jobs: number; documents: number; tokens: number }[]; note: string;
}
export interface JobDetail { job: AdminJobRow; document: { name: string | null; size: number | null; pages: number | null; from: string | null; to: string | null; request_ref: string | null; tokens: number | null; seconds: number | null }; timeline: { at: string; event: string; by: string | null; professional: string | null; note: string | null }[] }
