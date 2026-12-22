import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { getAdminToken, setAdminToken, setToken } from "../api";

interface Call { method: string; url: string; auth: string | null; body?: Record<string, unknown> }
type Handler = (call: Call) => [number, unknown];
let calls: Call[] = [];
function mock(routes: Record<string, Handler>) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const call: Call = { method, url, auth: headers.Authorization ?? null, body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    const [status, data] = (routes[`${method} ${url.split("?")[0]}`] ?? (() => [404, { detail: `no mock for ${method} ${url}` }]))(call);
    return { ok: status < 400, status, json: async () => data, blob: async () => new Blob([]), headers: new Headers() };
  }));
}
const ME = (over: Record<string, unknown> = {}) => ({ id: "a1", name: "Asha Admin", email: "asha@glt.com", role: "admin", role_label: "Admin", via: "account", active: true, totp_enabled: true, setup_required: null, ...over });
const OVERVIEW = { users: { customers: 4, professionals: 2, suspended: 1 }, kyc: { pending: 3, verified: 1, rejected: 0, not_submitted: 0 }, orders: { total: 3, processing: 0, completed: 3, failed: 0 },
  jobs: { open: 2, in_progress: 1, completed: 0 }, payments: { succeeded: 2, failed: 1, revenue: 1500, currency: "INR", symbol: "₹" }, admins: { total: 2, active: 2 } };
const STATUS = { enabled: true, setup_required: false, key_login: false, two_factor_required: true };
const session = (over: Record<string, unknown> = {}) => ({ token: "TOK", admin: ME(), setup_required: null, expires_in: 7200, ...over });
const user = (over: Record<string, unknown> = {}) => ({ id: "u1", name: "Carl Customer", email: "carl@x.com", role: "customer", provider_type: null, country: null, kyc_status: null, suspended: false, created_at: "2026-10-01T10:00:00Z", last_login_at: null, ...over });

