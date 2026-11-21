import { FormEvent, useState } from "react";
import { adminLogin } from "../../api";
import { Icon } from "../../icons";
import { Spinner } from "../../ui";
import { Logo } from "../Logo";
import { ThemeToggle } from "../ThemeToggle";

export default function AdminLogin({ notice, onSignedIn, onHome }: { notice?: string; onSignedIn: () => void; onHome: () => void }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(""); setBusy(true);
    try { await adminLogin(key); setKey(""); onSignedIn(); }   // the key is never kept: only the short-lived session token is
    catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }

  return (
    <div className="admin-login">
      <ThemeToggle className="floating" />
      <div className="card card-pad">
        <div style={{ marginBottom: "1.4rem" }}><Logo onClick={onHome} /></div>
        <div className="row" style={{ gap: ".6rem", marginBottom: ".4rem" }}><span className="dd-icon"><Icon name="lock" /></span><h1 style={{ fontSize: "1.6rem", margin: 0 }}>Administrator sign in</h1></div>
        <p className="muted small">Restricted area. Sign in with the administrator key configured on the server (<code>ADMIN_KEY</code>) to review advocate and translator applications.</p>
        {notice && <div className="alert alert-warn" style={{ marginBottom: "1rem" }}>{notice}</div>}
        {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div>}
        <form onSubmit={submit}>
          <div className="field"><label htmlFor="admin-key">Admin key</label>
            <input id="admin-key" type="password" autoComplete="off" required autoFocus value={key} onChange={(e) => setKey(e.target.value)} placeholder="Paste the admin key" aria-label="Admin key" /></div>
          <button className="btn btn-primary btn-block btn-lg" disabled={busy || !key}>{busy ? <><Spinner /> Signing in…</> : "Sign in"}</button>
        </form>
        <p className="tiny muted center" style={{ marginTop: "1.2rem" }}>Sessions last 2 hours and end when you close this tab.</p>
        <p className="center" style={{ marginTop: ".4rem" }}><button type="button" className="link-btn" onClick={onHome}>← Back to home</button></p>
      </div>
    </div>
  );
}
