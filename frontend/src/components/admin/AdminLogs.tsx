import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { AdminAuthError, adminApi } from "../../api";
import { Icon } from "../../icons";
import type { LogEntry, LogKind, LogLevel, LogList, LogSummary, RouteStat, TokenRow } from "../../types";
import { Empty, Spinner, fmtDateTime } from "../../ui";
import { Pager } from "./adminKit";

const KINDS: { id: "" | LogKind; label: string }[] = [
  { id: "", label: "All activity" }, { id: "request", label: "API requests" }, { id: "translation", label: "Translations" }, { id: "payment", label: "Payments" },
  { id: "auth", label: "Sign-ins" }, { id: "security", label: "Security" }, { id: "admin", label: "Admin actions" }, { id: "error", label: "Errors" }, { id: "system", label: "System" },
];
const LEVELS: { id: "" | LogLevel; label: string }[] = [{ id: "", label: "Any status" }, { id: "info", label: "Success / info" }, { id: "warn", label: "Warnings" }, { id: "error", label: "Failed / errors" }];
const WINDOWS = [{ h: 1, label: "Last hour" }, { h: 6, label: "Last 6 hours" }, { h: 24, label: "Last 24 hours" }, { h: 168, label: "Last 7 days" }, { h: 720, label: "Last 30 days" }];
const LEVEL_BADGE: Record<LogLevel, string> = { info: "b-info", warn: "b-warn", error: "b-danger" };
const PAGE = 50;

const n = (v: number) => v.toLocaleString("en-IN");
function uptime(sec: number) {
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}
const statusCls = (s: number | null) => (s == null ? "" : s >= 500 ? "st-5" : s >= 400 ? "st-4" : "st-2");

