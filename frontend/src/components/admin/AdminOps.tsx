import { FormEvent, useEffect, useState } from "react";
import { AdminAuthError, adminApi } from "../../api";
import { Icon } from "../../icons";
import type { AdminJobRow, JobDetail, AdminOrderRow, AdminOverview, AdminPaymentRow, AdminUserRow } from "../../types";
import { Modal, Spinner, fmtDateTime, money, useToast } from "../../ui";
import { ListCard, SearchBox, Status, pretty, usePaged } from "./adminKit";

type Expired = { onExpired: (message: string) => void };

// ---------- Overview ----------
export function Overview({ onExpired, go }: Expired & { go: (id: string) => void }) {
  const [d, setD] = useState<AdminOverview | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { adminApi<AdminOverview>("/admin/overview").then(setD).catch((e) => (e instanceof AdminAuthError ? onExpired(e.message) : setError((e as Error).message))); }, [onExpired]);
  if (error) return <div className="alert alert-error" role="alert">{error}</div>;
  if (!d) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  const tile = (label: string, value: string | number, sub: string, to?: string, accent = false) => (
    <button key={label} className={`card stat admin-tile${accent ? " accent" : ""}`} onClick={() => to && go(to)} disabled={!to}><div className="l">{label}</div><div className="v">{value}</div><div className="s">{sub}</div></button>
  );
  return (
    <>
      <div className="grid-4" style={{ marginBottom: "1.2rem" }}>
        {tile("Awaiting KYC review", d.kyc.pending, `${d.kyc.verified} approved · ${d.kyc.rejected} rejected`, "kyc", d.kyc.pending > 0)}
        {tile("Customers", d.users.customers, `${d.users.professionals} ${d.users.professionals === 1 ? "professional" : "professionals"}`, "users")}
        {tile("Translations", d.orders.total, `${d.orders.processing} in progress · ${d.orders.failed} failed`, "orders")}
        {tile("Revenue", money(d.payments.revenue, d.payments.symbol), `${d.payments.succeeded} paid · ${d.payments.failed} declined`, "payments")}
      </div>
      <div className="grid-4">
        {tile("Pending requests", d.stages?.pending ?? d.jobs.open, d.stages ? `${d.stages.assigned} offered · ${d.stages.accepted} accepted` : "waiting for a professional", "allocation")}
        {tile("Jobs in progress", d.stages?.in_progress ?? d.jobs.in_progress, `${d.jobs.completed} completed`, "allocation")}
        {tile("Suspended accounts", d.users.suspended, "can't sign in", "users")}
        {tile("Admins", d.admins.active, `${d.admins.total} ${d.admins.total === 1 ? "account" : "accounts"} in total`)}
      </div>
      <p className="tiny muted" style={{ marginTop: "1rem" }}>Counts and metadata only — administrators never see translated text. Open <strong>Logs</strong> for system activity.</p>
    </>
  );
}

// ---------- Users ----------
const KYC_FILTERS = [["", "All statuses"], ["pending", "KYC pending"], ["verified", "KYC approved"], ["rejected", "KYC rejected"], ["suspended", "Suspended"]];
export function Users({ onExpired }: Expired) {
  const toast = useToast();
  const [q, setQ] = useState(""); const [role, setRole] = useState(""); const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  const [dq, setDq] = useState("");
  useEffect(() => { const t = window.setTimeout(() => { setDq(q); setPage(1); }, 250); return () => window.clearTimeout(t); }, [q]);
  const state = usePaged<AdminUserRow>("/admin/users", { q: dq, role, status, page }, onExpired);
  const [target, setTarget] = useState<{ user: AdminUserRow; mode: "suspend" | "unsuspend" } | null>(null);
  return (
    <>
      <ListCard state={state} page={page} onPage={setPage} emptyTitle="No users found" emptyText="Nobody matches these filters."
        toolbar={<>
          <SearchBox value={q} onChange={setQ} label="Search users" placeholder="Search name or email" />
          <select aria-label="Filter by role" value={role} onChange={(e) => { setRole(e.target.value); setPage(1); }}><option value="">All roles</option><option value="customer">Customers</option><option value="advocate">Professionals</option></select>
          <select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}>{KYC_FILTERS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </>}>
        {(items) => (
          <table className="table admin-table">
            <thead><tr><th>Person</th><th>Role</th><th>Country</th><th>Status</th><th>Joined</th><th>Last sign-in</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
            <tbody>{items.map((u) => (
              <tr key={u.id}>
                <td><strong>{u.name}</strong><div className="tiny muted">{u.email}</div></td>
                <td data-label="Role">{u.role === "customer" ? "Customer" : pretty(u.provider_type)}</td>
                <td data-label="Country">{u.country ?? "—"}</td>
                <td data-label="Status">{u.suspended ? <Status value="suspended" /> : u.kyc_status ? <Status value={u.kyc_status} /> : <span className="badge b-success">Active</span>}</td>
                <td data-label="Joined" className="small">{u.created_at ? fmtDateTime(u.created_at) : "—"}</td>
                <td data-label="Last sign-in" className="small">{u.last_login_at ? fmtDateTime(u.last_login_at) : "Never"}</td>
                <td><div className="admin-actions">
                  {u.suspended
                    ? <button className="btn btn-outline btn-sm" onClick={() => setTarget({ user: u, mode: "unsuspend" })}>Restore</button>
                    : <button className="btn btn-outline btn-sm danger" onClick={() => setTarget({ user: u, mode: "suspend" })}>Suspend</button>}
                </div></td>
              </tr>))}</tbody>
          </table>)}
      </ListCard>
      {target && <SuspendModal {...target} onClose={() => setTarget(null)} onExpired={onExpired}
        onDone={(msg) => { setTarget(null); toast(msg); state.reload(); }} />}
    </>
  );
}

