import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { getAdminToken, setAdminToken, setToken } from "../api";

interface Call { method: string; url: string; auth: string | null; body?: Record<string, unknown> }
type Handler = (call: Call) => [number, unknown];
let calls: Call[] = [];
const adminCalls = () => calls.filter((c) => c.url.startsWith("/api/admin") && !c.url.endsWith("/admin/status"));   // (the public status check is not "admin data")
const decisionCall = () => calls.find((c) => c.method === "POST" && c.url.endsWith("/decision"));

function mock(routes: Record<string, Handler>) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const call: Call = { method, url, auth: headers.Authorization ?? null, body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    const handler = routes[`${method} ${url.split("?")[0]}`];
    const [status, data] = handler ? handler(call) : [404, { detail: `no mock for ${method} ${url}` }];
    return { ok: status < 400, status, json: async () => data, blob: async () => new Blob(["%PDF-fake"], { type: "application/pdf" }), headers: new Headers() };
  }));
}

const sub = (over: Record<string, unknown> = {}) => ({
  user_id: "u1", account_name: "Rahul Sharma", account_email: "rahul@example.com", role: "advocate", provider_type: "advocate_translator", provider_label: "Advocate Translator",
  full_name: "Rahul Sharma", credential_body: "Bar Council of Delhi", credential_no: "D/1234/2015", phone: "9876543210", city: "Delhi", id_type: "pan", id_masked: "XXXXXX234E",
  status: "pending", method: "awaiting manual review", reviewer_note: "", submitted_at: "2026-10-01T10:00:00Z", decided_at: null,
  checks: [{ name: "Legal name", passed: true, detail: "ok" }, { name: "Name matches account", passed: false, detail: "Legal name differs from the name on your account (manual review needed)." }], ...over,
});
const listing = (rows: unknown[], counts = { pending: rows.length, verified: 0, rejected: 0 }): [number, unknown] => [200, { submissions: rows, counts }];
const OVERVIEW = { users: { customers: 4, professionals: 2, suspended: 0 }, kyc: { pending: 1, verified: 1, rejected: 0, not_submitted: 0 }, orders: { total: 3, processing: 0, completed: 3, failed: 0 },
  jobs: { open: 0, in_progress: 0, completed: 0 }, payments: { succeeded: 2, failed: 0, revenue: 500, currency: "INR", symbol: "₹" }, admins: { total: 1, active: 1 } };
const LOGIN: Record<string, Handler> = { "GET /api/admin/overview": () => [200, OVERVIEW], "POST /api/admin/login": (c) => (c.body?.key === "right-key" ? [200, { token: "ADMINTOKEN", expires_in: 7200 }] : [401, { detail: "Invalid admin key" }]) };