/** Admin → Logs: system health, API performance, translation / token usage and a searchable activity feed. */
export default function AdminLogs({ onExpired }: { onExpired: (message: string) => void }) {
  const [hours, setHours] = useState(24);
  const [kind, setKind] = useState<"" | LogKind>("");
  const [level, setLevel] = useState<"" | LogLevel>("");
  const [query, setQuery] = useState("");
  const [needle, setNeedle] = useState("");           // the search text after the typing pause
  const [live, setLive] = useState(false);
  const [summary, setSummary] = useState<LogSummary | null>(null);
  const [rows, setRows] = useState<LogEntry[] | null>(null);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [dateFrom, setDateFrom] = useState(""); const [dateTo, setDateTo] = useState("");
  const [userQ, setUserQ] = useState(""); const [userNeedle, setUserNeedle] = useState("");
  const [event, setEvent] = useState(""); const [events, setEvents] = useState<string[]>([]);
  const [requestId, setRequestId] = useState("");
  const [related, setRelated] = useState<LogEntry[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const latest = useRef(0);

  useEffect(() => { const t = window.setTimeout(() => { setNeedle(query.trim()); setUserNeedle(userQ.trim()); setPage(1); }, 350); return () => window.clearTimeout(t); }, [query, userQ]);
  useEffect(() => { adminApi<{ events: string[] }>("/admin/logs/facets").then((d) => setEvents(d.events)).catch(() => undefined); }, []);

  const fail = useCallback((err: unknown) => { if (err instanceof AdminAuthError) onExpired(err.message); else setError((err as Error).message); }, [onExpired]);
  const params = useCallback((pg: number) => new URLSearchParams({ hours: String(hours), limit: String(PAGE), page: String(pg), ...(kind ? { kind } : {}), ...(level ? { level } : {}), ...(needle ? { q: needle } : {}),
    ...(dateFrom ? { date_from: dateFrom } : {}), ...(dateTo ? { date_to: dateTo } : {}), ...(userNeedle ? { user: userNeedle } : {}), ...(event ? { event } : {}), ...(requestId.trim() ? { request_id: requestId.trim() } : {}) }).toString(), [hours, kind, level, needle, dateFrom, dateTo, userNeedle, event, requestId]);

  const load = useCallback(async () => {
    const mine = ++latest.current;                      // ignore answers that arrive after a newer request
    setBusy(true); setError("");
    try {
      const [s, l] = await Promise.all([adminApi<LogSummary>(`/admin/logs/summary?hours=${hours}`), adminApi<LogList>(`/admin/logs?${params(page)}`)]);
      if (mine !== latest.current) return;
      setSummary(s); setRows(l.logs); setTotal(l.total); setPages(l.pages ?? 1);
    } catch (err) { if (mine === latest.current) fail(err); }
    finally { if (mine === latest.current) setBusy(false); }
  }, [hours, params, page, fail]);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (!live) return; const t = window.setInterval(() => void load(), 15000); return () => window.clearInterval(t); }, [live, load]);

  async function toggle(e: LogEntry) {   // open one entry in full: user name, ids and the other steps of the same request
    if (open === e.id) { setOpen(null); return; }
    setOpen(e.id); setRelated([]);
    try { const d = await adminApi<{ related: LogEntry[] }>(`/admin/logs/entry/${e.id}`); setRelated(d.related); } catch (err) { if (err instanceof AdminAuthError) onExpired(err.message); }
  }
  const resetPage = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };

  const r = summary?.requests, t = summary?.translations, sys = summary?.system;
  const peak = Math.max(1, ...(summary?.series.map((b) => b.requests) ?? [1]));

  return (
    <div className="logs">
      <div className="logs-bar">
        <div className="row">
          <label className="visually-hidden" htmlFor="log-window">Time window</label>
          <select id="log-window" value={hours} onChange={(e) => { setHours(Number(e.target.value)); setPage(1); }}>{WINDOWS.map((w) => <option key={w.h} value={w.h}>{w.label}</option>)}</select>
          <label className="live-toggle"><input type="checkbox" checked={live} onChange={(e) => setLive(e.target.checked)} /> Auto-refresh (15 s)</label>
        </div>
        <button className="btn btn-outline btn-sm" onClick={() => void load()} disabled={busy}><Icon name="refresh" size={15} /> Refresh</button>
      </div>

      {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error} <button className="link-btn" onClick={() => void load()}>Try again</button></div>}
      {!summary && !error && <div className="center muted" style={{ padding: "3rem" }}><Spinner /> <span style={{ marginLeft: ".5rem" }}>Loading logs…</span></div>}

      {summary && r && t && sys && (
        <>
          <div className="grid-4 logs-stats">
            <div className="card stat accent"><div className="l">API requests</div><div className="v">{n(r.total)}</div><div className="s">{n(r.client_errors)} client errors (4xx)</div></div>
            <div className="card stat"><div className="l">Server error rate</div><div className="v" style={{ color: r.error_rate > 2 ? "var(--danger)" : undefined }}>{r.error_rate}%</div><div className="s">{n(r.errors)} failed with 5xx</div></div>
            <div className="card stat"><div className="l">Response time</div><div className="v">{Math.round(r.avg_ms)} ms</div><div className="s">p95 {Math.round(r.p95_ms)} ms · {n(r.slow)} slow (&gt;{r.slow_threshold_ms} ms)</div></div>
            <div className="card stat"><div className="l">Translating now</div><div className="v">{sys.translating_now}</div><div className="s">{t.completed} done · {t.failed} failed in this window</div></div>
          </div>

          <div className="card card-pad" style={{ marginTop: "1.1rem" }}>
            <div className="spread"><h3 className="card-title">Traffic</h3><span className="tiny muted">requests per period · <span className="dot err" /> server errors</span></div>
            <div className="bars" role="img" aria-label={`Requests over the last ${summary.hours} hours: ${r.total} in total, ${r.errors} server errors`}>
              {summary.series.map((b) => (
                <div className="bar-col" key={b.start} title={`${fmtDateTime(b.start)} — ${b.requests} requests, ${b.errors} errors`}>
                  <div className="bar" style={{ height: `${Math.max(b.requests ? 4 : 0, (b.requests / peak) * 100)}%` }}>{b.errors > 0 && <div className="bar-err" style={{ height: `${(b.errors / b.requests) * 100}%` }} />}</div>
                </div>))}
            </div>
          </div>

          <div className="grid-2" style={{ marginTop: "1.1rem" }}>
            <div className="card card-pad">
              <h3 className="card-title">Translation &amp; token usage</h3>
              <div className="kv">
                <span>Documents translated</span><b>{n(t.completed)}</b><span>Pages</span><b>{n(t.pages)}</b>
                <span>AI tokens (total)</span><b>{n(t.tokens_total)}</b><span>Input / output</span><b>{n(t.tokens_in)} / {n(t.tokens_out)}</b>
                <span>Avg tokens per document</span><b>{n(t.avg_tokens)}</b><span>Avg translation time</span><b>{t.avg_seconds}s</b>
                <span>Urgent / Express orders</span><b>{t.by_urgency.urgent} / {t.by_urgency.express}</b><span>Payments (declined)</span><b>{summary.payments.count} ({summary.payments.failed})</b>
              </div>
              {t.estimated_tokens && <p className="tiny muted" style={{ margin: ".6rem 0 0" }}>Some counts are estimates: the AI service did not report its own token usage for those requests.</p>}
              {Object.keys(t.by_complexity).length > 0 ? (
                <div className="table-wrap" style={{ marginTop: ".8rem" }}><table className="table">
                  <thead><tr><th>Complexity</th><th>Docs</th><th>Avg tokens</th><th>Avg time</th></tr></thead>
                  <tbody>{(["simple", "standard", "complex"] as const).filter((k) => t.by_complexity[k]).map((k) => { const c = t.by_complexity[k]!; return (
                    <tr key={k}><td style={{ textTransform: "capitalize" }}>{k}</td><td>{c.documents}</td><td className="mono">{n(c.avg_tokens)}</td><td className="mono">{c.avg_seconds}s</td></tr>); })}</tbody>
                </table></div>
              ) : <p className="small muted" style={{ marginTop: ".8rem" }}>No completed translations in this window yet.</p>}
            </div>

            <div className="card card-pad">
              <h3 className="card-title">System</h3>
              <div className="kv">
                <span>Uptime</span><b>{uptime(sys.uptime_seconds)}</b><span>Memory (server process)</span><b>{sys.memory_mb} MB</b>
                <span>CPU load (1/5/15 min)</span><b>{sys.load_avg ? sys.load_avg.join(" / ") : "n/a"}{sys.cpu_count ? ` · ${sys.cpu_count} cores` : ""}</b>
                <span>Disk free</span><b>{sys.disk_free_gb} of {sys.disk_total_gb} GB</b><span>Database</span><b>{sys.database}</b>
                <span>AI key configured</span><b>{sys.gemini_configured ? "Yes" : <span className="error-text">No</span>}</b>
                {sys.cache && <><span>Translation cache</span><b>{sys.cache.state === "connected" ? `Redis · ${n(sys.cache.hits)} hits` : sys.cache.state === "off" ? "Off (no REDIS_URL)" : <span className="error-text">Redis unreachable</span>}</b></>}
                {summary.security && <><span>Security events</span><b>{n(summary.security.events)} · {n(summary.security.failed_logins)} failed sign-ins{summary.security.blocked ? ` · ${n(summary.security.blocked)} blocked` : ""}</b></>}
                <span>Log entries kept</span><b>{n(sys.log_entries)} · {sys.retention_days} days</b>
              </div>
              {sys.database.startsWith("in-memory") && <div className="alert alert-warn small" style={{ marginTop: ".8rem" }}>Using a temporary database: logs and accounts are lost when the server restarts.</div>}
            </div>
          </div>

          {((t.by_language?.length ?? 0) > 0 || (t.by_doc_type?.length ?? 0) > 0) && (
            <div className="grid-2" style={{ marginTop: "1.1rem" }}>
              <TokenTable title="Token use by language" first="Into language" rows={t.by_language ?? []} />
              <TokenTable title="Token use by document type" first="Type" rows={t.by_doc_type ?? []} note={t.segments ? `${n(t.cached_segments ?? 0)} of ${n(t.segments)} text segments came from the cache (no tokens spent).` : undefined} />
            </div>
          )}

          <div className="grid-2" style={{ marginTop: "1.1rem" }}>
            <RouteTable title="Slowest endpoints" rows={summary.slowest} />
            <RouteTable title="Busiest endpoints" rows={summary.busiest} />
          </div>
        </>
      )}

      <div className="card" style={{ marginTop: "1.1rem" }}>
        <div className="admin-toolbar logs-filters">
          <label className="admin-search"><Icon name="search" size={17} /><input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search message or endpoint" aria-label="Search logs" autoComplete="off" /></label>
          <select value={kind} onChange={(e) => resetPage(setKind)(e.target.value as "" | LogKind)} aria-label="Filter by type">{KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}</select>
          <select value={level} onChange={(e) => resetPage(setLevel)(e.target.value as "" | LogLevel)} aria-label="Filter by level">{LEVELS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}</select>
          <span className="tiny muted" aria-live="polite">{rows ? `${n(total)} entr${total === 1 ? "y" : "ies"}` : ""}</span>
        </div>
        <div className="admin-toolbar logs-filters" style={{ borderTop: 0, paddingTop: 0 }}>
          <label className="small muted">From <input type="date" value={dateFrom} max={dateTo || undefined} onChange={(e) => resetPage(setDateFrom)(e.target.value)} aria-label="From date" /></label>
          <label className="small muted">To <input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => resetPage(setDateTo)(e.target.value)} aria-label="To date" /></label>
          <input type="search" value={userQ} onChange={(e) => setUserQ(e.target.value)} placeholder="User name" aria-label="Filter by user" autoComplete="off" />
          <select value={event} onChange={(e) => resetPage(setEvent)(e.target.value)} aria-label="Filter by activity">{[<option key="" value="">Any activity</option>, ...events.map((x) => <option key={x} value={x}>{x.replace(/_/g, " ")}</option>)]}</select>
          <input type="search" value={requestId} onChange={(e) => resetPage(setRequestId)(e.target.value)} placeholder="Request / job ID" aria-label="Filter by request ID" autoComplete="off" />
          {(dateFrom || dateTo || userQ || event || requestId) && <button className="link-btn small" onClick={() => { setDateFrom(""); setDateTo(""); setUserQ(""); setEvent(""); setRequestId(""); setPage(1); }}>Clear filters</button>}
        </div>
        {rows === null ? <div className="center muted" style={{ padding: "2rem" }}><Spinner /></div>
          : rows.length === 0 ? <Empty title="No activity found">Nothing matches these filters in this time window.</Empty>
          : (
            <div className="table-wrap" style={{ opacity: busy ? .6 : 1 }}>
              <table className="table logs-table stack-sm">
                <thead><tr><th>Time</th><th>Status</th><th>Type</th><th>User</th><th>Activity</th><th>HTTP</th><th style={{ textAlign: "right" }}>Time (ms)</th></tr></thead>
                <tbody>{rows.map((e) => (
                  <Fragment key={e.id}>
                    <tr className={`log-row${open === e.id ? " open" : ""}`} onClick={() => void toggle(e)} tabIndex={0} aria-expanded={open === e.id}
                      onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); void toggle(e); } }}>
                      <td data-label="Time" className="nowrap small">{fmtDateTime(e.at)}</td>
                      <td data-label="Status"><span className={`badge ${LEVEL_BADGE[e.level]}`}>{e.level === "info" ? "success" : e.level === "error" ? "failed" : "warning"}</span></td>
                      <td data-label="Type" className="small" style={{ textTransform: "capitalize" }}>{e.kind}</td>
                      <td data-label="User" className="small">{e.user_name ?? (e.user ? "—" : "")}{e.role && <div className="tiny muted">{e.role}</div>}</td>
                      <td data-label="Activity" className="log-msg">{e.message}{e.event && <div className="tiny muted mono">{e.event}</div>}</td>
                      <td data-label="HTTP" className={`mono ${statusCls(e.status)}`}>{e.status ?? "—"}</td>
                      <td data-label="Time (ms)" className="mono" style={{ textAlign: "right" }}>{e.ms != null ? Math.round(e.ms) : "—"}</td>
                    </tr>
                    {open === e.id && (
                      <tr className="log-detail"><td colSpan={7}>
                        <div className="kv small">
                          <span>When</span><b>{new Date(e.at).toLocaleString("en-IN")}</b>
                          {e.path && <><span>Endpoint</span><b className="mono">{e.method} {e.path}</b></>}
                          {(e.user || e.user_name) && <><span>User</span><b>{e.user_name ?? "—"}{e.role ? ` (${e.role})` : ""} <span className="mono muted">{e.user}</span></b></>}
                          {e.event && <><span>Activity type</span><b className="mono">{e.event}</b></>}
                          {e.request_id && <><span>Request / job ID</span><b className="mono">{e.request_id}</b></>}
                          {e.ip && <><span>Network address</span><b className="mono">{e.ip}</b></>}
                        </div>
                        {e.meta && <pre className="log-meta">{JSON.stringify(e.meta, null, 2)}</pre>}
                        {related.length > 0 && <div style={{ marginTop: ".7rem" }}><div className="small"><strong>Same request — timeline</strong></div><ol className="small muted" style={{ margin: ".3rem 0 0", paddingLeft: "1.1rem" }}>{related.map((x) => <li key={x.id}>{fmtDateTime(x.at)} — {x.message}</li>)}</ol></div>}
                      </td></tr>)}
                  </Fragment>))}
                </tbody>
              </table>
            </div>)}
        {rows && rows.length > 0 && <Pager page={page} pages={pages} total={total} onPage={setPage} />}
      </div>
    </div>
  );
}

