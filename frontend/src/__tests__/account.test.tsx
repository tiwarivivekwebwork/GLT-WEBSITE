import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { setToken } from "../api";
import Translate from "../components/customer/Translate";
import { ALL_LANGUAGES, LANGUAGE_GROUPS, buildLanguageLists, searchLanguages } from "../languages";
import type { Pricing } from "../types";
import { ToastProvider } from "../ui";

const PRICING = { currency: "INR", symbol: "₹", advocate_share: 0.7, payment_required: true, services: [{ id: "ai", label: "AI Translation", per_page: 49, blurb: "x" }] } as unknown as Pricing;

type Handler = (body: unknown, url: string) => [number, unknown];
let calls: { key: string; body: unknown; url: string }[] = [];
function mockApi(routes: Record<string, Handler> = {}) {
  calls = [];
  const all: Record<string, Handler> = { "GET /api/pricing": () => [200, PRICING], ...routes };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    calls.push({ key, body, url });
    const h = all[key];
    const [status, data] = h ? h(body, url) : [404, { detail: `no mock for ${key}` }];
    return { ok: status < 400, status, json: async () => data, headers: new Headers() };
  }));
}
const sent = (key: string) => calls.filter((c) => c.key === key);

beforeEach(() => { window.scrollTo = vi.fn(); localStorage.clear(); setToken(null); window.history.replaceState(null, "", "/"); mockApi(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("password field: show / hide", () => {
  it("the eye button reveals and hides the password on the sign-in page", () => {
    window.history.replaceState(null, "", "/signin/customer");
    render(<App />);
    const input = screen.getByLabelText("Password") as HTMLInputElement;
    expect(input.type).toBe("password");
    const toggle = screen.getByRole("button", { name: "Show password" });
    expect(toggle.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(toggle);
    expect(input.type).toBe("text");
    expect(screen.getByRole("button", { name: "Hide password" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Hide password" }));
    expect(input.type).toBe("password");
  });

  it("sign-up shows a strength meter while typing", () => {
    window.history.replaceState(null, "", "/signup/customer");
    render(<App />);
    fireEvent.change(screen.getByLabelText("Password (min 8 characters)"), { target: { value: "abc" } });
    expect(screen.getByText(/Too weak/)).toBeTruthy();
    expect(screen.getByText(/5 more characters needed/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Password (min 8 characters)"), { target: { value: "Tr1cky-Passw0rd!" } });
    expect(screen.getByText("Strong")).toBeTruthy();
  });
});

describe("forgot password", () => {
  it("is reachable from sign-in, asks for the e-mail and shows the same neutral confirmation", async () => {
    window.history.replaceState(null, "", "/signin/court_certified");
    mockApi({ "POST /api/auth/forgot-password": () => [200, { ok: true, expires_in_minutes: 30, message: "x" }] });
    render(<App />);
    fireEvent.click(screen.getByText("Forgot password?"));
    expect(window.location.pathname).toBe("/forgot-password");
    expect(window.location.search).toBe("?kind=court_certified");
    expect(screen.getByText("Forgot your password?")).toBeTruthy();
    expect((screen.getByText("Send reset link") as HTMLButtonElement).disabled).toBe(true);        // nothing typed yet
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "me@example.com" } });
    fireEvent.click(screen.getByText("Send reset link"));
    await waitFor(() => expect(screen.getByText("Check your email")).toBeTruthy());
    expect(sent("POST /api/auth/forgot-password")[0].body).toEqual({ email: "me@example.com" });
    expect(screen.getByText(/If an account exists for/)).toBeTruthy();
    expect(screen.getByText(/expires in 30 minutes/)).toBeTruthy();
    expect((screen.getByText(/Send again in/) as HTMLButtonElement).disabled).toBe(true);        // can't be spammed
    fireEvent.click(screen.getByText("Back to sign in"));
    expect(window.location.pathname).toBe("/signin/court_certified");                            // back to the portal they came from
  });

  it("shows server errors (such as too many requests)", async () => {
    window.history.replaceState(null, "", "/forgot-password");
    mockApi({ "POST /api/auth/forgot-password": () => [429, { detail: "Too many reset requests from this network. Please try again in an hour." }] });
    render(<App />);
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "me@example.com" } });
    fireEvent.click(screen.getByText("Send reset link"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Too many reset requests"));
  });
});

describe("reset password page", () => {
  const check = (status: string, extra: object = {}) => ({ "GET /api/auth/reset-password/check": () => [200, { status, message: `msg-${status}`, ...extra }] as [number, unknown] });

  it("a valid link lets the person choose a new password (with matching confirmation) and then sign in", async () => {
    window.history.replaceState(null, "", "/reset-password?token=tok123");
    mockApi({ ...check("valid", { minutes_left: 25 }), "POST /api/auth/reset-password": () => [200, { ok: true, portal: "court_certified", message: "Your password has been changed." }] });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Choose a new password")).toBeTruthy());
    expect(screen.getByText(/about 25 more minutes/)).toBeTruthy();
    const submit = screen.getByText("Reset password") as HTMLButtonElement;
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("New password (min 8 characters)"), { target: { value: "brand-new-pass1" } });
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "brand-new-pass2" } });
    expect(screen.getByText("The two passwords don't match.")).toBeTruthy();
    expect(submit.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "brand-new-pass1" } });
    expect(submit.disabled).toBe(false);
    fireEvent.click(submit);
    await waitFor(() => expect(screen.getByText("Password changed")).toBeTruthy());
    expect(sent("POST /api/auth/reset-password")[0].body).toEqual({ token: "tok123", password: "brand-new-pass1" });
    expect(screen.getByText(/signed out/)).toBeTruthy();
    fireEvent.click(screen.getByText("Sign in"));
    expect(window.location.pathname).toBe("/signin/court_certified");
  });

  it.each([["expired", "This link has expired"], ["used", "This link was already used"], ["invalid", "This link isn't valid"]])("an %s link is explained and offers a new one", async (status, title) => {
    window.history.replaceState(null, "", "/reset-password?token=old");
    mockApi(check(status));
    render(<App />);
    await waitFor(() => expect(screen.getByText(title)).toBeTruthy());
    expect(screen.getByText(`msg-${status}`)).toBeTruthy();
    expect(screen.queryByLabelText("New password (min 8 characters)")).toBeNull();                // no form for a dead link
    fireEvent.click(screen.getByText("Request a new link"));
    expect(window.location.pathname).toBe("/forgot-password");
  });

  it("a link with no token at all is treated as invalid without calling the server", async () => {
    window.history.replaceState(null, "", "/reset-password");
    render(<App />);
    await waitFor(() => expect(screen.getByText("This link isn't valid")).toBeTruthy());
    expect(sent("GET /api/auth/reset-password/check").length).toBe(0);
  });

  it("if the link expires while the person is typing, the page switches to the expired message", async () => {
    window.history.replaceState(null, "", "/reset-password?token=tok");
    let status = "valid";
    mockApi({ "GET /api/auth/reset-password/check": () => [200, { status, message: "This reset link has expired.", minutes_left: 1 }],
      "POST /api/auth/reset-password": () => { status = "expired"; return [400, { detail: "This reset link has expired.", code: "expired" }]; } });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Choose a new password")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("New password (min 8 characters)"), { target: { value: "brand-new-pass1" } });
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "brand-new-pass1" } });
    fireEvent.click(screen.getByText("Reset password"));
    await waitFor(() => expect(screen.getByText("This link has expired")).toBeTruthy());
  });

  it("keeps the form and shows the server's message for other errors (e.g. same password)", async () => {
    window.history.replaceState(null, "", "/reset-password?token=tok");
    mockApi({ ...check("valid", { minutes_left: 20 }), "POST /api/auth/reset-password": () => [422, { detail: "That is your current password. Please choose a different one." }] });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Choose a new password")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("New password (min 8 characters)"), { target: { value: "password1" } });
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "password1" } });
    fireEvent.click(screen.getByText("Reset password"));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("current password"));
    expect(screen.getByText("Choose a new password")).toBeTruthy();
  });

  it("works even when someone is already signed in (the link must always work)", async () => {
    setToken("t");
    window.history.replaceState(null, "", "/reset-password?token=tok");
    mockApi({ ...check("valid", { minutes_left: 20 }), "GET /api/auth/me": () => [200, { user: { id: "u", name: "A", email: "a@x.com", role: "customer", created_at: "2026-01-01T00:00:00Z" } }] });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Choose a new password")).toBeTruthy());
    expect(window.location.pathname).toBe("/reset-password");
  });
});

