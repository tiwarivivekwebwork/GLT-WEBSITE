import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { setToken } from "../api";
import { AccuracyBadge } from "../components/AccuracyBadge";
import AuthPage from "../components/AuthPage";
import { DownloadPanel } from "../components/DownloadPanel";
import { Checkout } from "../components/Checkout";
import Landing from "../components/Landing";
import type { Pricing, Quality, TranslationRequest } from "../types";
import { ToastProvider } from "../ui";

const PRICING: Pricing = {
  currency: "INR", symbol: "₹", advocate_share: 0.7, payment_required: true,
  services: [
    { id: "ai", label: "AI Translation", per_page: 49, blurb: "Instant." }, { id: "certified", label: "Certified Translation", per_page: 399, blurb: "Reviewed." },
    { id: "court_certified", label: "Court Certified", per_page: 799, blurb: "For court." }, { id: "advocate_translator", label: "Advocate Translator", per_page: 1299, blurb: "Personal." },
  ],
};
const QUALITY: Quality = { score: 88, label: "Good", notes: ["Segment 3 was illegible"], disclaimer: "Automated estimate, not a guarantee.",
  checks: [{ key: "completeness", label: "Completeness", score: 96, detail: "All text segments were translated." }, { key: "script", label: "Script check", score: null, detail: "Not applicable" }] };
const REQUEST: TranslationRequest = { id: "r1", original_filename: "lease.pdf", file_size: 2048, source_language: "French", target_language: "English", status: "completed", progress: 100, pages: 3,
  price: 147, payment_status: "unpaid", output_format: "pdf", quality: QUALITY, has_translation: true, created_at: "2026-10-01T10:00:00Z" };

