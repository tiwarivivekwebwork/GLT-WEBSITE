import { FormEvent, useEffect, useState } from "react";
import { post } from "../api";
import { Icon } from "../icons";
import type { Kind } from "../providers";
import { Spinner } from "../ui";
import { AuthShell } from "./AuthShell";

const RESEND_AFTER = 60;

/** Step 1 of a password reset: ask for the account's e-mail address. The answer is always the same, so nobody can use this page to find out who has an account. */
export default function ForgotPassword({ kind, go }: { kind: Kind; go: (to: string) => void }) {
  const [email, setEmail] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [minutes, setMinutes] = useState(30);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);

  useEffect(() => {
    if (cooldown <= 0) return;
    const t = window.setTimeout(() => setCooldown((c) => c - 1), 1000);
    return () => window.clearTimeout(t);
  }, [cooldown]);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    setError(""); setBusy(true);
    try {
      const d = await post<{ expires_in_minutes: number }>("/auth/forgot-password", { email: email.trim() });
      setSentTo(email.trim()); setMinutes(d.expires_in_minutes); setCooldown(RESEND_AFTER);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell kind={kind} go={go}>
      {sentTo ? (
        <div role="status">
          <div className="state-icon ok"><Icon name="mail" size={26} /></div>
          <h1>Check your email</h1>
          <p className="muted">If an account exists for <strong>{sentTo}</strong>, we've sent a link to reset the password. The link works once and expires in {minutes} minutes.</p>
          <div className="alert alert-info small" style={{ margin: "1rem 0" }}>Nothing arrived? Look in your spam folder, check the address, or request another link.</div>
          <button className="btn btn-outline btn-block" disabled={cooldown > 0 || busy} onClick={() => void send()}>
            {busy ? <><Spinner /> Sending…</> : cooldown > 0 ? `Send again in ${cooldown}s` : "Send the link again"}
          </button>
          {error && <div className="alert alert-error" style={{ marginTop: "1rem" }} role="alert">{error}</div>}
          <button className="btn btn-primary btn-block" style={{ marginTop: ".7rem" }} onClick={() => go(`/signin/${kind}`)}>Back to sign in</button>
          <button type="button" className="link-btn" style={{ marginTop: ".4rem" }} onClick={() => { setSentTo(null); setError(""); }}>Use a different email</button>
        </div>
      ) : (
        <>
          <h1>Forgot your password?</h1>
          <p className="muted">Enter the email you signed up with and we'll send you a link to choose a new password.</p>
          {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }} role="alert">{error}</div>}
          <form onSubmit={send}>
            <div className="field"><label htmlFor="forgot-email">Email</label>
              <input id="forgot-email" type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" /></div>
            <button className="btn btn-primary btn-block btn-lg" disabled={busy || !email.trim()}>{busy ? <><Spinner /> Sending…</> : "Send reset link"}</button>
          </form>
          <p className="small muted center" style={{ marginTop: "1.4rem" }}>
            <button className="link-btn" onClick={() => go(`/signin/${kind}`)}>← Back to sign in</button>
            <span aria-hidden="true"> · </span>
            <button className="link-btn" onClick={() => go("/")}>Home</button>
          </p>
        </>
      )}
    </AuthShell>
  );
}