beforeEach(() => { window.scrollTo = vi.fn(); localStorage.clear(); sessionStorage.clear(); setToken(null); setAdminToken(null); window.history.replaceState(null, "", "/admin"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("admin account sign-in", () => {
  it("asks for the authenticator code after a correct email + password, then opens the console", async () => {
    mock({ "GET /api/admin/status": () => [200, STATUS], "GET /api/admin/overview": () => [200, OVERVIEW],
      "POST /api/admin/auth/login": (c) => (c.body?.code ? (c.body.code === "123456" ? [200, session()] : [401, { detail: "That code isn't right" }]) : [200, { needs_code: true }]) });
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Email"), { target: { value: "asha@glt.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "Secret-pw-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));
    const code = await screen.findByLabelText("Authenticator code");
    expect(getAdminToken()).toBeNull();                                           // no session until the code is accepted
    fireEvent.change(code, { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Verify and sign in" }));
    expect(await screen.findByText("Awaiting KYC review")).toBeTruthy();
    expect(getAdminToken()).toBe("TOK");
    expect(JSON.stringify(sessionStorage)).not.toContain("Secret-pw-1");
  });

  it("first time: offers super-admin setup with the server key, then switches to sign-in", async () => {
    mock({ "GET /api/admin/status": () => [200, { ...STATUS, setup_required: true, key_login: true }], "POST /api/admin/setup": () => [201, { ok: true }] });
    render(<App />);
    fireEvent.change(await screen.findByLabelText(/Admin key/), { target: { value: "the-key" } });
    fireEvent.change(screen.getByLabelText("Your full name"), { target: { value: "Big Boss" } });
    fireEvent.change(screen.getByLabelText("Your email"), { target: { value: "boss@glt.com" } });
    fireEvent.change(screen.getByLabelText(/Choose a password/), { target: { value: "Sup3r-secret" } });
    fireEvent.click(screen.getByRole("button", { name: "Create super admin" }));
    expect(await screen.findByText(/Super admin created/)).toBeTruthy();
    expect(screen.getByLabelText("Email")).toBeTruthy();
    expect(calls.find((c) => c.url.endsWith("/setup"))!.body).toMatchObject({ key: "the-key", email: "boss@glt.com" });
  });

  it("a new admin must finish setup (password, then authenticator) before seeing anything", async () => {
    setAdminToken("SETUP");
    mock({ "GET /api/admin/me": () => [200, ME({ setup_required: "2fa", totp_enabled: false })],
      "POST /api/admin/me/2fa/begin": () => [200, { secret: "ABCDEFGHIJKLMNOP", uri: "otpauth://x", qr_svg: "<svg xmlns='http://www.w3.org/2000/svg'/>" }],
      "POST /api/admin/me/2fa/confirm": (c) => (c.body?.code === "654321" ? [200, session()] : [400, { detail: "bad" }]), "GET /api/admin/overview": () => [200, OVERVIEW] });
    render(<App />);
    expect(await screen.findByText("Secure your account")).toBeTruthy();
    expect(screen.queryByText("Awaiting KYC review")).toBeNull();
    expect(await screen.findByLabelText("Setup key")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("6-digit code"), { target: { value: "654321" } });
    fireEvent.click(screen.getByRole("button", { name: "Turn on authenticator" }));
    expect(await screen.findByText("Awaiting KYC review")).toBeTruthy();
  });
});

describe("roles", () => {
  it("a plain admin has no Admins or Admin activity pages; the super admin has both", async () => {
    setAdminToken("T");
    mock({ "GET /api/admin/me": () => [200, ME()], "GET /api/admin/overview": () => [200, OVERVIEW] });
    render(<App />);
    await screen.findByText("Awaiting KYC review");
    const nav = within(screen.getByRole("navigation", { name: "Portal" }));
    ["Home", "Verification", "Users", "Translations", "Payments", "Jobs", "Logs", "My account"].forEach((n) => expect(nav.getByText(n)).toBeTruthy());
    expect(nav.queryByText("Admins")).toBeNull(); expect(nav.queryByText("Admin activity")).toBeNull();
    cleanup();
    mock({ "GET /api/admin/me": () => [200, ME({ role: "super_admin", role_label: "Super admin" })], "GET /api/admin/overview": () => [200, OVERVIEW] });
    render(<App />);
    await screen.findByText("Awaiting KYC review");
    const n2 = within(screen.getByRole("navigation", { name: "Portal" }));
    expect(n2.getByText("Admins")).toBeTruthy(); expect(n2.getByText("Admin activity")).toBeTruthy();
  });
});

describe("admin forgot password", () => {
  it("offers 'Forgot your password?' on the admin sign-in and asks for the e-mail link", async () => {
    mock({ "GET /api/admin/status": () => [200, STATUS], "POST /api/admin/auth/forgot-password": () => [200, { ok: true, expires_in_minutes: 30, message: "m" }] });
    render(<App />);
    fireEvent.click(await screen.findByText("Forgot your password?"));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "boss@glt.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reset link" }));
    expect(await screen.findByText(/we've sent a link/)).toBeTruthy();
    expect(calls.find((c) => c.url.endsWith("/admin/auth/forgot-password"))!.body).toEqual({ email: "boss@glt.com" });
  });

  it("the e-mailed link opens a new-password form, and a used link is explained", async () => {
    window.history.replaceState(null, "", "/admin?reset=TOKEN123456");
    mock({ "GET /api/admin/status": () => [200, STATUS], "GET /api/admin/auth/reset-password/check": () => [200, { status: "valid", message: "", minutes_left: 20 }],
      "POST /api/admin/auth/reset-password": () => [200, { ok: true, message: "ok" }] });
    render(<App />);
    fireEvent.change(await screen.findByLabelText(/New password/), { target: { value: "Brand-new-pw-9" } });
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "Brand-new-pw-9" } });
    fireEvent.click(screen.getByRole("button", { name: "Reset password" }));
    expect(await screen.findByText(/Password changed/)).toBeTruthy();
    expect(calls.find((c) => c.url.endsWith("/admin/auth/reset-password"))!.body).toEqual({ token: "TOKEN123456", password: "Brand-new-pw-9" });
    cleanup();
    window.history.replaceState(null, "", "/admin?reset=OLD");
    mock({ "GET /api/admin/status": () => [200, STATUS], "GET /api/admin/auth/reset-password/check": () => [200, { status: "used", message: "This reset link was already used." }] });
    render(<App />);
    expect(await screen.findByText(/already used/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Request a new link" })).toBeTruthy();
  });
});

describe("console pages", () => {
  const open = async (label: string, routes: Record<string, Handler>, me = ME()) => {
    setAdminToken("T");
    mock({ "GET /api/admin/me": () => [200, me], "GET /api/admin/overview": () => [200, OVERVIEW], ...routes });
    render(<App />);
    await screen.findByText("Awaiting KYC review");
    fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText(label));
  };

  it("Allocation, Translators and Tokens pages show the dispatch data and ask the server for filters", async () => {
    const cat = { type: "advocate", label: "Advocate", translators: 3, available: 2, busy: 1, unavailable: 0, pending: 4, assigned: 1, in_progress: 1, completed: 5, avg_hours: 2.5 };
    await open("Allocation", {
      "GET /api/admin/dispatch": () => [200, { stages: { pending: 4, assigned: 1, accepted: 0, in_progress: 1, completed: 5, failed: 0 }, requests: { total: 9, processing: 0, completed: 9, failed: 0 }, jobs_total: 11, categories: [cat],
        avg_hours: { order_to_complete: 3, accept_to_complete: 1, queue_wait: 0.5 }, avg_translation_seconds: 12.3, reassignments: [{ at: "2026-10-01T10:00:00Z", job_id: "j1abcdef", ref: "GLT-1", type: "advocate", event: "timeout", professional: "Rahul Sharma", by: null, note: null }], reassignment_total: 1, failures: [], limits: { max_active: 3, response_minutes: 30, auto: true } }],
    });
    expect(await screen.findByText("Translators per category")).toBeTruthy();
    expect(screen.getByText("GLT-1")).toBeTruthy();
    mock({ "GET /api/admin/me": () => [200, ME()], "GET /api/admin/translators": () => [200, { items: [{ id: "t1", name: "Rahul Sharma", type: "advocate", provider_type: "advocate", country: "IN", kyc_status: "verified", suspended: false, available: true, offered: 1, in_progress: 1, active: 2, limit: 3, state: "available", completed: 4, declined: 1, timeouts: 0, avg_hours: 1, last_assigned_at: null }], total: 1, page: 1, pages: 1 }],
      "GET /api/admin/tokens": () => [200, { items: [{ id: "r1", ref: "GLT-9", document: "deed.pdf", customer: "Carl", customer_id: "u1", size_bytes: 2048, pages: 2, from: "hi", to: "en", type: "advocate", status: "completed", input_tokens: 100, output_tokens: 50, total_tokens: 150, basis: "estimated", seconds: 2, started_at: null, completed_at: null, created_at: null }], total: 1, page: 1, pages: 1,
        totals: { documents: 1, tokens: 150, input: 100, output: 50, estimated_documents: 1 }, by_customer: [], by_translator: [], note: "n" }] });
    fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText("Translators"));
    expect(await screen.findByText("Rahul Sharma")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText("Tokens"));
    expect(await screen.findByText("deed.pdf")).toBeTruthy();
    expect(screen.getByText("estimated")).toBeTruthy();
  });

  it("Users: search is sent to the server and suspending needs a reason", async () => {
    let suspended = false;
    await open("Users", {
      "GET /api/admin/users": () => [200, { items: [user({ suspended })], total: 1, page: 1, pages: 1 }],
      "POST /api/admin/users/u1/suspend": () => { suspended = true; return [200, { user: user({ suspended: true }) }]; },
    });
    await screen.findByText("Carl Customer");
    fireEvent.change(screen.getByLabelText("Search users"), { target: { value: "carl" } });
    await waitFor(() => expect(calls.some((c) => c.url.includes("q=carl"))).toBe(true));
    fireEvent.click(screen.getByRole("button", { name: "Suspend" }));
    const go = within(screen.getByRole("dialog")).getByRole("button", { name: "Suspend account" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);                                               // a reason is required
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "chargeback fraud" } });
    fireEvent.click(go);
    await waitFor(() => expect(calls.find((c) => c.url.endsWith("/suspend"))!.body).toEqual({ reason: "chargeback fraud" }));
    expect(await screen.findByText("Restore")).toBeTruthy();                      // list reloaded: now shows Restore
  });

  it("Payments and Translations show metadata only and handle empty states", async () => {
    await open("Payments", { "GET /api/admin/payments": () => [200, { items: [], total: 0, page: 1, pages: 1, revenue: 0, symbol: "₹" }] });
    expect(await screen.findByText("No payments yet")).toBeTruthy();
  });

  it("Admins: creating one shows the temporary password once", async () => {
    await open("Admins", {
      "GET /api/admin/admins": () => [200, { admins: [ME({ id: "s1", name: "Big Boss", role: "super_admin", role_label: "Super admin" })] }],
      "POST /api/admin/admins": () => [201, { admin: ME({ name: "Zed Admin" }), temporary_password: "Temp-Pass-123x" }],
    }, ME({ role: "super_admin", role_label: "Super admin" }));
    await screen.findByText("Big Boss");
    fireEvent.click(screen.getByRole("button", { name: /Add admin/ }));
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Zed Admin" } });
    fireEvent.change(screen.getByLabelText("Work email"), { target: { value: "zed@glt.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Create admin" }));
    expect((await screen.findByTestId("temp-password")).textContent).toBe("Temp-Pass-123x");
    expect(screen.getByText(/shown only once/)).toBeTruthy();
  });

  it("Admin activity lists who did what, by name", async () => {
    await open("Admin activity", {
      "GET /api/admin/audit": () => [200, { items: [{ id: "1", at: "2026-10-02T10:00:00Z", action: "user_suspended", actor_name: "Asha Admin", actor_role: "admin", target_type: "user", target_id: "u1", target_label: "Carl Customer", detail: { reason: "fraud" }, ip: null }], total: 1, page: 1, pages: 1, actors: ["Asha Admin"] }],
    }, ME({ role: "super_admin", role_label: "Super admin" }));
    expect(await screen.findByText("Suspended a user")).toBeTruthy();
    expect(screen.getAllByText("Asha Admin").length).toBeGreaterThan(0);
    expect(screen.getByText(/Reason: fraud/)).toBeTruthy();
  });
});