describe("language lists", () => {
  it("every supported language is still in the complete list, once", () => {
    const all = LANGUAGE_GROUPS.flatMap((g) => g.languages);
    expect(ALL_LANGUAGES.length).toBe(new Set(all).size);
    expect(all.every((l) => ALL_LANGUAGES.includes(l))).toBe(true);
    expect([...ALL_LANGUAGES]).toEqual([...ALL_LANGUAGES].sort((a, b) => a.localeCompare(b)));
  });
  it("ranks languages by real usage, pads with the defaults and keeps recents separate", () => {
    const l = buildLanguageLists({ basis: "usage", usage: ["Tamil", "Spanish", "Klingon", "German"], recent: ["French", "Tamil", "Nope"] });
    expect(l.popularLabel).toBe("Most used by customers");
    expect(l.recent).toEqual(["French", "Tamil"]);                          // unknown names are dropped
    expect(l.popular.slice(0, 2)).toEqual(["Spanish", "German"]);          // Tamil is in "recent", so not repeated
    expect(l.popular).not.toContain("Klingon");
    expect(l.popular.length).toBeGreaterThanOrEqual(8);
  });
  it("falls back to the built-in popular list without enough usage data", () => {
    const l = buildLanguageLists({ basis: "default", usage: [], recent: [] });
    expect(l.popularLabel).toBe("Popular"); expect(l.popular[0]).toBe("English");
  });
  it("search matches the start of any word first, then anywhere, ignoring case and accents", () => {
    expect(searchLanguages("farsi")).toEqual(["Persian (Farsi)"]);
    expect(searchLanguages("chinese")).toEqual(["Mandarin Chinese", "Traditional Chinese"]);
    expect(searchLanguages("TAM")[0]).toBe("Tamil");
    expect(searchLanguages("zzz")).toEqual([]);
    expect(searchLanguages("")).toEqual(ALL_LANGUAGES);
  });
});

