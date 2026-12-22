import { FormEvent, useEffect, useState } from "react";
import { AdminAuthError, adminApi, adminSessionApi } from "../../api";
import { Icon } from "../../icons";
import type { AdminMe, AdminSession, AuditRow } from "../../types";
import { Modal, Spinner, fmtDateTime, useToast } from "../../ui";
import { PasswordInput } from "../PasswordInput";
import { ListCard, SearchBox, pretty, usePaged } from "./adminKit";

type Expired = { onExpired: (message: string) => void };
const errText = (e: unknown, onExpired: (m: string) => void) => { if (e instanceof AdminAuthError) { onExpired(e.message); return ""; } return (e as Error).message; };

// ---------- shared forms (used by the forced first-sign-in screen and by "My account") ----------
export function ChangePasswordForm({ onDone, onExpired, askCurrent = "Current password" }: { onDone: (s: AdminSession) => void; askCurrent?: string } & Expired) {
  const [current, setCurrent] = useState(""); const [next, setNext] = useState(""); const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setError("");
    if (next !== again) return setError("The two new passwords don't match.");
    setBusy(true);
    try { onDone(await adminSessionApi("/admin/me/password", { current_password: current, new_password: next })); }
    catch (err) { setError(errText(err, onExpired)); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit}>
      {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}
      <div className="field"><label htmlFor="adm-cur">{askCurrent}</label><PasswordInput id="adm-cur" value={current} onChange={setCurrent} autoComplete="current-password" /></div>
      <div className="field"><label htmlFor="adm-new">New password (min 8 characters)</label><PasswordInput id="adm-new" value={next} onChange={setNext} minLength={8} autoComplete="new-password" meter /></div>
      <div className="field"><label htmlFor="adm-new2">Repeat new password</label><PasswordInput id="adm-new2" value={again} onChange={setAgain} autoComplete="new-password" /></div>
      <button className="btn btn-primary" disabled={busy || !current || !next}>{busy ? <><Spinner /> Saving…</> : "Change password"}</button>
    </form>
  );
}

export function TwoFactorSetup({ onDone, onExpired }: { onDone: (s: AdminSession) => void } & Expired) {
  const [info, setInfo] = useState<{ secret: string; qr_svg: string } | null>(null);
  const [code, setCode] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  useEffect(() => { adminApi<{ secret: string; qr_svg: string }>("/admin/me/2fa/begin", { method: "POST" }).then(setInfo).catch((e) => setError(errText(e, onExpired))); }, [onExpired]);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { onDone(await adminSessionApi("/admin/me/2fa/confirm", { code })); } catch (err) { setError(errText(err, onExpired)); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit}>
      <ol className="small" style={{ paddingLeft: "1.2rem", marginTop: 0 }}>
        <li>Install an authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 1Password…).</li>
        <li>Scan this code, or type the key by hand.</li><li>Enter the 6-digit code the app shows.</li>
      </ol>
      {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}
      {!info ? (!error && <div className="center muted" style={{ padding: "1.5rem" }}><Spinner /></div>) : (
        <div className="twofa-box">
          <img className="twofa-qr" alt="QR code for your authenticator app" src={`data:image/svg+xml;utf8,${encodeURIComponent(info.qr_svg)}`} />
          <div><div className="tiny muted">Can't scan? Enter this key:</div><code className="twofa-key" aria-label="Setup key">{info.secret.replace(/(.{4})/g, "$1 ").trim()}</code></div>
        </div>
      )}
      <div className="field"><label htmlFor="adm-2fa">6-digit code</label>
        <input id="adm-2fa" className="code-input" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="••••••" /></div>
      <button className="btn btn-primary" disabled={busy || code.length !== 6 || !info}>{busy ? <><Spinner /> Checking…</> : "Turn on authenticator"}</button>
    </form>
  );
}

// ---------- first sign-in: the admin must finish setup before anything else ----------
export function SetupScreen({ me, onSession, onSignOut, onExpired }: { me: AdminMe; onSession: (s: AdminSession) => void; onSignOut: () => void } & Expired) {
  const step = me.setup_required;
  return (
    <div className="admin-login">
      <div className="card card-pad" style={{ width: "min(520px,100%)" }}>
        <div className="row" style={{ gap: ".6rem", marginBottom: ".4rem" }}><span className="dd-icon"><Icon name="shield" /></span><h1 style={{ fontSize: "1.5rem", margin: 0 }}>{step === "password" ? "Choose your own password" : "Secure your account"}</h1></div>
        <p className="muted small">Welcome, {me.name}. {step === "password" ? "You signed in with a temporary password. Pick a new one that only you know." : "Administrators sign in with a password plus a code from an authenticator app. Set it up once now."}</p>
        {step === "password" ? <ChangePasswordForm onDone={onSession} onExpired={onExpired} askCurrent="Temporary password" /> : <TwoFactorSetup onDone={onSession} onExpired={onExpired} />}
        <p className="center" style={{ marginTop: "1rem" }}><button type="button" className="link-btn" onClick={onSignOut}>Sign out</button></p>
      </div>
    </div>
  );
}

