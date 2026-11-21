import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { setAdminToken, setToken } from "../api";
import { DownloadPanel } from "../components/DownloadPanel";
import { TranslationPreview } from "../components/TranslationPreview";
import { UrgencySelect } from "../components/UrgencySelect";
import type { PriceBreakdown, Pricing, TextPreview, TranslationRequest, Urgency } from "../types";
import { ToastProvider } from "../ui";

const q = (service: string, urgency: Urgency, per_page: number, pages = 3): PriceBreakdown => ({
  service, label: service, pages, base_per_page: per_page, complexity: "standard", complexity_multiplier: 1, urgency, urgency_multiplier: 1, per_page, total: per_page * pages,
  delivery: urgency === "express" ? "Within 12 hours" : urgency === "urgent" ? "Within 36 hours" : "Within 4 days", delivery_hours: 96,
});
const PRICING: Pricing = {
  currency: "INR", symbol: "₹", advocate_share: 0.7, payment_required: true,
  services: [
    { id: "ai", label: "AI Translation", per_page: 49, blurb: "Instant." }, { id: "certified", label: "Certified Translation", per_page: 399, blurb: "Reviewed." },
    { id: "court_certified", label: "Court Certified", per_page: 799, blurb: "For court." }, { id: "advocate_translator", label: "Advocate Translator", per_page: 1299, blurb: "Personal." },
  ],
  urgency: [{ id: "normal", label: "Normal", multiplier: 1, blurb: "Standard delivery" }, { id: "urgent", label: "Urgent", multiplier: 1.5, blurb: "Delivered faster · +50%" }, { id: "express", label: "Express", multiplier: 2, blurb: "Fastest delivery · +100%" }],
  complexity: [{ id: "simple", label: "Simple", blurb: "Plain text", multiplier_ai: 0.8 }, { id: "standard", label: "Standard", blurb: "Typical", multiplier_ai: 1 }, { id: "complex", label: "Complex", blurb: "Dense", multiplier_ai: 1.4 }],
};
const REQ: TranslationRequest = {
  id: "r1", original_filename: "lease.pdf", file_size: 2048, source_language: "French", target_language: "English", status: "completed", progress: 100, pages: 3,
  price: 117, payment_status: "unpaid", output_format: "pdf", has_translation: true, created_at: "2026-10-01T10:00:00Z", urgency: "normal", tokens: 4210,
  complexity: { level: "simple", score: 12, words: 300, factors: [{ key: "sentences", label: "Sentence length", detail: "About 11 words per sentence.", points: 4 }] },
  price_breakdown: { ...q("ai", "normal", 39), complexity: "simple", complexity_multiplier: 0.8, base_per_page: 49 },
  quotes: {
    certified: { normal: q("certified", "normal", 399), urgent: q("certified", "urgent", 599), express: q("certified", "express", 798) },
    court_certified: { normal: q("court_certified", "normal", 799), urgent: q("court_certified", "urgent", 1199), express: q("court_certified", "express", 1598) },
    advocate_translator: { normal: q("advocate_translator", "normal", 1299), urgent: q("advocate_translator", "urgent", 1949), express: q("advocate_translator", "express", 2598) },
  },
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("urgency dropdown", () => {
  it("offers Normal / Urgent / Express, shows the delivery time and reports the choice", () => {
    const onChange = vi.fn();
    render(<UrgencySelect value="normal" onChange={onChange} pricing={PRICING} service="certified" quotes={REQ.quotes} />);
    const select = screen.getByLabelText("Delivery speed") as HTMLSelectElement;
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["normal", "urgent", "express"]);
    expect(select.options[2].textContent).toContain("₹2,394");          // the option shows the server's quote for 3 pages
    expect(screen.getByText("Within 4 days")).toBeTruthy();
    fireEvent.change(select, { target: { value: "express" } });
    expect(onChange).toHaveBeenCalledWith("express");
  });
  it("still works before the pricing has loaded", () => {
    render(<UrgencySelect value="urgent" onChange={vi.fn()} pricing={null} />);
    expect((screen.getByLabelText("Delivery speed") as HTMLSelectElement).options.length).toBe(3);
  });
});

