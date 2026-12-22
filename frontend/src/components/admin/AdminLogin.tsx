import { FormEvent, useEffect, useState } from "react";
import { adminAccountLogin, adminForgot, adminLogin, adminPublicStatus, adminReset, adminResetCheck, adminSetup } from "../../api";
import { Icon } from "../../icons";
import type { AdminPublicStatus, AdminSession } from "../../types";
import { Spinner } from "../../ui";
import { Logo } from "../Logo";
import { PasswordInput } from "../PasswordInput";
import { ThemeToggle } from "../ThemeToggle";

type Mode = "account" | "setup" | "key" | "forgot" | "reset";
const resetToken = () => new URLSearchParams(window.location.search).get("reset") ?? "";

export default function AdminLogin({ notice, onSignedIn, onHome }: { notice?: string; onSignedIn: (session?: AdminSession) => void; onHome: () => void }) {
  const [status, setStatus] = useState<AdminPublicStatus | null | "failed">(null);
  const [mode, setMode] = useState<Mode>("key");
  const [key, setKey] = useState(""); const [name, setName] = useState(""); const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState(""); const [info, setInfo] = useState(""); const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false); const [confirm, setConfirm] = useState("");
  const [link, setLink] = useState<{ status: string; message: string; minutes?: number } | null>(null);

  useEffect(() => {   // what to offer: first-time setup, account sign-in, and/or the key. If the server can't say, fall back to the key form.
    let live = true;
    adminPublicStatus().then((s) => { if (!live) return; setStatus(s); if (resetToken()) { setMode("reset"); return; } setMode(s.setup_required ? "setup" : s.key_login && !s.enabled ? "key" : "account"); }).catch(() => { if (live) setStatus("failed"); });
    return () => { live = false; };
  }, []);
  useEffect(() => {   // the e-mailed link opens /admin?reset=…: say at once whether it still works
    const t = resetToken(); if (mode !== "reset" || !t) return;
    let live = true;
    adminResetCheck(t).then((d) => live && setLink({ status: d.status, message: d.message, minutes: d.minutes_left })).catch((e) => live && setLink({ status: "invalid", message: (e as Error).message }));
    return () => { live = false; };
  }, [mode]);
  const st = status && status !== "failed" ? status : null;
  const to = (m: Mode) => { setMode(m); setError(""); setInfo(""); setNeedsCode(false); setCode(""); setSent(false); };
  const mismatch = confirm.length > 0 && confirm !== password;

  async function run(fn: () => Promise<void>) { setError(""); setBusy(true); try { await fn(); } catch (err) { setError((err as Error).message); } finally { setBusy(false); } }
  const signInKey = (e: FormEvent) => { e.preventDefault(); void run(async () => { await adminLogin(key); setKey(""); onSignedIn(); }); };   // the key is never kept: only the short-lived session token is
  const signInAccount = (e: FormEvent) => { e.preventDefault(); void run(async () => {
    const out = await adminAccountLogin(email.trim(), password, needsCode ? code : undefined);
    if ("needs_code" in out) { setNeedsCode(true); return; }
    setPassword(""); setCode(""); onSignedIn(out);
  }); };
  const sendLink = (e: FormEvent) => { e.preventDefault(); void run(async () => { await adminForgot(email.trim()); setSent(true); }); };
  const saveNew = (e: FormEvent) => { e.preventDefault(); if (mismatch || password !== confirm) { setError("The two passwords don't match."); return; } void run(async () => {
    await adminReset(resetToken(), password); setPassword(""); setConfirm("");
    window.history.replaceState(null, "", "/admin");   // drop the used token from the address bar
    setMode("account"); setInfo("Password changed. Sign in with your new password and your authenticator code.");
  }); };
  const createSuper = (e: FormEvent) => { e.preventDefault(); void run(async () => {
    await adminSetup({ key, name: name.trim(), email: email.trim(), password });
    setKey(""); setPassword(""); setStatus(st ? { ...st, setup_required: false, key_login: false } : null); setMode("account"); setInfo("Super admin created. Sign in below — you'll be asked to add an authenticator app.");
  }); };

  return (
    <div className="admin-login">
      <ThemeToggle className="floating" />
      <div className="card card-pad">
        <div style={{ marginBottom: "1.4rem" }}><Logo onClick={onHome} /></div>
        <div className="row" style={{ gap: ".6rem", marginBottom: ".4rem" }}><span className="dd-icon"><Icon name="lock" /></span><h1 style={{ fontSize: "1.6rem", margin: 0 }}>Administrator sign in</h1></div>
        {notice && <div className="alert alert-warn" style={{ margin: ".8rem 0" }}>{notice}</div>}
        {info && <div className="alert alert-info" style={{ margin: ".8rem 0" }}>{info}</div>}
        {error && <div className="alert alert-error" role="alert" style={{ margin: ".8rem 0" }}>{error}</div>}
        {status === null ? <div className="center muted" style={{ padding: "2rem" }}><Spinner /></div>

        : mode === "key" ? (
          <>
            <p className="muted small">Restricted area. Sign in with the administrator key configured on the server (<code>ADMIN_KEY</code>) to review advocate and translator applications.</p>
            <form onSubmit={signInKey}>
              <div className="field"><label htmlFor="admin-key">Admin key</label>
                <input id="admin-key" type="password" autoComplete="off" required autoFocus value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste the admin key" aria-label="Admin key" /></div>
              <button className="btn btn-primary btn-block btn-lg" disabled={busy || !key}>{busy ? <><Spinner /> Signing in…</> : "Sign in"}</button>
            </form>
            {st && st.enabled && <p className="center small" style={{ marginTop: "1rem" }}><button type="button" className="link-btn" onClick={() => to(st.setup_required ? "setup" : "account")}>{st.setup_required ? "Create the super admin account instead" : "Use an admin account instead"}</button></p>}
          </>

        ) : mode === "setup" ? (
          <>
            <p className="muted small">First-time setup. Create <strong>the</strong> super admin account — the one person who sees everything every admin does. The server's <code>ADMIN_KEY</code> is needed once to prove you own this installation.</p>
            <form onSubmit={createSuper}>
              <div className="field"><label htmlFor="su-key">Admin key (from the server's .env)</label><input id="su-key" type="password" autoComplete="off" required value={key} onChange={(e) => setKey(e.target.value)} /></div>
              <div className="field"><label htmlFor="su-name">Your full name</label><input id="su-name" required value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></div>
              <div className="field"><label htmlFor="su-email">Your email</label><input id="su-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></div>
              <div className="field"><label htmlFor="su-pw">Choose a password (min 8 characters)</label><PasswordInput id="su-pw" value={password} onChange={setPassword} minLength={8} autoComplete="new-password" meter /></div>
              <button className="btn btn-primary btn-block btn-lg" disabled={busy || !key || !name.trim() || !email.trim() || !password}>{busy ? <><Spinner /> Creating…</> : "Create super admin"}</button>
            </form>
            <p className="center small" style={{ marginTop: "1rem" }}><button type="button" className="link-btn" onClick={() => to("key")}>Just use the admin key for now</button></p>
          </>

        ) : mode === "forgot" ? (
          sent ? (
            <div role="status">
              <p className="muted small">If an administrator account exists for <strong>{email.trim()}</strong>, we've sent a link to reset the password. It works once and expires in a few minutes. You'll still need your authenticator code to sign in.</p>
              <button type="button" className="btn btn-primary btn-block" onClick={() => to("account")}>Back to sign in</button>
            </div>
          ) : (
            <>
              <p className="muted small">Enter the email of your administrator account and we'll send you a link to choose a new password.</p>
              <form onSubmit={sendLink}>
                <div className="field"><label htmlFor="adm-forgot-email">Email</label><input id="adm-forgot-email" type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" /></div>
                <button className="btn btn-primary btn-block btn-lg" disabled={busy || !email.trim()}>{busy ? <><Spinner /> Sending…</> : "Send reset link"}</button>
              </form>
              <p className="center small" style={{ marginTop: "1rem" }}><button type="button" className="link-btn" onClick={() => to("account")}>← Back to sign in</button></p>
            </>)

        ) : mode === "reset" ? (
          !link ? <div className="center muted" style={{ padding: "2rem" }}><Spinner /></div>
          : link.status !== "valid" ? (
            <div role="alert"><p className="muted small">{link.message}</p>
              <button type="button" className="btn btn-primary btn-block" onClick={() => { window.history.replaceState(null, "", "/admin"); to("forgot"); }}>Request a new link</button></div>
          ) : (
            <>
              <p className="muted small">Choose a new password.{link.minutes ? ` This link works for about ${link.minutes} more minute${link.minutes === 1 ? "" : "s"}.` : ""}</p>
              <form onSubmit={saveNew}>
                <div className="field"><label htmlFor="adm-new-pw">New password (min 8 characters)</label><PasswordInput id="adm-new-pw" value={password} onChange={setPassword} minLength={8} autoComplete="new-password" meter autoFocus /></div>
                <div className="field"><label htmlFor="adm-new-pw2">Confirm new password</label><PasswordInput id="adm-new-pw2" value={confirm} onChange={setConfirm} minLength={8} autoComplete="new-password" invalid={mismatch} />
                  {mismatch && <span className="error-text" role="alert">The two passwords don't match.</span>}</div>
                <button className="btn btn-primary btn-block btn-lg" disabled={busy || password.length < 8 || mismatch || !confirm}>{busy ? <><Spinner /> Saving…</> : "Reset password"}</button>
              </form>
            </>)

        ) : (
          <>
            <p className="muted small">Sign in with your administrator account.</p>
            <form onSubmit={signInAccount}>
              <div className="field"><label htmlFor="adm-email">Email</label><input id="adm-email" type="email" required autoFocus={!needsCode} value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" disabled={needsCode} /></div>
              <div className="field"><label htmlFor="adm-pw">Password</label><PasswordInput id="adm-pw" value={password} onChange={setPassword} autoComplete="current-password" /></div>
              {needsCode && <div className="field"><label htmlFor="adm-code">Authenticator code</label>
                <input id="adm-code" className="code-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="••••••" />
                <span className="hint">Open your authenticator app and enter the 6-digit code for this account.</span></div>}
              <button className="btn btn-primary btn-block btn-lg" disabled={busy || !email || !password || (needsCode && code.length !== 6)}>{busy ? <><Spinner /> Signing in…</> : needsCode ? "Verify and sign in" : "Continue"}</button>
            </form>
            <p className="center small" style={{ marginTop: "1rem" }}><button type="button" className="link-btn" onClick={() => to("forgot")}>Forgot your password?</button></p>
            {st?.key_login && <p className="center small" style={{ marginTop: ".4rem" }}><button type="button" className="link-btn" onClick={() => to("key")}>Sign in with the admin key instead</button></p>}
          </>
        )}
        <p className="tiny muted center" style={{ marginTop: "1.2rem" }}>Sessions last 2 hours and end when you close this tab.</p>
        <p className="center" style={{ marginTop: ".4rem" }}><button type="button" className="link-btn" onClick={onHome}>← Back to home</button></p>
      </div>
    </div>
  );
}