function RouteTable({ title, rows }: { title: string; rows: RouteStat[] }) {
  return (
    <div className="card card-pad">
      <h3 className="card-title">{title}</h3>
      {rows.length === 0 ? <p className="small muted">No requests in this window.</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>Endpoint</th><th>Calls</th><th>Avg</th><th>Max</th><th>5xx</th></tr></thead>
          <tbody>{rows.map((x) => <tr key={x.route}><td className="mono small" style={{ wordBreak: "break-all" }}>{x.route}</td><td>{n(x.count)}</td><td className="mono">{Math.round(x.avg_ms)} ms</td><td className="mono">{Math.round(x.max_ms)} ms</td><td>{x.errors || "—"}</td></tr>)}</tbody>
        </table></div>)}
    </div>
  );
}

function TokenTable({ title, first, rows, note }: { title: string; first: string; rows: TokenRow[]; note?: string }) {
  return (
    <div className="card card-pad">
      <h3 className="card-title">{title}</h3>
      {rows.length === 0 ? <p className="small muted">No completed translations in this window.</p> : (
        <div className="table-wrap"><table className="table">
          <thead><tr><th>{first}</th><th>Docs</th><th>Tokens / page</th><th title="1.0 = the average cost per page across everything">Cost index</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.name}><td style={{ textTransform: r.name.length <= 4 ? "uppercase" : undefined }}>{r.name}</td><td>{n(r.documents)}</td><td className="mono">{n(r.tokens_per_page)}</td><td className="mono">{r.cost_index != null ? `${r.cost_index.toFixed(2)}×` : "—"}</td></tr>)}</tbody>
        </table></div>)}
      {note && <p className="tiny muted" style={{ margin: ".6rem 0 0" }}>{note}</p>}
    </div>
  );
}