describe("download panel: complexity price and certification urgency", () => {
  function panel(onChoose = vi.fn()) {
    render(<DownloadPanel request={REQ} pricing={PRICING} ordered={new Set()} mustPay busy={false} downloaded={false} onDownload={vi.fn()} onViewText={vi.fn()} onChoose={onChoose} onClose={vi.fn()} />);
    return onChoose;
  }
  it("explains why the AI price is what it is", () => {
    panel();
    expect(screen.getByText(/Pay ₹117 & download/)).toBeTruthy();
    expect(screen.getByText("Simple text")).toBeTruthy();
    expect(screen.getByText(/4,210 AI tokens used/)).toBeTruthy();
    expect(screen.getByText(/About 11 words per sentence/)).toBeTruthy();
  });
  it("re-prices every certification and passes the chosen urgency on", () => {
    const onChoose = panel();
    expect(screen.getByText("₹2,397")).toBeTruthy();                                             // court, normal: 799 x 3
    fireEvent.change(screen.getByLabelText("Delivery speed"), { target: { value: "express" } });
    expect(screen.getByText("₹4,794")).toBeTruthy();                                             // court, express: 1,598 x 3
    expect(screen.getByText("₹2,394")).toBeTruthy();                                             // certified, express: 798 x 3
    expect(screen.queryByText("₹2,397")).toBeNull();
    expect(screen.getAllByText("Within 12 hours").length).toBeGreaterThan(0);
    fireEvent.click(screen.getAllByText("Choose")[1]);                                           // 0 = Certified, 1 = Court Certified, 2 = Advocate
    expect(onChoose).toHaveBeenCalledWith("court_certified", "express");
  });
});

describe("translation preview", () => {
  const P: TextPreview = { text: "Le présent contrat est conclu entre…", truncated: true, shown_chars: 36, total_chars: 900, percent: 4, preview: true, notice: "This is a short preview. The complete translation is available as a file download after payment." };
  it("shows only the sample, says how much it is, and blocks copy / cut / drag / right-click", () => {
    render(<TranslationPreview name="lease.pdf" preview={P} canDownload downloadLabel="Pay ₹117 & download" onDownload={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByText("Sample only")).toBeTruthy();
    expect(screen.getByText(/Showing about 4% of the translation/)).toBeTruthy();
    expect(screen.getByText(/complete translation is available as a file download/)).toBeTruthy();
    const box = screen.getByLabelText(/Preview of the translation/);
    expect(box.textContent).toContain("Le présent contrat");
    expect(fireEvent.copy(box)).toBe(false);                    // false = the browser's default action was cancelled
    expect(fireEvent.cut(box)).toBe(false);
    expect(fireEvent.contextMenu(box)).toBe(false);
    expect(fireEvent.dragStart(box)).toBe(false);
  });
  it("the download button follows the payment state", () => {
    const onDownload = vi.fn();
    render(<TranslationPreview name="a.pdf" preview={P} canDownload downloadLabel="Pay ₹117 & download" onDownload={onDownload} onClose={vi.fn()} />);
    fireEvent.click(screen.getByText(/Pay ₹117 & download/));
    expect(onDownload).toHaveBeenCalled();
  });
});

// ---------- admin logs ----------
type Handler = (url: string) => [number, unknown];
let calls: string[] = [];
function mock(routes: Record<string, Handler>) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    const h = routes[`${init?.method ?? "GET"} ${url.split("?")[0]}`];
    const [status, data] = h ? h(url) : [404, { detail: `no mock for ${url}` }];
    return { ok: status < 400, status, json: async () => data, headers: new Headers() };
  }));
}
const entry = (over: Record<string, unknown> = {}) => ({ id: "l1", at: "2026-11-16T10:00:00Z", kind: "request", level: "info", message: "GET /api/customer/requests → 200", user: "u1", role: "customer", ip: "203.0.113.x", method: "GET", path: "/api/customer/requests", status: 200, ms: 12.4, meta: null, ...over });
const SUMMARY = {
  hours: 24,
  requests: { total: 1280, errors: 4, client_errors: 31, error_rate: 0.31, status_classes: { "2xx": 1245, "3xx": 0, "4xx": 31, "5xx": 4 }, avg_ms: 38.2, p50_ms: 14, p95_ms: 210.5, p99_ms: 900, slow: 2, slow_threshold_ms: 2000 },
  series: [{ start: "2026-11-16T08:00:00Z", requests: 40, errors: 0 }, { start: "2026-11-16T09:00:00Z", requests: 90, errors: 4 }],
  slowest: [{ route: "POST /api/customer/requests", count: 12, errors: 1, avg_ms: 480.2, max_ms: 1500 }], busiest: [{ route: "GET /api/pricing", count: 600, errors: 0, avg_ms: 3.1, max_ms: 20 }],
  translations: { completed: 7, failed: 1, tokens_total: 51234, tokens_in: 30000, tokens_out: 21234, avg_tokens: 7319, avg_seconds: 18.4, pages: 21, estimated_tokens: false,
    by_complexity: { simple: { documents: 4, tokens: 8000, pages: 6, avg_tokens: 2000, avg_seconds: 6 }, complex: { documents: 3, tokens: 43234, pages: 15, avg_tokens: 14411, avg_seconds: 40 } }, by_urgency: { normal: 5, urgent: 1, express: 1 } },
  payments: { count: 9, failed: 2 }, recent_errors: [],
  system: { uptime_seconds: 93784, memory_mb: 212.4, load_avg: [0.4, 0.5, 0.6], cpu_count: 4, disk_free_gb: 120.5, disk_total_gb: 250, database: "MongoDB", gemini_configured: true, translating_now: 2, log_entries: 5400, retention_days: 30 },
};