async function signIn() {
  fireEvent.change(await screen.findByLabelText("Admin key"), { target: { value: "right-key" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  fireEvent.click(await screen.findByRole("button", { name: "Verification" }));   // the console opens on Overview; applications are one click away
  await screen.findByText("Verification applications");
}

beforeEach(() => {
  window.scrollTo = vi.fn(); localStorage.clear(); sessionStorage.clear(); setToken(null); setAdminToken(null);
  window.history.replaceState(null, "", "/admin");
  URL.createObjectURL = vi.fn(() => "blob:doc"); URL.revokeObjectURL = vi.fn();
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("admin route and protection", () => {
  it("/admin asks for the admin key and shows no admin data, even to a signed-in customer", async () => {
    setToken("customer-token");
    mock({ "GET /api/auth/me": () => [200, { user: { id: "c1", name: "Priya", email: "p@x.com", role: "customer", created_at: "2026-10-01T10:00:00Z" } }] });
    render(<App />);
    expect(await screen.findByText("Administrator sign in")).toBeTruthy();
    expect(window.location.pathname).toBe("/admin");                      // not bounced to the customer portal
    expect(screen.queryByText("Verification applications")).toBeNull();
    expect(adminCalls()).toEqual([]);                                     // nothing admin-related was requested
    expect(calls.some((c) => c.auth === "Bearer customer-token" && c.url.startsWith("/api/admin"))).toBe(false);
  });

  it("a wrong key shows the server's message and leaves no session behind", async () => {
    mock(LOGIN);
    render(<App />);
    fireEvent.change(await screen.findByLabelText("Admin key"), { target: { value: "nope" } });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await screen.findByText("Invalid admin key");
    expect(getAdminToken()).toBeNull(); expect(sessionStorage.getItem("glt_admin_token")).toBeNull();
    expect(calls[0].auth).toBeNull();                                     // the login request carries no user token
    expect(screen.queryByText("Verification applications")).toBeNull();
  });

  it("signing in stores only the short-lived token (per tab) and uses it as the Bearer token", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub()]) });
    render(<App />);
    await signIn();
    expect(sessionStorage.getItem("glt_admin_token")).toBe("ADMINTOKEN");
    expect(localStorage.getItem("glt_admin_token")).toBeNull();
    expect(JSON.stringify(sessionStorage) + JSON.stringify(localStorage)).not.toContain("right-key");   // the key itself is never stored
    expect(calls.find((c) => c.url.startsWith("/api/admin/kyc"))!.auth).toBe("Bearer ADMINTOKEN");
    expect(screen.queryByLabelText("Admin key")).toBeNull();               // the sign-in form is gone once signed in
  });

  it("an expired session sends the admin back to sign-in with a message", async () => {
    setAdminToken("OLD");
    mock({ "GET /api/admin/overview": () => [401, { detail: "Your admin session has expired or is invalid. Please sign in again." }] });
    render(<App />);
    await screen.findByText(/session has expired/);
    expect(screen.getByText("Administrator sign in")).toBeTruthy();
    expect(getAdminToken()).toBeNull();
  });

  it("signing out clears the session", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub()]) });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: /Sign out/ }));
    expect(await screen.findByText("Administrator sign in")).toBeTruthy();
    expect(getAdminToken()).toBeNull(); expect(sessionStorage.getItem("glt_admin_token")).toBeNull();
  });
});

describe("pending applications", () => {
  it("lists applicants with name, email, account type, credential, status and date", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub(), sub({ user_id: "u2", account_name: "Asha Bose", account_email: "asha@example.com", provider_type: "court_certified", provider_label: "Court Certified Translator", credential_no: "HC-DEL-2019-77" })], { pending: 2, verified: 3, rejected: 1 }) });
    render(<App />);
    await signIn();
    const table = within(screen.getByRole("table"));
    expect(table.getByText("Rahul Sharma")).toBeTruthy(); expect(table.getByText("rahul@example.com")).toBeTruthy();
    expect(table.getByText("Advocate Translator")).toBeTruthy(); expect(table.getByText("Court Certified Translator")).toBeTruthy();
    expect(table.getByText("D/1234/2015")).toBeTruthy(); expect(table.getAllByText("Pending review").length).toBe(2);
    expect(table.getAllByText("1 check needs attention").length).toBe(2);        // the failed name check is flagged right in the list
    expect(screen.getByRole("tab", { name: /Pending review/ }).textContent).toContain("2");     // counts on the tabs
    expect(screen.getByRole("tab", { name: /Approved/ }).textContent).toContain("3");
  });

  it("shows an empty state, and the refresh button reloads from the server", async () => {
    let n = 0;
    mock({ ...LOGIN, "GET /api/admin/kyc": () => (++n === 1 ? listing([]) : listing([sub()])) });
    render(<App />);
    await signIn();
    expect(await screen.findByText("All caught up")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Refresh applications" }));
    await screen.findByText("Rahul Sharma");
    expect(adminCalls().filter((c) => c.url.startsWith("/api/admin/kyc")).length).toBe(2);
  });

  it("shows an error with a retry when the list can't be loaded", async () => {
    let n = 0;
    mock({ ...LOGIN, "GET /api/admin/kyc": () => (++n === 1 ? [500, { detail: "Database unavailable" }] : listing([sub()])) });
    render(<App />);
    await signIn();
    expect((await screen.findByRole("alert")).textContent).toContain("Database unavailable");
    fireEvent.click(screen.getByText("Try again"));
    expect(await screen.findByText("Rahul Sharma")).toBeTruthy();
  });

  it("search narrows the list by name, email or registration number, and can be cleared", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub(), sub({ user_id: "u2", account_name: "Asha Bose", account_email: "asha@example.com", credential_no: "HC-DEL-2019-77" })], { pending: 2, verified: 0, rejected: 0 }) });
    render(<App />);
    await signIn();
    const box = screen.getByLabelText("Search applications");
    fireEvent.change(box, { target: { value: "hc-del" } });                        // registration number, any case
    expect(within(screen.getByRole("table")).queryByText("Rahul Sharma")).toBeNull();
    expect(within(screen.getByRole("table")).getByText("Asha Bose")).toBeTruthy();
    expect(screen.getByText("1 of 2")).toBeTruthy();
    fireEvent.change(box, { target: { value: "nobody" } });
    expect(await screen.findByText("No matches")).toBeTruthy();
    fireEvent.click(screen.getByText("Clear search"));
    expect(within(screen.getByRole("table")).getByText("Rahul Sharma")).toBeTruthy();
    expect(within(screen.getByRole("table")).getByText("Asha Bose")).toBeTruthy();
  });

  it("flags applications whose automated checks all passed, and says how long they've waited", async () => {
    const hourAgo = new Date(Date.now() - 3 * 3600_000).toISOString();
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub({ checks: [{ name: "Legal name", passed: true, detail: "ok" }], submitted_at: hourAgo })]) });
    render(<App />);
    await signIn();
    const table = within(screen.getByRole("table"));
    expect(table.getByText("All checks passed")).toBeTruthy();
    expect(table.getByText("waiting 3 h")).toBeTruthy();
  });

  it("switching tabs asks the server for that status", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": (c) => (c.url.includes("status=verified") ? listing([sub({ status: "verified", decided_at: "2026-10-02T09:00:00Z" })], { pending: 0, verified: 1, rejected: 0 }) : listing([sub()], { pending: 1, verified: 1, rejected: 0 })) });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("tab", { name: /Approved/ }));
    await waitFor(() => expect(within(screen.getByRole("table")).getByText("Approved")).toBeTruthy());
    expect(calls.some((c) => c.url === "/api/admin/kyc?status=verified")).toBe(true);
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();      // already approved: only Review / Revoke
    expect(screen.getByRole("button", { name: "Revoke" })).toBeTruthy();
  });
});