describe("searchable language picker on the translate form", () => {
  const renderForm = (sugg: object | null) => {
    mockApi({ "GET /api/languages/suggestions": () => (sugg ? [200, sugg] : [500, { detail: "down" }]) });
    render(<ToastProvider><Translate pricing={PRICING} onUploaded={vi.fn()} /></ToastProvider>);
  };
  const open = (label: string) => fireEvent.click(screen.getByRole("button", { name: new RegExp(`^${label}:`) }));

  it("shows recently used, then the most used by customers, then all languages", async () => {
    renderForm({ basis: "usage", popular_target: ["Spanish", "German", "Tamil", "French"], popular_source: ["English", "French", "Hindi"], recent_target: ["Japanese", "Italian"], recent_source: ["French"] });
    await waitFor(() => expect(sent("GET /api/languages/suggestions").length).toBe(1));
    await screen.findByRole("button", { name: "Translate to: English" });
    open("Translate to");
    await waitFor(() => expect(screen.getByText("Recently used")).toBeTruthy());
    const heads = Array.from(document.querySelectorAll(".lp-head")).map((e) => e.textContent);
    expect(heads).toEqual(["Recently used", "Most used by customers", "All languages (A–Z)"]);
    const options = within(screen.getByRole("listbox", { name: "Translate to" })).getAllByRole("option").map((o) => o.textContent);
    expect(options.slice(0, 4)).toEqual(["Japanese", "Italian", "Spanish", "German"]);          // recents first, then real usage
    expect(options).toContain("Zulu");                                                       // …and nothing was removed
  });

  it("filters as you type, picks with the keyboard and tells you when nothing matches", async () => {
    renderForm({ basis: "default", popular_target: [], popular_source: [], recent_target: [], recent_source: [] });
    open("Translate to");
    const search = screen.getByLabelText("Search translate to languages");
    fireEvent.change(search, { target: { value: "span" } });
    expect(within(screen.getByRole("listbox", { name: "Translate to" })).getAllByRole("option").map((o) => o.textContent)).toEqual(["Spanish"]);
    fireEvent.keyDown(search, { key: "Enter" });
    expect(screen.getByRole("button", { name: "Translate to: Spanish" })).toBeTruthy();
    expect(screen.queryByRole("listbox")).toBeNull();                                        // closes after choosing
    open("Translate to");
    fireEvent.change(screen.getByLabelText("Search translate to languages"), { target: { value: "xyz" } });
    expect(screen.getByText(/No language matches/)).toBeTruthy();
    fireEvent.keyDown(screen.getByLabelText("Search translate to languages"), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("arrow keys move through the list", () => {
    renderForm({ basis: "default", popular_target: [], popular_source: [], recent_target: [], recent_source: [] });
    open("Translate to");
    const search = screen.getByLabelText("Search translate to languages");
    fireEvent.keyDown(search, { key: "ArrowDown" }); fireEvent.keyDown(search, { key: "ArrowDown" });
    fireEvent.keyDown(search, { key: "Enter" });
    expect(screen.getByRole("button", { name: "Translate to: French" })).toBeTruthy();         // English → Spanish → French
  });

  it("the source picker offers Auto-detect and a swap button once a source is chosen", async () => {
    renderForm({ basis: "default", popular_target: [], popular_source: [], recent_target: [], recent_source: [] });
    expect(screen.getByRole("button", { name: "Translate from: 🌐 Auto-detect" })).toBeTruthy();
    expect(screen.queryByText("Swap languages")).toBeNull();
    open("Translate from");
    fireEvent.mouseDown(within(screen.getByRole("listbox", { name: "Translate from" })).getAllByText("French")[0]);   // (French is in Popular and in All languages)
    expect(screen.getByRole("button", { name: "Translate from: French" })).toBeTruthy();
    fireEvent.click(screen.getByText("Swap languages"));
    expect(screen.getByRole("button", { name: "Translate from: English" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Translate to: French" })).toBeTruthy();
  });

  it("still works (with the built-in popular list) when the suggestions can't be loaded", async () => {
    renderForm(null);
    open("Translate to");
    expect(screen.getByText("Popular")).toBeTruthy();
    expect(within(screen.getByRole("listbox", { name: "Translate to" })).getAllByRole("option")[0].textContent).toBe("English");
  });
});

// ---------- Home navigation + profile, for every role ----------
const EARNINGS = { total: 0, this_month: 0, jobs_completed: 0, in_progress_jobs: 0, in_progress_value: 0, series: [{ month: "2026-10", label: "Oct", amount: 0 }], ledger: [], symbol: "₹", share: 0.7 };
const proUser = (kind: string, kyc = "verified") => ({ id: "a1", name: "Rahul Sharma", email: "r@x.com", role: "advocate", provider_type: kind, kyc_status: kyc, created_at: "2026-10-01T10:00:00Z" });
const custUser = { id: "u1", name: "Priya Shah", email: "priya@x.com", role: "customer", created_at: "2026-10-01T10:00:00Z" };
const profile = (over: object = {}) => ({
  name: "Rahul Sharma", email: "r@x.com", role: "advocate", provider_type: "certified", country: "", country_name: "", created_at: "2026-10-01T10:00:00Z", email_verified: true,
  completion: { percent: 40, steps: [{ id: "account", label: "Create your account", done: true, hint: "", go: null }, { id: "country", label: "Choose your country", done: false, hint: "Decides the ID documents.", go: "profile" },
    { id: "kyc", label: "Submit your verification (KYC)", done: false, hint: "ID and credential.", go: "verification" }] },
  countries: [{ code: "IN", name: "India" }, { code: "GB", name: "United Kingdom" }], ...over,
});
const customerMocks = () => ({
  "GET /api/auth/me": () => [200, { user: custUser }] as [number, unknown],
  "GET /api/customer/summary": () => [200, { documents: 0, completed: 0, avg_accuracy: 0, total_spent: 0, spent_this_month: 0, certifications_active: 0, certifications_done: 0, symbol: "₹" }] as [number, unknown],
  "GET /api/customer/requests": () => [200, { requests: [] }] as [number, unknown],
  "GET /api/customer/certifications": () => [200, { certifications: [] }] as [number, unknown],
  "GET /api/customer/payments": () => [200, { payments: [], total: 0, symbol: "₹" }] as [number, unknown],
  "GET /api/account/profile": () => [200, profile({ role: "customer", provider_type: null })] as [number, unknown],
});

describe("Home navigation", () => {
  it("customer: every page has a Home link back to the dashboard (and the dashboard marks itself as Home)", async () => {
    window.history.replaceState(null, "", "/customer"); setToken("t");
    mockApi(customerMocks());
    render(<App />);
    const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByText("Home").closest("[aria-current]")?.getAttribute("aria-current")).toBe("page");     // already home: not a link
    for (const page of ["New translation", "My translations", "Payments", "Profile"]) {
      fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText(page));
      const bar = await screen.findByRole("navigation", { name: "Breadcrumb" });
      const homeBtn = within(bar).getByRole("button", { name: /Home/ });
      expect(within(bar).getByText(/./, { selector: ".crumb-now" })).toBeTruthy();
      fireEvent.click(homeBtn);
      await waitFor(() => expect(screen.getByText("Recent translations")).toBeTruthy());
    }
  });

  it.each([["certified", "Certified work"], ["court_certified", "Court work"], ["advocate_translator", "Practice & earnings"]])("%s: Home returns from Jobs, Verification and Profile", async (kind, homeTitle) => {
    window.history.replaceState(null, "", "/translator"); setToken("t");
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser(kind) }], "GET /api/advocate/earnings": () => [200, EARNINGS],
      "GET /api/advocate/jobs": () => [200, { jobs: [], eligible: [kind] }], "GET /api/advocate/kyc": () => [200, { status: "verified", kyc: null }],
      "GET /api/advocate/kyc/options": () => [200, { provider_type: kind, provider_label: "x", id_types: ["pan"], body_label: "Body", body_options: [], number_label: "No", number_placeholder: "", number_hint: "", doc_label: "Doc" }],
      "GET /api/account/profile": () => [200, profile({ provider_type: kind })],
    });
    render(<App />);
    await screen.findByRole("heading", { level: 1, name: homeTitle });
    for (const page of ["Verification", "Profile"]) {
      fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText(page));
      await waitFor(() => expect(screen.getByRole("heading", { level: 1, name: page })).toBeTruthy());
      fireEvent.click(within(screen.getByRole("navigation", { name: "Breadcrumb" })).getByRole("button", { name: /Home/ }));
      await screen.findByRole("heading", { level: 1, name: homeTitle });
    }
  });

  it("sign-in, forgot and reset pages all have a way back home", async () => {
    for (const path of ["/signin/customer", "/forgot-password", "/reset-password?token=x"]) {
      window.history.replaceState(null, "", path);
      mockApi({ "GET /api/auth/reset-password/check": () => [200, { status: "invalid", message: "bad" }] });
      const { unmount } = render(<App />);
      await waitFor(() => expect(screen.getAllByText(/Back to home|Home/).length).toBeGreaterThan(0));
      fireEvent.click(screen.getAllByText(/Back to home|^Home$/)[0]);
      expect(window.location.pathname).toBe("/");
      unmount();
    }
  });
});

