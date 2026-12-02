import { useEffect, useState } from "react";
import { AdminAuthError, adminApi } from "../../api";
import type { AdminTokenRow, DispatchOverview, TokenOverview, TranslatorRow } from "../../types";
import { Spinner, fmtDateTime } from "../../ui";
import { ListCard, SearchBox, Pager, Status, pretty, usePaged } from "./adminKit";

type Expired = { onExpired: (message: string) => void };
const n = (v: number | null | undefined) => (v == null ? "—" : v.toLocaleString());
const hrs = (v: number | null | undefined) => (v == null ? "—" : v < 1 ? `${Math.round(v * 60)} min` : `${v.toFixed(1)} h`);

function useLoad<T>(path: string, onExpired: (m: string) => void) {
  const [d, setD] = useState<T | null>(null); const [error, setError] = useState("");
  useEffect(() => { adminApi<T>(path).then(setD).catch((e) => (e instanceof AdminAuthError ? onExpired(e.message) : setError((e as Error).message))); }, [path, onExpired]);
  return { d, error };
}

// ---------- Allocation dashboard ----------
export function Allocation({ onExpired }: Expired) {
  const { d, error } = useLoad<DispatchOverview>("/admin/dispatch", onExpired);
  if (error) return <div className="alert alert-error" role="alert">{error}</div>;
  if (!d) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  const st = d.stages;
  const tile = (l: string, v: string | number, s: string) => <div key={l} className="card stat"><div className="l">{l}</div><div className="v">{v}</div><div className="s">{s}</div></div>;
  return (
    <>
      <div className="grid-4" style={{ marginBottom: "1.2rem" }}>
        {tile("Pending", st.pending, "in the category queue")}{tile("Assigned", st.assigned, "offered, awaiting a reply")}
        {tile("Accepted / in progress", st.accepted + st.in_progress, `${st.accepted} accepted · ${st.in_progress} working`)}{tile("Completed", st.completed, `${st.failed} AI failures`)}
      </div>
      <div className="grid-4" style={{ marginBottom: "1.2rem" }}>
        {tile("Avg. completion", hrs(d.avg_hours.order_to_complete), "from order to certified")}{tile("Avg. queue wait", hrs(d.avg_hours.queue_wait), "until a translator accepts")}
        {tile("Avg. working time", hrs(d.avg_hours.accept_to_complete), "accept to complete")}{tile("Avg. AI time", d.avg_translation_seconds == null ? "—" : `${d.avg_translation_seconds.toFixed(1)} s`, "per translation")}
      </div>
      <div className="card" style={{ marginBottom: "1.2rem" }}>
        <div className="card-pad"><h3 style={{ margin: 0 }}>Translators per category</h3>
          <p className="tiny muted" style={{ margin: ".2rem 0 0" }}>Jobs are offered first-in-first-out to the available translator with the fewest active jobs (limit {d.limits.max_active}). An offer not answered within {d.limits.response_minutes} min goes to the next person. Auto-allocation is {d.limits.auto ? "on" : "off"}.</p></div>
        <div className="table-wrap"><table className="table admin-table">
          <thead><tr><th>Category</th><th>Available</th><th>Busy</th><th>Away</th><th>Pending</th><th>Assigned</th><th>In progress</th><th>Completed</th><th>Avg. time</th></tr></thead>
          <tbody>{d.categories.map((c) => <tr key={c.type}><td><strong>{c.label}</strong></td><td data-label="Available">{c.available}</td><td data-label="Busy">{c.busy}</td><td data-label="Away">{c.unavailable}</td>
            <td data-label="Pending">{c.pending}</td><td data-label="Assigned">{c.assigned}</td><td data-label="In progress">{c.in_progress}</td><td data-label="Completed">{c.completed}</td><td data-label="Avg. time">{hrs(c.avg_hours)}</td></tr>)}</tbody>
        </table></div>
      </div>
      <div className="grid-2">
        <div className="card"><div className="card-pad"><h3 style={{ margin: 0 }}>Reassignment history <span className="muted small">({d.reassignment_total})</span></h3></div>
          {d.reassignments.length === 0 ? <p className="small muted card-pad" style={{ paddingTop: 0 }}>No declines, time-outs or reassignments yet.</p> :
            <div className="table-wrap"><table className="table admin-table"><thead><tr><th>When</th><th>Request</th><th>Event</th><th>Translator</th></tr></thead>
              <tbody>{d.reassignments.map((r, i) => <tr key={i}><td className="small">{fmtDateTime(r.at)}</td><td className="mono small">{r.ref ?? r.job_id.slice(-6)}</td><td>{pretty(r.event)}{r.note && <div className="tiny muted">{r.note}</div>}</td><td className="small">{r.professional ?? r.by ?? "—"}</td></tr>)}</tbody></table></div>}
        </div>
        <div className="card"><div className="card-pad"><h3 style={{ margin: 0 }}>Recent failures</h3></div>
          {d.failures.length === 0 ? <p className="small muted card-pad" style={{ paddingTop: 0 }}>No failed translations.</p> :
            <div className="table-wrap"><table className="table admin-table"><thead><tr><th>When</th><th>Document</th><th>Error</th></tr></thead>
              <tbody>{d.failures.map((f) => <tr key={f.id}><td className="small">{f.at ? fmtDateTime(f.at) : "—"}</td><td className="small">{f.document}<div className="tiny muted">{f.customer ?? ""}</div></td><td className="small">{f.error}</td></tr>)}</tbody></table></div>}
        </div>
      </div>
    </>
  );
}