function SuspendModal({ user, mode, onClose, onDone, onExpired }: { user: AdminUserRow; mode: "suspend" | "unsuspend"; onClose: () => void; onDone: (m: string) => void } & Expired) {
  const [reason, setReason] = useState(""); const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      await adminApi(`/admin/users/${user.id}/${mode}`, { method: "POST", body: JSON.stringify(mode === "suspend" ? { reason } : {}) });
      onDone(mode === "suspend" ? `${user.name} was suspended and signed out.` : `${user.name}'s account was restored.`);
    } catch (err) { if (err instanceof AdminAuthError) onExpired(err.message); else setError((err as Error).message); } finally { setBusy(false); }
  }
  return (
    <Modal title={mode === "suspend" ? `Suspend ${user.name}?` : `Restore ${user.name}?`} onClose={onClose}>
      <form onSubmit={submit}>
        <p className="muted" style={{ marginTop: 0 }}>{mode === "suspend" ? "They are signed out straight away and can't sign in until you restore the account. Their documents and history are kept." : "They will be able to sign in again."}</p>
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}
        {mode === "suspend" && <div className="field"><label htmlFor="sus-reason">Reason (kept in the audit trail)</label><textarea id="sus-reason" rows={3} maxLength={300} required value={reason} onChange={(e) => setReason(e.target.value)} /></div>}
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
          <button className={`btn ${mode === "suspend" ? "btn-danger" : "btn-primary"}`} disabled={busy || (mode === "suspend" && reason.trim().length < 3)}>{busy ? <Spinner /> : mode === "suspend" ? "Suspend account" : "Restore account"}</button>
        </div>
      </form>
    </Modal>
  );
}

// ---------- Orders ----------
export function Orders({ onExpired }: Expired) {
  const [q, setQ] = useState(""); const [dq, setDq] = useState(""); const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  useEffect(() => { const t = window.setTimeout(() => { setDq(q); setPage(1); }, 250); return () => window.clearTimeout(t); }, [q]);
  const state = usePaged<AdminOrderRow>("/admin/requests", { q: dq, status, page }, onExpired);
  return (
    <ListCard state={state} page={page} onPage={setPage} emptyTitle="No translations yet" emptyText="Uploaded documents appear here — file names and status only, never their text."
      toolbar={<><SearchBox value={q} onChange={setQ} label="Search translations" placeholder="Search file or customer" />
        <select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option><option value="processing">In progress</option><option value="completed">Completed</option><option value="failed">Failed</option></select></>}>
      {(items) => (
        <table className="table admin-table">
          <thead><tr><th>Document</th><th>Customer</th><th>Languages</th><th>Pages</th><th>Status</th><th>Payment</th><th>Uploaded</th></tr></thead>
          <tbody>{items.map((r) => (
            <tr key={r.id}><td><strong>{r.document}</strong><div className="tiny muted">{pretty(r.urgency)} delivery</div></td><td data-label="Customer">{r.customer ?? "—"}</td>
              <td data-label="Languages" className="small">{r.from ?? "Auto"} → {r.to}</td><td data-label="Pages">{r.pages ?? "—"}</td>
              <td data-label="Status"><Status value={r.status} />{r.accuracy != null && <div className="tiny muted">{Math.round(r.accuracy)}% est. accuracy</div>}</td>
              <td data-label="Payment"><Status value={r.payment_status} /></td><td data-label="Uploaded" className="small">{r.created_at ? fmtDateTime(r.created_at) : "—"}</td></tr>))}</tbody>
        </table>)}
    </ListCard>
  );
}