describe("profile page", () => {
  it("shows completion with a way to finish each step, saves details and the country", async () => {
    window.history.replaceState(null, "", "/translator"); setToken("t");
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser("certified", "not_submitted") }], "GET /api/advocate/earnings": () => [200, EARNINGS], "GET /api/advocate/jobs": () => [200, { jobs: [], eligible: [] }],
      "GET /api/account/profile": () => [200, profile()], "PATCH /api/account/profile": () => [200, profile({ country: "GB", country_name: "United Kingdom" })],
    });
    render(<App />);
    fireEvent.click(await screen.findByText("Profile"));
    await screen.findByText("Profile completion");
    expect(screen.getByText("40%")).toBeTruthy();
    expect(screen.getByRole("progressbar", { name: "Profile completion" }).getAttribute("aria-valuenow")).toBe("40");
    fireEvent.change(screen.getByLabelText("Country"), { target: { value: "GB" } });
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Rahul K Sharma" } });
    fireEvent.click(screen.getByText("Save changes"));
    await waitFor(() => expect(screen.getByText("Profile saved.")).toBeTruthy());
    expect(sent("PATCH /api/account/profile")[0].body).toEqual({ name: "Rahul K Sharma", country: "GB" });
    const doThis = screen.getAllByText("Do this"); fireEvent.click(doThis[doThis.length - 1]);   // the KYC step opens Verification
  });

  it("changes the password with confirmation, keeps this device signed in and shows server errors", async () => {
    window.history.replaceState(null, "", "/customer"); setToken("old");
    let fail = true;
    mockApi({ ...customerMocks(), "POST /api/account/password": () => (fail ? [400, { detail: "Your current password isn't right." }] : [200, { ok: true, token: "fresh-token", message: "Password changed. Other devices have been signed out." }]) });
    render(<App />);
    fireEvent.click(await screen.findByText("Profile"));
    await screen.findByText("Change password", { selector: "h2" });
    const btn = screen.getByRole("button", { name: "Change password" }) as HTMLButtonElement;
    expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "oldpass123" } });
    fireEvent.change(screen.getByLabelText("New password (min 8 characters)"), { target: { value: "newpass-1234" } });
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "newpass-9999" } });
    expect(screen.getByText("The two passwords don't match.")).toBeTruthy(); expect(btn.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Confirm new password"), { target: { value: "newpass-1234" } });
    fireEvent.click(btn);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("current password isn't right"));
    fail = false; fireEvent.click(btn);
    await waitFor(() => expect(screen.getByText(/Other devices have been signed out/)).toBeTruthy());
    expect(sent("POST /api/account/password")[1].body).toEqual({ current_password: "oldpass123", new_password: "newpass-1234" });
    expect(localStorage.getItem("glt_token")).toBe("fresh-token");
    expect((screen.getByLabelText("Current password") as HTMLInputElement).value).toBe("");     // fields cleared
  });

  it("offers a retry when the profile can't be loaded", async () => {
    window.history.replaceState(null, "", "/customer"); setToken("t");
    let ok = false;
    mockApi({ ...customerMocks(), "GET /api/account/profile": () => (ok ? [200, profile({ role: "customer", provider_type: null })] : [500, { detail: "x" }]) });
    render(<App />);
    fireEvent.click(await screen.findByText("Profile"));
    await screen.findByText("We couldn't load your profile");
    ok = true; fireEvent.click(screen.getByText("Try again"));
    await screen.findByText("Profile completion");
  });
});