async function openLogs(extra: Record<string, Handler> = {}) {
  mock({
    "POST /api/admin/login": () => [200, { token: "ADMINTOKEN", expires_in: 7200 }],
    "GET /api/admin/kyc": () => [200, { submissions: [], counts: { pending: 0, verified: 0, rejected: 0 } }],
    "GET /api/admin/logs/summary": () => [200, SUMMARY],
    "GET /api/admin/logs": () => [200, { logs: [entry(), entry({ id: "l2", kind: "translation", level: "info", message: "Translated 3 page(s) · complex · 14,411 tokens", status: null, ms: null, path: null, method: null, meta: { total_tokens: 14411, complexity: "complex" } })], total: 2, offset: 0, limit: 50, has_more: false }],
    ...extra,
  });
  render(<ToastProvider><App /></ToastProvider>);
  fireEvent.change(screen.getByLabelText("Admin key"), { target: { value: "k" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await screen.findByText("Verification applications");
  fireEvent.click(screen.getByRole("tab", { name: /Logs/ }));
  await screen.findByText("Activity logs");
}

describe("admin logs", () => {
  beforeEach(() => { window.scrollTo = vi.fn(); localStorage.clear(); sessionStorage.clear(); setToken(null); setAdminToken(null); window.history.replaceState(null, "", "/admin"); });

  it("shows API health, token usage, system status and the activity feed", async () => {
    await openLogs();
    expect(await screen.findByText("1,280")).toBeTruthy();                       // requests
    expect(screen.getByText("0.31%")).toBeTruthy();                              // server error rate
    expect(screen.getByText(/p95 211 ms/)).toBeTruthy();
    expect(screen.getByText("51,234")).toBeTruthy();                             // tokens total
    expect(screen.getByText("Translation & token usage")).toBeTruthy();
    expect(screen.getByText("complex")).toBeTruthy();                            // by-complexity row
    expect(screen.getByText("1d 2h")).toBeTruthy();                              // uptime 93,784 s
    expect(screen.getByText("POST /api/customer/requests")).toBeTruthy();        // slowest endpoints
    expect(screen.getByText("GET /api/customer/requests → 200")).toBeTruthy();   // the feed
    expect(screen.getByText("Translated 3 page(s) · complex · 14,411 tokens")).toBeTruthy();
  });

  it("filters by type / level and searches, asking the server each time", async () => {
    await openLogs();
    await screen.findByText("1,280");
    fireEvent.change(screen.getByLabelText("Filter by type"), { target: { value: "error" } });
    await waitFor(() => expect(calls.some((c) => c.includes("/api/admin/logs?") && c.includes("kind=error"))).toBe(true));
    fireEvent.change(screen.getByLabelText("Filter by level"), { target: { value: "warn" } });
    await waitFor(() => expect(calls.some((c) => c.includes("kind=error") && c.includes("level=warn"))).toBe(true));
    fireEvent.change(screen.getByLabelText("Search logs"), { target: { value: "payments" } });
    await waitFor(() => expect(calls.some((c) => c.includes("q=payments"))).toBe(true));
    fireEvent.change(screen.getByLabelText("Time window"), { target: { value: "168" } });
    await waitFor(() => expect(calls.some((c) => c.includes("/summary?hours=168"))).toBe(true));
  });

  it("expands an entry to show its details", async () => {
    await openLogs();
    fireEvent.click(await screen.findByText("Translated 3 page(s) · complex · 14,411 tokens"));
    expect(await screen.findByText(/"total_tokens": 14411/)).toBeTruthy();
  });

  it("an empty result gets a clear message", async () => {
    await openLogs({ "GET /api/admin/logs": () => [200, { logs: [], total: 0, offset: 0, limit: 50, has_more: false }] });
    expect(await screen.findByText("No activity found")).toBeTruthy();
  });

  it("a server error is shown with a way to retry", async () => {
    await openLogs({ "GET /api/admin/logs/summary": () => [500, { detail: "Database unavailable" }] });
    expect(await screen.findByText(/Database unavailable/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });

  it("an expired admin session returns to the sign-in", async () => {
    await openLogs({ "GET /api/admin/logs/summary": () => [401, { detail: "Your admin session has expired or is invalid. Please sign in again." }] });
    expect(await screen.findByText("Administrator sign in")).toBeTruthy();
  });
});