describe("approving and rejecting", () => {
  it("approve asks for confirmation, sends the decision with the admin token, then refreshes the list", async () => {
    let decided = false;
    mock({
      ...LOGIN,
      "GET /api/admin/kyc": () => (decided ? listing([], { pending: 0, verified: 1, rejected: 0 }) : listing([sub()])),
      "POST /api/admin/kyc/u1/decision": () => { decided = true; return [200, { user_id: "u1", status: "verified", unchanged: false }]; },
    });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("Approve Rahul Sharma?")).toBeTruthy();
    expect(dialog.getByText(/Some automated checks need your attention/)).toBeTruthy();     // the failed name check is surfaced before approving
    expect(decisionCall()).toBeUndefined();                                                 // nothing is sent until confirmed
    fireEvent.click(dialog.getByRole("button", { name: "Confirm approval" }));
    await screen.findByText(/approved — their portal is now unlocked/);
    const post = decisionCall()!;
    expect(post.auth).toBe("Bearer ADMINTOKEN"); expect(post.body).toEqual({ decision: "verified", note: "" });
    await screen.findByText("All caught up");                                               // list refreshed: it left the pending tab
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("rejecting requires a reason of at least 5 characters and sends it", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub()]), "POST /api/admin/kyc/u1/decision": () => [200, { user_id: "u1", status: "rejected", unchanged: false }] });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    const dialog = within(await screen.findByRole("dialog"));
    const submit = dialog.getByRole("button", { name: "Reject application" });
    expect(submit.hasAttribute("disabled")).toBe(true);
    fireEvent.change(dialog.getByLabelText(/Reason/), { target: { value: "bad" } });
    expect(submit.hasAttribute("disabled")).toBe(true);                                      // too short
    fireEvent.change(dialog.getByLabelText(/Reason/), { target: { value: "The ID scan is blurry" } });
    expect(submit.hasAttribute("disabled")).toBe(false);
    fireEvent.click(submit);
    await screen.findByText(/application was rejected/);
    expect(decisionCall()!.body).toEqual({ decision: "rejected", note: "The ID scan is blurry" });
  });

  it("revoking tells the admin how many in-progress jobs went back to the job board", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub({ status: "verified" })]), "POST /api/admin/kyc/u1/decision": () => [200, { user_id: "u1", status: "rejected", unchanged: false, released_jobs: 2 }] });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: "Revoke" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText(/goes back to the job board/)).toBeTruthy();             // warned before confirming
    fireEvent.change(dialog.getByLabelText(/Reason/), { target: { value: "Credential found to be invalid" } });
    fireEvent.click(dialog.getByRole("button", { name: "Revoke approval" }));
    await screen.findByText(/2 jobs they were working on went back to the job board/);
  });

  it("a server error keeps the dialog open and explains what went wrong", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub()]), "POST /api/admin/kyc/u1/decision": () => [404, { detail: "No KYC submission for that user" }] });
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Confirm approval" }));
    await waitFor(() => expect(within(screen.getByRole("dialog")).getByRole("alert").textContent).toContain("No KYC submission"));
    expect(screen.getByRole("dialog")).toBeTruthy();
  });

  it("the review dialog shows the submitted details and opens documents with the admin token", async () => {
    mock({ ...LOGIN, "GET /api/admin/kyc": () => listing([sub()]), "GET /api/admin/kyc/u1/document/id": () => [200, {}] });
    const popup = { location: { href: "" }, opener: {}, close: vi.fn() };
    vi.stubGlobal("open", vi.fn(() => popup));
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: /Review/ }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText("Application details")).toBeTruthy();
    for (const text of ["9876543210", "Bar Council of Delhi", "XXXXXX234E", "Legal name differs from the name on your account (manual review needed)."]) expect(dialog.getByText(text)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: /View ID proof/ }));
    await waitFor(() => expect(popup.location.href).toBe("blob:doc"));
    expect(calls.find((c) => c.url === "/api/admin/kyc/u1/document/id")!.auth).toBe("Bearer ADMINTOKEN");
    expect(popup.opener).toBeNull();
  });
});