// ---------- Translators ----------
const STATE_BADGE: Record<string, string> = { available: "b-success", busy: "b-warn", away: "b-muted", suspended: "b-danger" };
export function Translators({ onExpired }: Expired) {
  const [q, setQ] = useState(""); const [dq, setDq] = useState(""); const [category, setCategory] = useState(""); const [page, setPage] = useState(1);
  useEffect(() => { const t = window.setTimeout(() => { setDq(q); setPage(1); }, 250); return () => window.clearTimeout(t); }, [q]);
  const state = usePaged<TranslatorRow>("/admin/translators", { q: dq, category, page }, onExpired);
  return (
    <ListCard state={state} page={page} onPage={setPage} emptyTitle="No translators found" emptyText="Nobody matches these filters."
      toolbar={<><SearchBox value={q} onChange={setQ} label="Search translators" placeholder="Search name" />
        <select aria-label="Filter by category" value={category} onChange={(e) => { setCategory(e.target.value); setPage(1); }}><option value="">All categories</option><option value="advocate">Advocates</option><option value="notary">Notaries</option><option value="certified_translator">Certified translators</option></select></>}>
      {(items) => (
        <table className="table admin-table">
          <thead><tr><th>Translator</th><th>State</th><th>Workload</th><th>Completed</th><th>Declined / timed out</th><th>Avg. time</th><th>Last assigned</th></tr></thead>
          <tbody>{items.map((t) => (
            <tr key={t.id}><td><strong>{t.name}</strong><div className="tiny muted">{pretty(t.provider_type)}{t.country ? ` · ${t.country}` : ""}</div></td>
              <td data-label="State"><span className={`badge ${STATE_BADGE[t.state] ?? "b-muted"}`}>{pretty(t.state)}</span></td>
              <td data-label="Workload"><div className="small">{t.active} / {t.limit} <span className="muted">({t.offered} offered · {t.in_progress} working)</span></div><div className="meter" aria-hidden="true"><span style={{ width: `${Math.min(100, (t.active / Math.max(1, t.limit)) * 100)}%` }} /></div></td>
              <td data-label="Completed">{t.completed}</td><td data-label="Declined / timed out">{t.declined} / {t.timeouts}</td><td data-label="Avg. time">{hrs(t.avg_hours)}</td>
              <td data-label="Last assigned" className="small">{t.last_assigned_at ? fmtDateTime(t.last_assigned_at) : "—"}</td></tr>))}</tbody>
        </table>)}
    </ListCard>
  );
}

