import { FormEvent, useEffect, useState } from "react";
import { api, post } from "../api";
import { Icon } from "../icons";
import type { Kind } from "../providers";
import type { ResetCheck } from "../types";
import { Spinner } from "../ui";
import { AuthShell } from "./AuthShell";
import { PasswordInput } from "./PasswordInput";

type View = { name: "checking" } | { name: "form"; minutes?: number } | { name: "problem"; status: "expired" | "invalid" | "used"; message: string } | { name: "done"; portal: Kind; message: string };

/** Step 2 of a password reset: the page the e-mailed link opens. Tells the person clearly when a link is expired, already used or not valid. */
export default function ResetPassword({ token, go }: { token: string; go: (to: string) => void }) {
  const [view, setView] = useState<View>({ name: "checking" });
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const mismatch = confirm.length > 0 && confirm !== password;

  useEffect(() => {
    if (!token) { setView({ name: "problem", status: "invalid", message: "This page needs the link from your email. Please open the link again, or request a new one." }); return; }
    let live = true;
    api<ResetCheck>(`/auth/reset-password/check?token=${encodeURIComponent(token)}`)
      .then((d) => live && setView(d.status === "valid" ? { name: "form", minutes: d.minutes_left } : { name: "problem", status: d.status, message: d.message }))
      .catch((e) => live && setView({ name: "problem", status: "invalid", message: (e as Error).message }));
    return () => { live = false; };
  }, [token]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (mismatch || password !== confirm) { setError("The two passwords don't match."); return; }
    setError(""); setBusy(true);
    try {
      const d = await post<{ portal: Kind; message: string }>("/auth/reset-password", { token, password });
      setView({ name: "done", portal: d.portal, message: d.message });
    } catch (err) {
      const msg = (err as Error).message;
      // The link may have just expired or been used in another tab: re-check so the page shows the right explanation.
      try {
        const d = await api<ResetCheck>(`/auth/reset-password/check?token=${encodeURIComponent(token)}`);
        if (d.status !== "valid") { setView({ name: "problem", status: d.status, message: d.message }); return; }
      } catch { /* keep the form and the original message */ }
      setError(msg);
    } finally {
      setBusy(false);
    }
  }

  const kind: Kind = view.name === "done" ? view.portal : "customer";
  return (
    <AuthShell kind={kind} go={go}>
      {view.name === "checking" && <div className="center muted" style={{ padding: "3rem 0" }} role="status"><Spinner /> Checking your link…</div>}

      {view.name === "problem" && (
        <div role="alert">
          <div className="state-icon bad"><Icon name="alert" size={26} /></div>
          <h1>{view.status === "expired" ? "This link has expired" : view.status === "used" ? "This link was already used" : "This link isn't valid"}</h1>
          <p className="muted">{view.message}</p>
          <button className="btn btn-primary btn-block btn-lg" onClick={() => go("/forgot-password")}>Request a new link</button>
          <p className="small muted center" style={{ marginTop: "1.2rem" }}><button className="link-btn" onClick={() => go("/signin/customer")}>← Back to sign in</button><span aria-hidden="true"> · </span><button className="link-btn" onClick={() => go("/")}>Home</button></p>
        </div>
      )}

      {view.name === "form" && (
        <>
          <h1>Choose a new password</h1>
          <p className="muted">Pick a password you don't use anywhere else.{view.minutes ? ` This link works for about ${view.minutes} more minute${view.minutes === 1 ? "" : "s"}.` : ""}</p>
          {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }} role="alert">{error}</div>}
          <form onSubmit={submit}>
            <div className="field"><label htmlFor="reset-new">New password (min 8 characters)</label>
              <PasswordInput id="reset-new" value={password} onChange={setPassword} minLength={8} autoComplete="new-password" meter autoFocus /></div>
            <div className="field"><label htmlFor="reset-confirm">Confirm new password</label>
              <PasswordInput id="reset-confirm" value={confirm} onChange={setConfirm} minLength={8} autoComplete="new-password" invalid={mismatch} describedBy={mismatch ? "reset-mismatch" : undefined} />
              {mismatch && <span id="reset-mismatch" className="error-text" role="alert">The two passwords don't match.</span>}</div>
            <button className="btn btn-primary btn-block btn-lg" disabled={busy || password.length < 8 || mismatch || !confirm}>{busy ? <><Spinner /> Saving…</> : "Reset password"}</button>
          </form>
          <p className="small muted center" style={{ marginTop: "1.4rem" }}><button className="link-btn" onClick={() => go("/")}>← Back to home</button></p>
        </>
      )}

      {view.name === "done" && (
        <div role="status">
          <div className="state-icon ok"><Icon name="check" size={26} /></div>
          <h1>Password changed</h1>
          <p className="muted">{view.message} Any other devices that were signed in have been signed out.</p>
          <button className="btn btn-primary btn-block btn-lg" onClick={() => go(`/signin/${view.portal}`)}>Sign in</button>
          <p className="small muted center" style={{ marginTop: "1.2rem" }}><button className="link-btn" onClick={() => go("/")}>← Back to home</button></p>
        </div>
      )}
    </AuthShell>
  );
}
