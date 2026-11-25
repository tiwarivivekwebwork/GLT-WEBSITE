import { FormEvent, useEffect, useState } from "react";
import { api, post, setToken } from "../api";
import { Icon } from "../icons";
import { Kind, PROVIDERS, providerLabel, roleOf } from "../providers";
import type { AuthResponse, User, VerificationStart } from "../types";
import { Modal, Spinner, useToast } from "../ui";
import { AuthShell } from "./AuthShell";
import { PasswordInput } from "./PasswordInput";
import { TypeDropdown } from "./TypeDropdown";

export default function AuthPage({ kind, mode, go, onAuth }: { kind: Kind; mode: "signin" | "signup"; go: (to: string) => void; onAuth: (u: User) => void }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [country, setCountry] = useState("");                                   // professionals: where they are based
  const [countries, setCountries] = useState<{ code: string; name: string }[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<VerificationStart | null>(null);   // step 2 of sign-up: enter the e-mailed code
  const [code, setCode] = useState("");
  const [codeError, setCodeError] = useState("");   // errors from the pop-up stay inside the pop-up
  const [cooldown, setCooldown] = useState(0);
  const isPro = kind !== "customer";
  const label = kind === "customer" ? "Customer" : providerLabel(kind);
  const current = PROVIDERS.find((p) => p.id === kind);

  useEffect(() => {  // the country list for professional sign-up (if it can't load, the field is simply not shown)
    if (!isPro || mode !== "signup") return;
    api<{ countries: { code: string; name: string }[] }>("/account/countries").then((d) => setCountries(d.countries)).catch(() => undefined);
  }, [isPro, mode]);

  useEffect(() => {  // countdown for "Resend code"
    if (cooldown <= 0) return;
    const t = window.setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => window.clearTimeout(t);
  }, [cooldown]);

  const finish = (data: AuthResponse) => { setToken(data.token); onAuth(data.user); };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const common = { email: email.trim(), password, role: roleOf(kind), provider_type: isPro ? kind : undefined };
      if (mode === "signin") return finish(await post<AuthResponse>("/auth/login", common));
      const data = await post<AuthResponse | VerificationStart>("/auth/register", { ...common, name: name.trim(), country: isPro && country ? country : undefined });
      if ("token" in data) return finish(data);                     // verification switched off on this server
      setPending(data); setCode(""); setCodeError(""); setCooldown(data.resend_after);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function verify(e: FormEvent) {
    e.preventDefault();
    if (!pending) return;
    setCodeError(""); setBusy(true);
    try { const data = await post<AuthResponse>("/auth/register/verify", { email: pending.email, code: code.trim() }); toast("Email verified — welcome!"); finish(data); }
    catch (err) { setCodeError((err as Error).message); }
    finally { setBusy(false); }
  }

  async function resend() {
    if (!pending) return;
    setCodeError("");
    try {
      const data = await post<VerificationStart>("/auth/register/resend", { email: pending.email });
      setPending(data); setCooldown(data.resend_after); toast("A new code is on its way.");
    } catch (err) { setCodeError((err as Error).message); }
  }

  return (
    <AuthShell kind={kind} go={go} after={pending && (
        <Modal title="Check your email" onClose={() => { setPending(null); setCodeError(""); }}>
          <form onSubmit={verify}>
            <p className="muted" style={{ marginTop: 0 }}>We sent a 6-digit code to <strong>{pending.email}</strong>. Enter it to create your account.</p>
            {pending.delivery === "console" && <div className="alert alert-warn small" style={{ marginBottom: "1rem" }}>Email sending isn't set up on this server yet, so the code was printed in the <strong>backend terminal</strong> instead. (Site owner: add the SMTP settings to <code>.env</code>.)</div>}
            {codeError && <div className="alert alert-error" style={{ marginBottom: "1rem" }} role="alert">{codeError}</div>}
            <div className="field"><label htmlFor="verify-code">Verification code</label>
              <input id="verify-code" className="code-input" type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="••••••" aria-label="6-digit verification code" /></div>
            <button className="btn btn-primary btn-block btn-lg" disabled={busy || code.length !== 6}>{busy ? <><Spinner /> Verifying…</> : "Verify & create account"}</button>
            <div className="spread" style={{ marginTop: "1.1rem" }}>
              <button type="button" className="link-btn" disabled={cooldown > 0} onClick={() => void resend()} style={cooldown > 0 ? { opacity: .5, cursor: "default", textDecoration: "none" } : undefined}>{cooldown > 0 ? `Resend code in ${cooldown}s` : "Resend code"}</button>
              <button type="button" className="link-btn" onClick={() => { setPending(null); setCodeError(""); }}>Use a different email</button>
            </div>
          </form>
        </Modal>
      )}>
      <h1>{mode === "signin" ? `${label} sign in` : `Create your ${label.toLowerCase()} account`}</h1>
      <div className="portal-switch">
        {isPro
          ? <><span>Not a translator or advocate?</span><button className="link-btn" onClick={() => go(`/${mode}/customer`)}>{mode === "signin" ? "Sign in" : "Sign up"} as a customer</button></>
          : <><span>Are you a translator or advocate?</span><button className="link-btn" onClick={() => go(`/${mode}/certified`)}>{mode === "signin" ? "Sign in" : "Sign up"} as a professional</button></>}
      </div>

      {isPro && current && (
        <div className="field">
          <label>Account type</label>
          <TypeDropdown variant="field" align="left" title="Choose your account type" options={PROVIDERS} value={kind} onSelect={(id) => go(`/${mode}/${id}`)}
            trigger={<><span className="dd-icon adv"><Icon name={current.icon} size={18} /></span><span><strong>{current.label}</strong><span className="sub">{current.blurb}</span></span></>} />
        </div>
      )}

      <div className="seg" role="tablist">
        <button className={mode === "signin" ? "active" : ""} onClick={() => go(`/signin/${kind}`)}>Sign in</button>
        <button className={mode === "signup" ? "active" : ""} onClick={() => go(`/signup/${kind}`)}>Create account</button>
      </div>
      {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }} role="alert">{error}</div>}
      <form onSubmit={submit}>
        {mode === "signup" && <div className="field"><label htmlFor="auth-name">Full name</label><input id="auth-name" type="text" required value={name} onChange={(e) => setName(e.target.value)} placeholder="Jane Doe" autoComplete="name" /></div>}
        <div className="field"><label htmlFor="auth-email">Email</label><input id="auth-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" />
          {mode === "signup" && <span className="hint">We'll email you a code to confirm it.</span>}</div>
        {mode === "signup" && isPro && countries.length > 0 && (
          <div className="field"><label htmlFor="auth-country">Country</label>
            <select id="auth-country" required value={country} onChange={(e) => setCountry(e.target.value)}>
              <option value="">Select your country…</option>{countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
            </select>
            <span className="hint">Decides which ID documents we ask for at verification. India: Aadhaar or PAN. Elsewhere: passport, national ID or driving licence.</span></div>
        )}
        <div className="field"><label htmlFor="auth-password">{mode === "signup" ? "Password (min 8 characters)" : "Password"}</label>
          <PasswordInput id="auth-password" value={password} onChange={setPassword} minLength={mode === "signup" ? 8 : undefined} autoComplete={mode === "signup" ? "new-password" : "current-password"} meter={mode === "signup"} />
          {mode === "signin" && <button type="button" className="link-btn forgot-link" onClick={() => go(`/forgot-password?kind=${kind}`)}>Forgot password?</button>}</div>
        {mode === "signup" && isPro && <div className="alert alert-info small" style={{ marginBottom: "1rem" }}>After confirming your email you'll complete a short verification (ID and your credential) before you can take jobs.</div>}
        <button className="btn btn-primary btn-block btn-lg" disabled={busy}>{busy ? <><Spinner /> Please wait…</> : mode === "signin" ? `Sign in as ${label}` : "Send verification code"}</button>
      </form>
      <p className="small muted center" style={{ marginTop: "1.4rem" }}><button className="link-btn" onClick={() => go("/")}>← Back to home</button></p>
    </AuthShell>
  );
}