// ---------- Tokens ----------
export function Tokens({ onExpired }: Expired) {
  const [q, setQ] = useState(""); const [dq, setDq] = useState(""); const [status, setStatus] = useState(""); const [page, setPage] = useState(1);
  useEffect(() => { const t = window.setTimeout(() => { setDq(q); setPage(1); }, 250); return () => window.clearTimeout(t); }, [q]);
  const state = usePaged<AdminTokenRow>("/admin/tokens", { q: dq, status, page }, onExpired);
  const o = state.data as unknown as TokenOverview | null;
  return (
    <>
      {o && <>
        <div className="grid-4" style={{ marginBottom: "1.2rem" }}>
          <div className="card stat"><div className="l">Documents</div><div className="v">{n(o.totals.documents)}</div><div className="s">{o.totals.estimated_documents} with estimated usage</div></div>
          <div className="card stat"><div className="l">Total tokens</div><div className="v">{n(o.totals.tokens)}</div><div className="s">input + output</div></div>
          <div className="card stat"><div className="l">Input tokens</div><div className="v">{n(o.totals.input)}</div><div className="s">sent to the AI</div></div>
          <div className="card stat"><div className="l">Output tokens</div><div className="v">{n(o.totals.output)}</div><div className="s">returned by the AI</div></div>
        </div>
        <div className="grid-2" style={{ marginBottom: "1.2rem" }}>
          <div className="card"><div className="card-pad"><h3 style={{ margin: 0 }}>Top customers</h3></div><div className="table-wrap"><table className="table admin-table"><thead><tr><th>Customer</th><th>Docs</th><th>Pages</th><th>Tokens</th></tr></thead>
            <tbody>{o.by_customer.length === 0 ? <tr><td colSpan={4} className="muted small">No usage yet.</td></tr> : o.by_customer.map((c) => <tr key={c.customer_id}><td>{c.customer ?? "—"}</td><td>{c.documents}</td><td>{c.pages}</td><td>{n(c.tokens)}{c.estimated > 0 && <span className="tiny muted"> ({c.estimated} est.)</span>}</td></tr>)}</tbody></table></div></div>
          <div className="card"><div className="card-pad"><h3 style={{ margin: 0 }}>By translator</h3><p className="tiny muted" style={{ margin: ".2rem 0 0" }}>{o.note}</p></div><div className="table-wrap"><table className="table admin-table"><thead><tr><th>Translator</th><th>Jobs</th><th>Tokens</th></tr></thead>
            <tbody>{o.by_translator.length === 0 ? <tr><td colSpan={3} className="muted small">No certified documents yet.</td></tr> : o.by_translator.map((t) => <tr key={t.professional_id}><td>{t.professional ?? "—"}</td><td>{t.jobs}</td><td>{n(t.tokens)}</td></tr>)}</tbody></table></div></div>
        </div></>}
      <ListCard state={state} page={page} onPage={setPage} emptyTitle="No token usage yet" emptyText="Usage appears after a document is translated."
        toolbar={<><SearchBox value={q} onChange={setQ} label="Search documents" placeholder="Search document or request ID" />
          <select aria-label="Filter by translation status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">All statuses</option><option value="completed">Completed</option><option value="failed">Failed</option><option value="processing">Processing</option></select></>}>
        {(items) => (
          <table className="table admin-table">
            <thead><tr><th>Document</th><th>Languages</th><th>Type</th><th>Pages / size</th><th style={{ textAlign: "right" }}>In</th><th style={{ textAlign: "right" }}>Out</th><th style={{ textAlign: "right" }}>Total</th><th>Time</th><th>Status</th></tr></thead>
            <tbody>{items.map((r) => (
              <tr key={r.id}><td><strong>{r.document}</strong><div className="tiny muted">{r.ref ?? ""} · {r.customer ?? "—"}</div></td>
                <td data-label="Languages" className="small">{r.from ?? "Auto"} → {r.to}</td><td data-label="Type" className="small">{pretty(r.type)}</td>
                <td data-label="Pages / size" className="small">{r.pages ?? "?"} pp{r.size_bytes != null ? ` · ${(r.size_bytes / 1024).toFixed(0)} KB` : ""}</td>
                <td data-label="In" style={{ textAlign: "right" }}>{n(r.input_tokens)}</td><td data-label="Out" style={{ textAlign: "right" }}>{n(r.output_tokens)}</td>
                <td data-label="Total" style={{ textAlign: "right" }}><strong>{n(r.total_tokens)}</strong><div className="tiny muted">{r.basis === "actual" ? "actual" : r.basis === "estimated" ? "estimated" : "partly estimated"}</div></td>
                <td data-label="Time" className="small">{r.seconds == null ? "—" : `${r.seconds.toFixed(1)} s`}</td><td data-label="Status"><Status value={r.status} /></td></tr>))}</tbody>
          </table>)}
      </ListCard>
    </>
  );
}
export { Pager };