// ---------- Payments ----------
export function Payments({ onExpired }: Expired) {
  const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  const state = usePaged<AdminPaymentRow>("/admin/payments", { status, page }, onExpired);
  const d = state.data as (typeof state.data & { revenue?: number; symbol?: string }) | null;
  return (
    <ListCard state={state} page={page} onPage={setPage} emptyTitle="No payments yet" emptyText="Successful and declined payments appear here."
      toolbar={<><select aria-label="Filter by status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All payments</option><option value="succeeded">Paid</option><option value="failed">Declined</option></select>
        {d?.revenue != null && <span className="small muted">Total collected: <strong>{money(d.revenue, d.symbol)}</strong></span>}</>}>
      {(items) => (
        <table className="table admin-table">
          <thead><tr><th>When</th><th>Customer</th><th>For</th><th>Amount</th><th>Method</th><th>Status</th></tr></thead>
          <tbody>{items.map((p) => (
            <tr key={p.id}><td className="small nowrap">{p.at ? fmtDateTime(p.at) : "—"}<div className="tiny muted mono">{p.invoice_no}</div></td><td data-label="Customer">{p.customer ?? "—"}</td>
              <td data-label="For">{p.label}<div className="tiny muted">{p.document}</div></td><td data-label="Amount" className="mono">{money(p.amount, d?.symbol)}</td><td data-label="Method" className="small">{p.method ?? "—"}</td>
              <td data-label="Status"><Status value={p.status} />{p.failure_reason && <div className="tiny muted">{p.failure_reason}</div>}</td></tr>))}</tbody>
        </table>)}
    </ListCard>
  );
}

// ---------- Jobs ----------
export function Jobs({ onExpired }: Expired) {
  const toast = useToast();
  const [stage, setStage] = useState(""); const [page, setPage] = useState(1);
  const state = usePaged<AdminJobRow>("/admin/jobs", { stage, page }, onExpired);
  const [job, setJob] = useState<AdminJobRow | null>(null); const [view, setView] = useState<string | null>(null);
  return (
    <>
      <ListCard state={state} page={page} onPage={setPage} emptyTitle="No certification jobs" emptyText="Jobs appear when a customer orders a certification."
        toolbar={<select aria-label="Filter by stage" value={stage} onChange={(e) => { setStage(e.target.value); setPage(1); }}><option value="">All jobs</option><option value="pending">Pending</option><option value="assigned">Assigned (offered)</option><option value="accepted">Accepted</option><option value="in_progress">In progress</option><option value="completed">Completed</option></select>}>
        {(items) => (
          <table className="table admin-table">
            <thead><tr><th>Job</th><th>Customer</th><th>Professional</th><th>Due</th><th>Status</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
            <tbody>{items.map((j) => (
              <tr key={j.id}><td><strong>{j.label}</strong><div className="tiny muted mono">{j.ref ?? ""}</div><div className="tiny muted">{j.from ?? "Auto"} → {j.to} · {j.pages ?? "?"} pp · {pretty(j.urgency)}</div></td>
                <td data-label="Customer">{j.customer ?? "—"}</td><td data-label="Professional">{j.professional ?? <span className="muted">Unassigned</span>}</td>
                <td data-label="Due" className="small">{j.due_at ? fmtDateTime(j.due_at) : "—"}</td><td data-label="Status"><Status value={j.stage ?? j.status} />{(j.reassignments ?? 0) > 0 && <div className="tiny muted">{j.reassignments} reassigned</div>}</td>
                <td><div className="admin-actions"><button className="btn btn-outline btn-sm" onClick={() => setView(j.id)}>Timeline</button>{(j.status === "open" || j.status === "assigned" || j.status === "in_progress") && <button className="btn btn-outline btn-sm" onClick={() => setJob(j)}>Reassign</button>}</div></td></tr>))}</tbody>
          </table>)}
      </ListCard>
      {view && <JobTimeline id={view} onClose={() => setView(null)} onExpired={onExpired} />}
      {job && <ReassignModal job={job} onClose={() => setJob(null)} onExpired={onExpired} onDone={(m) => { setJob(null); toast(m); state.reload(); }} />}
    </>
  );
}