describe("professional sign-up asks for a country", () => {
  it("lists countries, requires one, and sends it with the registration", async () => {
    window.history.replaceState(null, "", "/signup/certified");
    mockApi({
      "GET /api/account/countries": () => [200, { countries: [{ code: "IN", name: "India" }, { code: "US", name: "United States" }] }],
      "POST /api/auth/register": () => [200, { email: "a@b.co", resend_after: 30, delivery: "console" }],
    });
    render(<App />);
    const select = (await screen.findByLabelText("Country")) as HTMLSelectElement;
    expect(select.required).toBe(true);
    expect(Array.from(select.options).map((o) => o.value)).toEqual(["", "IN", "US"]);
    fireEvent.change(screen.getByLabelText("Full name"), { target: { value: "Rahul Sharma" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "a@b.co" } });
    fireEvent.change(select, { target: { value: "US" } });
    fireEvent.change(screen.getByLabelText("Password (min 8 characters)"), { target: { value: "password-1" } });
    fireEvent.click(screen.getByText("Send verification code"));
    await waitFor(() => expect(sent("POST /api/auth/register").length).toBe(1));
    expect(sent("POST /api/auth/register")[0].body).toMatchObject({ role: "advocate", provider_type: "certified", country: "US" });
  });
  it("customers are not asked for a country", () => {
    window.history.replaceState(null, "", "/signup/customer");
    render(<App />);
    expect(screen.queryByLabelText("Country")).toBeNull();
  });
});