// ---------- My account ----------
export function MyAccount({ me, onSession, onExpired }: { me: AdminMe; onSession: (s: AdminSession) => void } & Expired) {
  const toast = useToast();
  if (me.via === "key") return <div className="card card-pad"><h2 className="card-title">Signed in with the admin key</h2><p className="muted">This session has no personal account, password or authenticator. Create the super admin account (or sign in with it) for named, audited access.</p></div>;
  return (
    <div className="grid-2" style={{ alignItems: "start" }}>
      <div className="card card-pad">
        <h2 className="card-title">{me.name}</h2>
        <dl className="admin-detail">
          {([["Email", me.email], ["Role", me.role_label], ["Authenticator app", me.totp_enabled ? "On" : "Off"], ["Last sign-in", me.last_login_at ? fmtDateTime(me.last_login_at) : "—"], ["Created by", me.created_by ?? "—"]] as [string, string | null][]).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}
        </dl>
        {!me.totp_enabled && <><h3 style={{ fontSize: "1rem" }}>Add an authenticator app</h3><TwoFactorSetup onDone={(s) => { onSession(s); toast("Authenticator turned on."); }} onExpired={onExpired} /></>}
      </div>
      <div className="card card-pad">
        <h2 className="card-title">Change password</h2>
        <p className="muted small">Changing it signs you out everywhere else.</p>
        <ChangePasswordForm onDone={(s) => { onSession(s); toast("Password changed."); }} onExpired={onExpired} />
      </div>
    </div>
  );
}

// ---------- Admins (super admin only) ----------
interface AdminRow extends AdminMe { }
export function Admins({ onExpired }: Expired) {
  const toast = useToast();
  const [rows, setRows] = useState<AdminRow[] | null>(null); const [error, setError] = useState(""); const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<{ name: string; temporary_password: string } | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => { adminApi<{ admins: AdminRow[] }>("/admin/admins").then((d) => setRows(d.admins)).catch((e) => setError(errText(e, onExpired))); }, [tick, onExpired]);
  async function act(a: AdminRow, what: "active" | "reset", active?: boolean) {
    try {
      const out = await adminApi<{ temporary_password?: string }>(`/admin/admins/${a.id}/${what}`, { method: "POST", body: what === "active" ? JSON.stringify({ active }) : undefined });
      if (out.temporary_password) setSecret({ name: a.name, temporary_password: out.temporary_password });
      else toast(active ? `${a.name} can sign in again.` : `${a.name} was deactivated and signed out.`);
      setTick((t) => t + 1);
    } catch (e) { const m = errText(e, onExpired); if (m) toast(m, "error"); }
  }
  return (
    <>
      <div className="spread" style={{ marginBottom: "1rem" }}>
        <p className="muted small" style={{ margin: 0, maxWidth: "46rem" }}>There is exactly one super admin (you). Admins can review KYC, manage users, orders, payments and jobs — but can't see this page or the audit trail.</p>
        <button className="btn btn-primary" onClick={() => setAdding(true)}><Icon name="users" size={16} /> Add admin</button>
      </div>
      <div className="card">
        {error ? <div className="card-pad"><div className="alert alert-error" role="alert">{error}</div></div> : !rows ? <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div> : (
          <div className="table-wrap"><table className="table admin-table">
            <thead><tr><th>Person</th><th>Role</th><th>Authenticator</th><th>Last sign-in</th><th>Status</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
            <tbody>{rows.map((a) => (
              <tr key={a.id}><td><strong>{a.name}</strong><div className="tiny muted">{a.email}</div></td><td data-label="Role"><span className={`badge ${a.role === "super_admin" ? "b-info" : "b-muted"}`}>{a.role_label}</span></td>
                <td data-label="Authenticator">{a.totp_enabled ? "On" : a.must_change_password ? "Waiting for first sign-in" : "Not set up"}</td>
                <td data-label="Last sign-in" className="small">{a.last_login_at ? fmtDateTime(a.last_login_at) : "Never"}</td>
                <td data-label="Status"><span className={`badge ${a.active ? "b-success" : "b-danger"}`}>{a.active ? "Active" : "Deactivated"}</span></td>
                <td><div className="admin-actions">{a.role !== "super_admin" && <>
                  <button className="btn btn-outline btn-sm" onClick={() => void act(a, "reset")}>Reset access</button>
                  {a.active ? <button className="btn btn-outline btn-sm danger" onClick={() => void act(a, "active", false)}>Deactivate</button> : <button className="btn btn-primary btn-sm" onClick={() => void act(a, "active", true)}>Reactivate</button>}</>}</div></td></tr>))}</tbody>
          </table></div>)}
      </div>
      {adding && <AddAdmin onClose={() => setAdding(false)} onExpired={onExpired} onCreated={(name, pw) => { setAdding(false); setSecret({ name, temporary_password: pw }); setTick((t) => t + 1); }} />}
      {secret && (
        <Modal title="Temporary password" onClose={() => setSecret(null)}>
          <p style={{ marginTop: 0 }}>Give this to <strong>{secret.name}</strong> privately (in person or a secure message). <strong>It is shown only once.</strong> They must choose their own password and add an authenticator app at first sign-in.</p>
          <code className="temp-pw" data-testid="temp-password">{secret.temporary_password}</code>
          <div className="row" style={{ justifyContent: "flex-end", marginTop: "1rem" }}>
            <button className="btn btn-outline" onClick={() => void navigator.clipboard?.writeText(secret.temporary_password).then(() => toast("Copied."))}>Copy</button>
            <button className="btn btn-primary" onClick={() => setSecret(null)}>Done</button>
          </div>
        </Modal>)}
    </>
  );
}