describe("the landing page has no admin button", () => {
  it("shows no link or button to the admin area anywhere (admin is reached only by typing /admin)", async () => {
    window.history.replaceState(null, "", "/");
    mock({ "GET /api/pricing": () => [200, { currency: "INR", symbol: "₹", advocate_share: 0.7, payment_required: true, services: [] }] });
    const { container } = render(<App />);
    await screen.findByText(/Translate legal documents/);
    expect(screen.queryByRole("link", { name: /admin/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /admin/i })).toBeNull();
    expect(container.querySelector('a[href="/admin"]')).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Open menu" }));               // nor in the phone menu
    expect(screen.queryByText(/admin/i)).toBeNull();
  });
});

describe("back to home from the admin pages", () => {
  const home = () => mock({ ...LOGIN, "GET /api/pricing": () => [200, { currency: "INR", symbol: "₹", advocate_share: 0.7, payment_required: true, services: [] }], "GET /api/admin/kyc": () => listing([sub()]) });

  it("the sign-in page has a visible Back to home button", async () => {
    home();
    render(<App />);
    fireEvent.click(screen.getByRole("button", { name: "← Back to home" }));
    expect(await screen.findByText(/Translate legal documents/)).toBeTruthy();
    expect(window.location.pathname).toBe("/");
  });

  it("the dashboard has Back to home, and the admin stays signed in when they return", async () => {
    home();
    render(<App />);
    await signIn();
    fireEvent.click(screen.getByRole("button", { name: /Back to the website/ }));
    expect(await screen.findByText(/Translate legal documents/)).toBeTruthy();
    expect(window.location.pathname).toBe("/");
    expect(getAdminToken()).toBe("ADMINTOKEN");                                       // leaving the page is not signing out
    cleanup();                                                                       // later the admin types /admin again
    window.history.replaceState(null, "", "/admin");
    render(<App />);
    expect(await screen.findByText("Awaiting KYC review")).toBeTruthy();        // straight back in (on the Overview), no key needed
  });
});