function JobTimeline({ id, onClose, onExpired }: { id: string; onClose: () => void } & Expired) {
  const [d, setD] = useState<JobDetail | null>(null); const [error, setError] = useState("");
  useEffect(() => { adminApi<JobDetail>(`/admin/jobs/${id}`).then(setD).catch((e) => (e instanceof AdminAuthError ? onExpired(e.message) : setError((e as Error).message))); }, [id, onExpired]);
  return (
    <Modal title={d ? `Request ${d.job.ref ?? ""}` : "Request"} onClose={onClose}>
      {error ? <div className="alert alert-error" role="alert">{error}</div> : !d ? <div className="center"><Spinner /></div> : <>
        <p className="small" style={{ marginTop: 0 }}><strong>{d.document.name ?? d.job.label}</strong><br /><span className="muted">{d.document.from ?? "Auto"} → {d.document.to} · {d.document.pages ?? "?"} pp{d.document.tokens != null ? ` · ${d.document.tokens.toLocaleString()} tokens` : ""}{d.document.seconds != null ? ` · ${d.document.seconds.toFixed(1)} s AI time` : ""}</span></p>
        <ol className="small" style={{ paddingLeft: "1.1rem", margin: 0 }}>{d.timeline.map((t, i) => <li key={i} style={{ marginBottom: ".4rem" }}><strong>{pretty(t.event)}</strong>{t.professional ? ` — ${t.professional}` : ""}<div className="tiny muted">{fmtDateTime(t.at)}{t.by ? ` · by ${t.by}` : ""}{t.note ? ` · ${t.note}` : ""}</div></li>)}</ol></>}
    </Modal>
  );
}

function ReassignModal({ job, onClose, onDone, onExpired }: { job: AdminJobRow; onClose: () => void; onDone: (m: string) => void } & Expired) {
  const canRelease = job.status === "in_progress" || job.status === "assigned";
  const [action, setAction] = useState<"release" | "assign">(canRelease ? "release" : "assign");
  const [pro, setPro] = useState(""); const [pros, setPros] = useState<AdminUserRow[]>([]); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  useEffect(() => { adminApi<{ items: AdminUserRow[] }>("/admin/users?role=advocate&status=verified&limit=100").then((d) => setPros(d.items.filter((p) => !p.suspended))).catch(() => undefined); }, []);
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError("");
    try {
      await adminApi(`/admin/jobs/${job.id}/reassign`, { method: "POST", body: JSON.stringify({ action, professional_id: action === "assign" ? pro : undefined, reason }) });
      onDone(action === "release" ? "The job is back on the open board." : "The job was assigned.");
    } catch (err) { if (err instanceof AdminAuthError) onExpired(err.message); else setError((err as Error).message); } finally { setBusy(false); }
  }
  return (
    <Modal title={`Reassign: ${job.label}`} onClose={onClose}>
      <form onSubmit={submit}>
        {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}
        <div className="seg" role="radiogroup" aria-label="What to do">
          {canRelease && <button type="button" role="radio" aria-checked={action === "release"} className={action === "release" ? "active" : ""} onClick={() => setAction("release")}>Put back on the board</button>}
          <button type="button" role="radio" aria-checked={action === "assign"} className={action === "assign" ? "active" : ""} onClick={() => setAction("assign")}>Assign to someone</button>
        </div>
        {action === "assign" && <div className="field"><label htmlFor="reassign-pro">Verified professional</label>
          <select id="reassign-pro" required value={pro} onChange={(e) => setPro(e.target.value)}><option value="">Choose…</option>{pros.map((p) => <option key={p.id} value={p.id}>{p.name} · {pretty(p.provider_type)}</option>)}</select></div>}
        <div className="field"><label htmlFor="reassign-reason">Reason (kept in the audit trail)</label><textarea id="reassign-reason" rows={2} maxLength={300} required value={reason} onChange={(e) => setReason(e.target.value)} /></div>
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn btn-outline" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" disabled={busy || reason.trim().length < 3 || (action === "assign" && !pro)}>{busy ? <Spinner /> : <><Icon name="check" size={16} /> Confirm</>}</button>
        </div>
      </form>
    </Modal>
  );
}