type Handler = (body: unknown) => [number, unknown];
let routes: Record<string, Handler> = {};
function mockApi(extra: Record<string, Handler> = {}) {
  routes = { "GET /api/pricing": () => [200, PRICING], ...extra };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url.split("?")[0]}`;
    const h = routes[key];
    const [status, data] = h ? h(init?.body ? JSON.parse(String(init.body)) : undefined) : [404, { detail: `no mock for ${key}` }];
    return { ok: status < 400, status, json: async () => data, headers: new Headers() };
  }));
}

beforeEach(() => { window.scrollTo = vi.fn(); localStorage.clear(); setToken(null); window.history.replaceState(null, "", "/"); mockApi(); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("landing & sign-in", () => {
  it("Sign in offers just Customer and Translator; Translator opens the three translator types", () => {
    const go = vi.fn();
    render(<Landing user={null} go={go} />);
    expect(screen.queryByRole("listbox")).toBeNull();                       // closed until the button is clicked
    fireEvent.click(within(screen.getByRole("banner")).getByText("Sign in"));
    let options = within(screen.getByRole("listbox")).getAllByRole("option");
    expect(options.map((o) => within(o).getByText(/^(Customer|Translator)$/).textContent)).toEqual(["Customer", "Translator"]);
    fireEvent.click(options[1]);                                            // Translator: second level, menu stays open
    expect(go).not.toHaveBeenCalled();
    options = within(screen.getByRole("listbox")).getAllByRole("option");
    expect(options.map((o) => within(o).getByText(/^(Back|Certified Translator|Court Certified Translator|Advocate Translator)$/).textContent)).toEqual(["Back", "Certified Translator", "Court Certified Translator", "Advocate Translator"]);
    fireEvent.click(options[3]);
    expect(go).toHaveBeenCalledWith("/signin/advocate_translator");
    expect(screen.queryByRole("listbox")).toBeNull();                       // closes after choosing
    fireEvent.click(within(screen.getByRole("banner")).getByText("Sign in"));   // reopens at the first level, and Customer goes straight through
    fireEvent.click(within(screen.getByRole("listbox")).getAllByRole("option")[0]);
    expect(go).toHaveBeenCalledWith("/signin/customer");
  });

  it("the home page is simple: no pricing section, no FAQ, no admin button", () => {
    render(<Landing user={null} go={vi.fn()} />);
    expect(screen.queryByText(/Choose the level of assurance/)).toBeNull();
    expect(screen.queryByText("Questions, answered")).toBeNull();
    expect(screen.queryByText(/Services/)).toBeNull();
    expect(screen.queryByText("FAQ")).toBeNull();
    expect(screen.queryByRole("link", { name: /admin/i })).toBeNull();
    expect(screen.getAllByText("How it works").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/For translators/).length).toBeGreaterThan(0);
  });

  it("the dropdown works with the keyboard and closes on Escape", () => {
    const go = vi.fn();
    render(<Landing user={null} go={go} />);
    fireEvent.click(within(screen.getByRole("banner")).getByText("Sign in"));
    const list = screen.getByRole("listbox");
    fireEvent.keyDown(list, { key: "ArrowDown" });
    fireEvent.keyDown(list, { key: "Enter" });                              // Translator → second level
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "ArrowDown" });   // Back → Certified
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "Enter" });
    expect(go).toHaveBeenCalledWith("/signin/certified");
    fireEvent.click(within(screen.getByRole("banner")).getByText("Sign in"));
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("the theme toggle switches between light and dark and remembers the choice", () => {
    render(<Landing user={null} go={vi.fn()} />);
    const before = document.documentElement.dataset.theme;
    fireEvent.click(screen.getByRole("button", { name: /Switch to (dark|light) mode/ }));
    const after = document.documentElement.dataset.theme;
    expect(after).not.toBe(before);
    expect(localStorage.getItem("glt_theme")).toBe(after);
  });

  it("the Appearance menu sets light / dark / device and a colour theme, and remembers them", () => {
    render(<Landing user={null} go={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "Appearance" }));
    const pop = within(screen.getByRole("dialog", { name: "Appearance" }));
    fireEvent.click(pop.getByRole("radio", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    fireEvent.click(pop.getByRole("radio", { name: "Emerald" }));
    expect(document.documentElement.dataset.accent).toBe("emerald");
    expect(localStorage.getItem("glt_accent")).toBe("emerald");
    fireEvent.click(pop.getByRole("radio", { name: "Classic navy" }));
    expect(document.documentElement.dataset.accent).toBeUndefined();
    fireEvent.click(pop.getByRole("radio", { name: "Device" }));
    expect(localStorage.getItem("glt_theme")).toBeNull();           // following the device again
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog", { name: "Appearance" })).toBeNull();
  });

  it("professional sign-in has an account-type dropdown and sends the right role", async () => {
    const go = vi.fn();
    mockApi({ "POST /api/auth/login": () => [403, { detail: "This account is registered as customer — please use the customer sign-in." }] });
    render(<AuthPage kind="court_certified" mode="signin" go={go} onAuth={vi.fn()} />);
    expect(screen.getByText("Court Certified Translator sign in")).toBeTruthy();
    fireEvent.click(screen.getByText("Account type").parentElement!.querySelector("button")!);      // open the dropdown
    expect(within(screen.getByRole("listbox")).getAllByRole("option").length).toBe(3);
    fireEvent.click(within(screen.getByRole("listbox")).getByText("Certified Translator"));
    expect(go).toHaveBeenCalledWith("/signin/certified");
    fireEvent.click(screen.getByText("Sign in as a customer"));
    expect(go).toHaveBeenCalledWith("/signin/customer");
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), { target: { value: " a@b.com " } });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), { target: { value: "password1" } });
    fireEvent.click(screen.getByText("Sign in as Court Certified Translator"));
    await waitFor(() => expect(screen.getByText(/please use the customer sign-in/)).toBeTruthy());
    const calls = (fetch as ReturnType<typeof vi.fn>).mock.calls;
    expect(JSON.parse(String(calls[calls.length - 1][1].body))).toEqual({ email: "a@b.com", password: "password1", role: "advocate", provider_type: "court_certified" });
  });

  it("customer sign-up has no account-type dropdown and shows the friendly message for an invalid email", async () => {
    mockApi({ "POST /api/auth/register": () => [422, { detail: "Please enter a valid email address (for example name@example.com)." }] });
    render(<AuthPage kind="customer" mode="signup" go={vi.fn()} onAuth={vi.fn()} />);
    expect(screen.queryByText("Account type")).toBeNull();
    expect(screen.getByText(/email you a code to confirm it/)).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText("Jane Doe"), { target: { value: "Jane" } });
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), { target: { value: "not-an-email" } });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), { target: { value: "password1" } });
    fireEvent.submit(screen.getByText("Send verification code").closest("form")!);
    await waitFor(() => expect(screen.getByText(/valid email address/)).toBeTruthy());
  });

  it("sign-up only creates the account after the emailed code is entered", async () => {
    const onAuth = vi.fn();
    let tries = 0;
    const user = { id: "u1", name: "Jane", email: "jane@example.com", role: "customer", created_at: "2026-10-01T10:00:00Z" };
    mockApi({
      "POST /api/auth/register": () => [202, { verification_required: true, email: "jane@example.com", delivery: "console", expires_in: 600, resend_after: 45 }],
      "POST /api/auth/register/verify": () => (++tries === 1 ? [400, { detail: "That code isn't right. 4 attempts left." }] : [201, { token: "t", user }]),
      "POST /api/auth/register/resend": () => [202, { verification_required: true, email: "jane@example.com", delivery: "email", expires_in: 600, resend_after: 45 }],
    });
    render(<ToastProvider><AuthPage kind="customer" mode="signup" go={vi.fn()} onAuth={onAuth} /></ToastProvider>);
    fireEvent.change(screen.getByPlaceholderText("Jane Doe"), { target: { value: "Jane" } });
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), { target: { value: "jane@example.com" } });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), { target: { value: "password1" } });
    fireEvent.submit(screen.getByText("Send verification code").closest("form")!);
    await waitFor(() => expect(screen.getByText("Check your email")).toBeTruthy());
    expect(onAuth).not.toHaveBeenCalled();                                                  // not signed in yet
    expect(screen.getByText(/printed in the/)).toBeTruthy();                                // dev-mode notice when SMTP isn't set up
    expect(screen.getByText("Resend code in 45s").hasAttribute("disabled")).toBe(true);      // cooldown
    const verifyBtn = screen.getByText("Verify & create account");
    expect(verifyBtn.hasAttribute("disabled")).toBe(true);                                  // needs all 6 digits
    const input = screen.getByLabelText("6-digit verification code");
    fireEvent.change(input, { target: { value: "12ab3456789" } });
    expect((input as HTMLInputElement).value).toBe("123456");                               // digits only, max 6
    fireEvent.click(verifyBtn);
    await waitFor(() => expect(screen.getByText(/4 attempts left/)).toBeTruthy());
    expect(onAuth).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Verify & create account"));
    await waitFor(() => expect(onAuth).toHaveBeenCalledWith(user));
    const bodies = (fetch as ReturnType<typeof vi.fn>).mock.calls.filter((c) => String(c[0]).endsWith("/verify")).map((c) => JSON.parse(String(c[1].body)));
    expect(bodies[0]).toEqual({ email: "jane@example.com", code: "123456" });
  });
});

describe("payment, accuracy and certification pop-ups", () => {
  it("checkout shows a decline, then a receipt on success", async () => {
    let attempt = 0;
    mockApi({ "POST /api/customer/payments/checkout": () => (++attempt === 1 ? [402, { detail: "Your card was declined." }] : [200, { message: "ok", certification_id: null,
      payment: { id: "p", kind: "translation", label: "AI Translation", document: "lease.pdf", pages: 3, amount: 147, method: "Visa •••• 4242", txn_id: "DUMMY-1", invoice_no: "GLT-1", status: "succeeded", failure_reason: null, created_at: "2026-10-01T10:00:00Z" } }]) });
    const paid = vi.fn();
    render(<ToastProvider><Checkout title="Pay to download" kind="translation" requestId="r1" lines={[{ label: "AI translation", amount: 147 }]} onClose={vi.fn()} onPaid={paid} /></ToastProvider>);
    expect(screen.getByText(/Demo mode/)).toBeTruthy();
    fireEvent.click(screen.getByText("✗ Declined"));
    fireEvent.click(screen.getByText("Pay ₹147"));
    await waitFor(() => expect(screen.getByText("Your card was declined.")).toBeTruthy());
    fireEvent.click(screen.getByText("✓ Success"));
    fireEvent.click(screen.getByText("Pay ₹147"));
    await waitFor(() => expect(screen.getByText("Payment receipt")).toBeTruthy());
    fireEvent.click(screen.getByText("Continue"));
    expect(paid).toHaveBeenCalled();
    const calls = (fetch as ReturnType<typeof vi.fn>).mock.calls;
    const sent = JSON.parse(String(calls[calls.length - 1][1].body));
    expect(sent.card_number).toBe("4242 4242 4242 4242");
  });

  it("accuracy badge opens the evidence, never just a bare number", () => {
    render(<AccuracyBadge quality={QUALITY} />);
    fireEvent.click(screen.getByText("Good quality (est.)"));
    expect(screen.getByText("Estimated translation quality")).toBeTruthy();
    expect(screen.getByText("Completeness")).toBeTruthy();
    expect(screen.getByText("Segment 3 was illegible")).toBeTruthy();
    expect(screen.getByText("Automated estimate, not a guarantee.")).toBeTruthy();
  });

  it("the download panel has the file, the text and all three certification types with page-based prices", () => {
    const onChoose = vi.fn(); const onDownload = vi.fn(); const onViewText = vi.fn();
    render(<DownloadPanel request={REQUEST} pricing={PRICING} ordered={new Set(["certified"])} mustPay={false} busy={false} downloaded={false} onDownload={onDownload} onViewText={onViewText} onChoose={onChoose} onClose={vi.fn()} />);
    expect(screen.getByText("Your translation is ready")).toBeTruthy();
    fireEvent.click(screen.getByText(/Download \.pdf/)); expect(onDownload).toHaveBeenCalled();
    fireEvent.click(screen.getByText("View text")); expect(onViewText).toHaveBeenCalled();
    expect(screen.getByText("Need it certified?")).toBeTruthy();
    expect(screen.getByText("₹2,397")).toBeTruthy(); // 799 x 3 pages
    expect(screen.getByText("Requested").hasAttribute("disabled")).toBe(true);
    fireEvent.click(screen.getAllByText("Choose")[0]);
    expect(onChoose).toHaveBeenCalledWith("court_certified", "normal");
  });

  it("an unpaid translation asks for payment on the same button, and certification stays available", () => {
    render(<DownloadPanel request={{ ...REQUEST, price: 147 }} pricing={PRICING} ordered={new Set()} mustPay busy={false} downloaded={false} onDownload={vi.fn()} onViewText={vi.fn()} onChoose={vi.fn()} onClose={vi.fn()} />);
    expect(screen.getByText(/Pay ₹147 & download/)).toBeTruthy();
    expect(screen.getAllByText("Choose").length).toBe(3);
  });
});

describe("whole app", () => {
  it("customer signs in, lands in their own portal, and sees pay-to-download with an accuracy score", async () => {
    window.history.replaceState(null, "", "/signin/customer");
    const user = { id: "u1", name: "Priya Shah", email: "priya@x.com", role: "customer", created_at: "2026-10-01T10:00:00Z" };
    mockApi({
      "POST /api/auth/login": () => [200, { token: "t", user }],
      "GET /api/customer/summary": () => [200, { documents: 1, completed: 1, avg_accuracy: 88, total_spent: 0, spent_this_month: 0, certifications_active: 0, certifications_done: 0, symbol: "₹" }],
      "GET /api/customer/requests": () => [200, { requests: [REQUEST] }],
      "GET /api/customer/certifications": () => [200, { certifications: [] }],
    });
    render(<App />);
    fireEvent.change(screen.getByPlaceholderText("you@example.com"), { target: { value: "priya@x.com" } });
    fireEvent.change(screen.getByPlaceholderText("••••••••"), { target: { value: "password1" } });
    fireEvent.click(screen.getByText("Sign in as Customer"));
    await waitFor(() => expect(screen.getByText("Recent translations")).toBeTruthy());
    expect(window.location.pathname).toBe("/customer");
    expect(screen.getByText("Customer portal")).toBeTruthy();
    expect(screen.queryByText("Lead network")).toBeNull(); // advocate features never appear in the customer portal
    expect(screen.getByText("Good quality (est.)")).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /Download/ }));          // one Download button opens everything
    expect(await screen.findByText("Your translation is ready")).toBeTruthy();
    expect(screen.getByText(/Pay ₹147 & download/)).toBeTruthy();
    expect(screen.getByText("Need it certified?")).toBeTruthy();
  });

  const EARNINGS = { total: 0, this_month: 0, jobs_completed: 0, in_progress_jobs: 0, in_progress_value: 0, series: [{ month: "2026-10", label: "Oct", amount: 0 }], ledger: [], symbol: "₹", share: 0.7 };
  const KYC_OPTS = (kind: string) => ({ provider_type: kind, provider_label: kind === "certified" ? "Certified Translator" : "Advocate Translator", id_types: ["pan", "aadhaar"],
    body_label: kind === "certified" ? "Certifying body" : "State Bar Council", body_options: ["Option A"], number_label: kind === "certified" ? "Certificate / membership number" : "Enrolment / registration number",
    number_placeholder: "x", number_hint: "hint", doc_label: kind === "certified" ? "Translator certification certificate" : "Bar Council enrolment certificate" });
  const proUser = (kind: string, kyc: string) => ({ id: "a1", name: "Rahul Sharma", email: "r@x.com", role: "advocate", provider_type: kind, kyc_status: kyc, tokens: 5, created_at: "2026-10-01T10:00:00Z" });

  it("verification asks for the ID documents of the chosen country", async () => {
    window.history.replaceState(null, "", "/signin/certified");
    setToken("t");
    const countries = [{ code: "IN", name: "India", dial: "91", phone_example: "9876543210" }, { code: "GB", name: "United Kingdom", dial: "44", phone_example: "+44 7700 900123" }];
    const info = { IN: [{ id: "pan", label: "PAN card", placeholder: "ABCPD1234E", hint: "" }, { id: "aadhaar", label: "Aadhaar", placeholder: "12-digit number", hint: "" }],
      GB: [{ id: "passport", label: "Passport", placeholder: "123456789", hint: "" }, { id: "driving_licence", label: "Driving licence", placeholder: "MORGA657054SM9IJ", hint: "" }] };
    let asked = "";
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser("certified", "not_submitted") }],
      "GET /api/advocate/kyc": () => [200, { status: "not_submitted", kyc: null }],
      "GET /api/advocate/kyc/options": () => { const c = (asked || "IN") as "IN" | "GB"; return [200, { ...KYC_OPTS("certified"), country: c, countries, phone_example: countries.find((x) => x.code === c)!.phone_example, id_type_info: info[c], id_types: info[c].map((i) => i.id) }]; },
    });
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => { asked = /country=(\w+)/.exec(url)?.[1] ?? asked; return real(url, init); }));
    render(<App />);
    await waitFor(() => expect(screen.getByText("PAN card")).toBeTruthy());
    fireEvent.change(screen.getByLabelText("Country of residence / ID issue"), { target: { value: "GB" } });
    await waitFor(() => expect(screen.getByText("Driving licence")).toBeTruthy());
    expect(screen.queryByText("PAN card")).toBeNull();
    expect(screen.getByPlaceholderText("+44 7700 900123")).toBeTruthy();
  });

  it("an unverified certified translator sees a locked, type-specific portal and is pointed to verification", async () => {
    window.history.replaceState(null, "", "/signin/certified");
    setToken("t");
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser("certified", "not_submitted") }],
      "GET /api/advocate/kyc": () => [200, { status: "not_submitted", kyc: null }],
      "GET /api/advocate/kyc/options": () => [200, KYC_OPTS("certified")],
    });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Certified Translator verification (KYC)")).toBeTruthy());
    expect(window.location.pathname).toBe("/translator");
    expect(screen.getByText("Certified Translator portal")).toBeTruthy();
    await waitFor(() => expect(screen.getByText("Certifying body")).toBeTruthy());          // credentials asked for this type
    expect(screen.getByText("Translator certification certificate")).toBeTruthy();
    expect(screen.queryByText("Cases")).toBeNull(); expect(screen.queryByText("Lead network")).toBeNull(); // legal tools are for Advocate Translators
    expect(screen.queryByText("New translation")).toBeNull();                                // customer features never appear here
    fireEvent.click(within(screen.getByRole("navigation", { name: "Portal" })).getByText("Certified jobs"));
    await waitFor(() => expect(screen.getByText(/Complete your KYC verification/)).toBeTruthy());
  });

  it("only a verified Advocate Translator gets Cases, Lead network and Drafting, and sees every job type", async () => {
    window.history.replaceState(null, "", "/translator");
    setToken("t");
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser("advocate_translator", "verified") }],
      "GET /api/advocate/earnings": () => [200, EARNINGS],
      "GET /api/advocate/jobs": () => [200, { jobs: [], eligible: ["certified", "court_certified", "advocate_translator"] }],
    });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Advocate Translator portal")).toBeTruthy());
    const menu = within(screen.getByRole("navigation", { name: "Portal" }));
    for (const item of ["Cases", "Lead network", "Drafting"]) expect(menu.getByText(item)).toBeTruthy();
    fireEvent.click(menu.getByText("Certification jobs"));
    const select = await screen.findByLabelText("Filter by certification type");
    expect(select.querySelectorAll("option").length).toBe(4);   // "All my job types" + the three kinds
  });

  it("a verified Certified Translator only sees certified jobs (no filter needed)", async () => {
    window.history.replaceState(null, "", "/translator");
    setToken("t");
    mockApi({
      "GET /api/auth/me": () => [200, { user: proUser("certified", "verified") }],
      "GET /api/advocate/earnings": () => [200, EARNINGS],
      "GET /api/advocate/jobs": () => [200, { jobs: [], eligible: ["certified"] }],
    });
    render(<App />);
    await waitFor(() => expect(screen.getByText("Certified Translator portal")).toBeTruthy());
    const menu = within(screen.getByRole("navigation", { name: "Portal" }));
    expect(menu.queryByText("Cases")).toBeNull();
    fireEvent.click(menu.getByText("Certified jobs"));
    await waitFor(() => expect(screen.getByText("Showing Certified jobs")).toBeTruthy());
    expect(screen.queryByLabelText("Filter by certification type")).toBeNull();
  });

  const OPEN_JOBS = { jobs: [], eligible: ["certified", "court_certified", "advocate_translator"] };
  const mineJob = (type: string, label: string) => ({ id: "j1", type, label, pages: 2, source_language: "French", target_language: "English", accuracy: 88, payout: 559,
    status: "in_progress", created_at: "2026-10-01T10:00:00Z", original_filename: "lease.pdf", customer_ref: "Customer #AB12", completion: null });

  it("each user type gets its own look and home panel", async () => {
    const expectations: [string, string, string][] = [
      ["certified", "theme-certified", "How a Certified job works"],
      ["court_certified", "theme-court_certified", "Court submission checklist"],
      ["advocate_translator", "theme-advocate_translator", "Your practice"],
    ];
    for (const [kind, themeClass, heading] of expectations) {
      cleanup(); window.history.replaceState(null, "", "/translator"); setToken("t");
      mockApi({ "GET /api/auth/me": () => [200, { user: proUser(kind, "verified") }], "GET /api/advocate/earnings": () => [200, EARNINGS], "GET /api/advocate/jobs": () => [200, OPEN_JOBS] });
      render(<App />);
      await waitFor(() => expect(screen.getByText(heading)).toBeTruthy());
      expect(document.querySelector(`.shell.${themeClass}`)).not.toBeNull();
    }
    expect(screen.getByText("Case records")).toBeTruthy();         // only the Advocate Translator home has the legal-practice tiles
  });

  it("the certification form asks each kind of job for what it needs", async () => {
    const cases: [string, string, boolean][] = [["certified", "Certified", false], ["court_certified", "Court Certified", true], ["advocate_translator", "Advocate Translator", false]];
    const declarations: Record<string, RegExp> = { certified: /true and accurate rendering/, court_certified: /court's language and format requirements/, advocate_translator: /enrolled advocate I attest/ };
    for (const [type, label, needsCourt] of cases) {
      cleanup(); window.history.replaceState(null, "", "/translator"); setToken("t");
      mockApi({ "GET /api/auth/me": () => [200, { user: proUser("advocate_translator", "verified") }], "GET /api/advocate/earnings": () => [200, EARNINGS],
        "GET /api/advocate/jobs": () => [200, { jobs: [mineJob(type, label)], eligible: ["certified", "court_certified", "advocate_translator"] }] });
      render(<App />);
      await waitFor(() => expect(screen.getByText("Certification jobs")).toBeTruthy());
      fireEvent.click(screen.getByText("Certification jobs"));
      fireEvent.click(await screen.findByText("My jobs"));
      await waitFor(() => expect(screen.getByText(declarations[type])).toBeTruthy());
      expect(!!screen.queryByText("Court / authority")).toBe(needsCourt);
    }
  });
});