function AddAdmin({ onClose, onCreated, onExpired }: { onClose: () => void; onCreated: (name: string, pw: string) => void } & Expired) {
  const [name, setName] = useState(""); const [email, setEmail] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try { const r = await adminApi<{ admin: AdminMe; temporary_password: string }>("/admin/admins", { method: "POST", body: JSON.stringify({ name, email }) }); onCreated(r.admin.name, r.temporary_password); }
    catch (err) { setError(errText(err, onExpired)); } finally { setBusy(false); }
  }
  return (
    <Modal title="Add an admin" onClose={onClose}>
      <form onSubmit={submit}>
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}
        <div className="field"><label htmlFor="na-name">Full name</label><input id="na-name" required value={name} onChange={(e) => setName(e.target.value)} autoComplete="off" /></div>
        <div className="field"><label htmlFor="na-email">Work email</label><input id="na-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="off" /></div>
        <div className="row" style={{ justifyContent: "flex-end" }}><button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={busy || !name.trim() || !email.trim()}>{busy ? <Spinner /> : "Create admin"}</button></div>
      </form>
    </Modal>
  );
}

// ---------- Admin activity / audit trail (super admin only) ----------
const LABEL: Record<string, string> = {
  login: "Signed in", kyc_verified: "Approved KYC", kyc_rejected: "Rejected KYC", kyc_document_viewed: "Viewed a KYC document", user_suspended: "Suspended a user", user_unsuspended: "Restored a user",
  job_release: "Put a job back on the board", job_assign: "Assigned a job", admin_created: "Created an admin", admin_deactivated: "Deactivated an admin", admin_activated: "Reactivated an admin", admin_reset: "Reset an admin's access",
  password_changed: "Changed password", password_reset_by_email: "Reset password by e-mail", two_factor_enabled: "Turned on authenticator", super_admin_created: "Super admin created",
};
const detailText = (d: Record<string, unknown>) => Object.entries(d).filter(([, v]) => v != null && v !== "" && typeof v !== "object").map(([k, v]) => `${pretty(k)}: ${String(v)}`).join(" · ");

export function AuditTrail({ onExpired }: Expired) {
  const [actor, setActor] = useState(""); const [action, setAction] = useState(""); const [page, setPage] = useState(1); const [q, setQ] = useState("");
  const state = usePaged<AuditRow>("/admin/audit", { actor, action, page }, onExpired);
  const actors = ((state.data?.actors as string[] | undefined) ?? []);
  const needle = q.trim().toLowerCase();
  return (
    <ListCard state={state} page={page} onPage={setPage} emptyTitle="Nothing recorded" emptyText="Every admin action — who, what, when — is listed here."
      toolbar={<><SearchBox value={q} onChange={setQ} label="Search activity" placeholder="Search this page" />
        <select aria-label="Filter by admin" value={actor} onChange={(e) => { setActor(e.target.value); setPage(1); }}><option value="">Every admin</option>{actors.map((a) => <option key={a} value={a}>{a}</option>)}</select>
        <select aria-label="Filter by action" value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }}><option value="">All actions</option>{Object.entries(LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></>}>
      {(items) => (
        <table className="table admin-table">
          <thead><tr><th>When</th><th>Admin</th><th>Did</th><th>To</th><th>Details</th></tr></thead>
          <tbody>{items.filter((r) => !needle || [r.actor_name, r.action, r.target_label, detailText(r.detail)].join(" ").toLowerCase().includes(needle)).map((r) => (
            <tr key={r.id}><td className="small nowrap">{fmtDateTime(r.at)}</td><td data-label="Admin"><strong>{r.actor_name}</strong>{r.actor_role === "super_admin" && <div className="tiny muted">Super admin</div>}</td>
              <td data-label="Did">{LABEL[r.action] ?? pretty(r.action)}</td><td data-label="To">{r.target_label || "—"}</td><td data-label="Details" className="small muted">{detailText(r.detail) || "—"}</td></tr>))}</tbody>
        </table>)}
    </ListCard>
  );
}
