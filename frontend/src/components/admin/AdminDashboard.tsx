import { useCallback, useEffect, useRef, useState } from "react";
import { AdminAuthError, adminApi, openAdminDocument } from "../../api";
import { Icon } from "../../icons";
import type { AdminDecisionResult, AdminList, AdminStatus, AdminSubmission } from "../../types";
import { Empty, Modal, Spinner, fmtDateTime, timeAgo, useToast } from "../../ui";
import { Logo } from "../Logo";
import AdminLogs from "./AdminLogs";
import { ThemeToggle } from "../ThemeToggle";

// Exactly the statuses the backend supports (pending / verified / rejected)
const TABS: { id: AdminStatus; label: string }[] = [
  { id: "pending", label: "Pending review" }, { id: "verified", label: "Approved" }, { id: "rejected", label: "Rejected" },
];
const BADGE: Record<AdminStatus, { cls: string; text: string }> = {
  pending: { cls: "b-warn", text: "Pending review" }, verified: { cls: "b-success", text: "Approved" }, rejected: { cls: "b-danger", text: "Rejected" },
};
const EMPTY: Record<AdminStatus, string> = {
  pending: "No applications are waiting for review. New submissions appear here.", verified: "No approved applications yet.", rejected: "No rejected applications.",
};
const MIN_REASON = 5;

type Mode = "view" | "approve" | "reject";

export default function AdminDashboard({ onSignOut, onExpired, onHome }: { onSignOut: () => void; onExpired: (message: string) => void; onHome: () => void }) {
  const toast = useToast();
  const [view, setView] = useState<"kyc" | "logs">("kyc");
  const [tab, setTab] = useState<AdminStatus>("pending");
  const [rows, setRows] = useState<AdminSubmission[] | null>(null);
  const [counts, setCounts] = useState<Record<AdminStatus, number> | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [review, setReview] = useState<{ item: AdminSubmission; mode: Mode } | null>(null);
  const [query, setQuery] = useState("");
  const latest = useRef(0);

  const load = useCallback(async (status: AdminStatus) => {
    const mine = ++latest.current;       // ignore answers that arrive after a newer request (quick tab switching)
    setLoading(true); setError("");
    try {
      const data = await adminApi<AdminList>(`/admin/kyc?status=${status}`);
      if (mine !== latest.current) return;
      setRows(data.submissions); setCounts(data.counts);
    } catch (err) {
      if (mine !== latest.current) return;
      if (err instanceof AdminAuthError) onExpired(err.message);
      else { setError((err as Error).message); setRows(null); }
    } finally {
      if (mine === latest.current) setLoading(false);
    }
  }, [onExpired]);

  useEffect(() => { void load(tab); }, [tab, load]);

  async function decided(item: AdminSubmission, result: AdminDecisionResult) {
    setReview(null);
    const released = result.released_jobs ?? 0;
    toast(result.unchanged ? `${item.full_name} was already ${BADGE[result.status].text.toLowerCase()}.`
      : result.status === "verified" ? `${item.full_name} approved — their portal is now unlocked.`
        : `${item.full_name}'s application was rejected.${released ? ` ${released} job${released === 1 ? "" : "s"} they were working on went back to the job board.` : ""}`, result.unchanged ? "info" : "success");
    await load(tab);   // refresh the list so the decided application moves to its new tab
  }

  // Search runs on the loaded list (name, e-mail, credential, type, phone, city): instant, no extra requests
  const needle = query.trim().toLowerCase();
  const shown = rows && needle
    ? rows.filter((r) => [r.account_name, r.full_name, r.account_email, r.credential_no, r.credential_body, r.provider_label, r.phone, r.city].join(" ").toLowerCase().includes(needle))
    : rows;

  return (
    <>
      <header className="admin-bar">
        <div className="admin-inner">
          <div className="row" style={{ gap: "1rem" }}><Logo light onClick={onHome} /><span className="role-chip" style={{ background: "rgba(255,255,255,.14)", color: "#fff" }}>Admin</span></div>
          <div className="row">
            <ThemeToggle className="on-dark" />
            <button className="btn btn-line-light btn-sm" onClick={onHome} aria-label="Back to home"><Icon name="home" size={16} /> <span className="hide-sm">Back to home</span><span className="show-sm">Home</span></button>
            {view === "kyc" && <button className="btn btn-line-light btn-sm" onClick={() => void load(tab)} disabled={loading} aria-label="Refresh applications"><Icon name="refresh" size={16} /> <span className="hide-sm">Refresh</span></button>}
            <button className="btn btn-line-light btn-sm" onClick={onSignOut}><Icon name="logout" size={16} /> Sign out</button>
          </div>
        </div>
      </header>

      <main className="admin-page">
        <div className="sub-tabs admin-views" role="tablist" aria-label="Admin sections">
          <button role="tab" aria-selected={view === "kyc"} className={view === "kyc" ? "active" : ""} onClick={() => setView("kyc")}>Verification{counts ? <span className="badge b-muted" style={{ marginLeft: ".5rem" }}>{counts.pending} pending</span> : null}</button>
          <button role="tab" aria-selected={view === "logs"} className={view === "logs" ? "active" : ""} onClick={() => setView("logs")}>Logs</button>
        </div>

        {view === "logs" ? (
          <>
            <div style={{ marginBottom: "1.2rem" }}>
              <h1 style={{ fontSize: "1.9rem", marginBottom: ".2rem" }}>Activity logs</h1>
              <p className="muted small" style={{ margin: 0 }}>API requests, errors, translation and token usage, payments and system health. No passwords, card details or document text are ever logged.</p>
            </div>
            <AdminLogs onExpired={onExpired} />
          </>
        ) : (<>
        <div style={{ marginBottom: "1.2rem" }}>
          <h1 style={{ fontSize: "1.9rem", marginBottom: ".2rem" }}>Verification applications</h1>
          <p className="muted small" style={{ margin: 0 }}>Review the KYC submitted by translators and advocates. Approving unlocks their portal; rejecting tells them what to fix.</p>
        </div>

        <div className="sub-tabs" role="tablist">
          {TABS.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? "active" : ""} onClick={() => setTab(t.id)}>
              {t.label}{counts ? <span className="badge b-muted" style={{ marginLeft: ".5rem" }}>{counts[t.id]}</span> : null}
            </button>
          ))}
        </div>

        <div className="card">
          {rows && rows.length > 0 && (
            <div className="admin-toolbar">
              <label className="admin-search"><Icon name="search" size={17} />
                <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search name, email or registration number" aria-label="Search applications" autoComplete="off" /></label>
              {needle && <span className="tiny muted" aria-live="polite">{shown?.length ?? 0} of {rows.length}</span>}
            </div>
          )}
          {loading && rows === null ? <div className="center muted" style={{ padding: "3rem" }}><Spinner /> <span style={{ marginLeft: ".5rem" }}>Loading applications…</span></div>
            : error ? (
              <div className="card-pad"><div className="alert alert-error" role="alert">{error}</div><button className="btn btn-primary" style={{ marginTop: "1rem" }} onClick={() => void load(tab)}>Try again</button></div>
            ) : rows && rows.length === 0 ? <Empty title={tab === "pending" ? "All caught up" : "Nothing here"}>{EMPTY[tab]}</Empty>
            : shown && shown.length === 0 ? <Empty title="No matches">Nothing in this list matches “{query.trim()}”. <button className="link-btn" onClick={() => setQuery("")}>Clear search</button></Empty>
            : shown && (
              <div className="table-wrap" style={{ opacity: loading ? .55 : 1 }}>
                <table className="table admin-table">
                  <thead><tr><th>Applicant</th><th>Account type</th><th>Credential</th><th>Status</th><th>{tab === "pending" ? "Submitted" : "Decided"}</th><th style={{ textAlign: "right" }}>Actions</th></tr></thead>
                  <tbody>{shown.map((r) => {
                    const failed = r.checks.filter((c) => !c.passed).length;
                    const when = tab === "pending" ? r.submitted_at : r.decided_at ?? r.submitted_at;
                    const age = timeAgo(when);
                    const ageLabel = tab === "pending" && age !== "just now" ? `waiting ${age.replace(" ago", "")}` : age;
                    return (
                      <tr key={r.user_id}>
                        <td><strong>{r.account_name ?? r.full_name}</strong><div className="tiny muted">{r.account_email ?? "—"}</div></td>
                        <td data-label="Account type"><span className="badge b-info">{r.provider_label}</span></td>
                        <td data-label="Credential">{r.credential_body ?? "—"}<div className="tiny muted mono">{r.credential_no ?? ""}</div></td>
                        <td data-label="Status">
                          <span className={`badge ${BADGE[r.status].cls}`}>{BADGE[r.status].text}</span>
                          {failed > 0 ? <div className="check-flag warn"><Icon name="alert" size={13} /> {failed} {failed === 1 ? "check needs" : "checks need"} attention</div>
                            : <div className="check-flag ok"><Icon name="check" size={13} /> All checks passed</div>}
                        </td>
                        <td data-label={tab === "pending" ? "Submitted" : "Decided"} className="small"><div className="nowrap">{fmtDateTime(when)}</div><div className="tiny muted">{ageLabel}</div></td>
                        <td>
                          <div className="admin-actions">
                            <button className="btn btn-outline btn-sm" onClick={() => setReview({ item: r, mode: "view" })}><Icon name="eye" size={15} /> Review</button>
                            {r.status !== "verified" && <button className="btn btn-primary btn-sm" onClick={() => setReview({ item: r, mode: "approve" })}>Approve</button>}
                            {r.status !== "rejected" && <button className="btn btn-outline btn-sm danger" onClick={() => setReview({ item: r, mode: "reject" })}>{r.status === "verified" ? "Revoke" : "Reject"}</button>}
                          </div>
                        </td>
                      </tr>);
                  })}
                  </tbody>
                </table>
              </div>)}
        </div>
        </>)}
      </main>

      {review && <ReviewModal key={review.item.user_id} item={review.item} initialMode={review.mode} onClose={() => setReview(null)} onDecided={decided} onExpired={onExpired} />}
    </>
  );
}

function ReviewModal({ item, initialMode, onClose, onDecided, onExpired }: {
  item: AdminSubmission; initialMode: Mode; onClose: () => void; onDecided: (item: AdminSubmission, r: AdminDecisionResult) => Promise<void>; onExpired: (m: string) => void;
}) {
  const toast = useToast();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const failed = item.checks.filter((c) => !c.passed);
  const revoking = item.status === "verified";
  const reasonOk = reason.trim().length >= MIN_REASON;

  async function submit(decision: "verified" | "rejected") {
    setBusy(true); setError("");
    try {
      const result = await adminApi<AdminDecisionResult>(`/admin/kyc/${item.user_id}/decision`, {
        method: "POST", body: JSON.stringify({ decision, note: decision === "rejected" ? reason.trim() : note.trim() }),
      });
      await onDecided(item, result);
    } catch (err) {
      if (err instanceof AdminAuthError) onExpired(err.message); else { setError((err as Error).message); setBusy(false); }
    }
  }

  async function open(which: "id" | "credential") {
    try { await openAdminDocument(`/admin/kyc/${item.user_id}/document/${which}`); }
    catch (err) { if (err instanceof AdminAuthError) onExpired(err.message); else toast((err as Error).message, "error"); }
  }

  const title = mode === "approve" ? `Approve ${item.full_name}?` : mode === "reject" ? `${revoking ? "Revoke" : "Reject"} ${item.full_name}?` : "Application details";
  const footer = mode === "view" ? (
    <>
      <button className="btn btn-outline" onClick={onClose}>Close</button>
      {item.status !== "rejected" && <button className="btn btn-outline danger" onClick={() => setMode("reject")}>{revoking ? "Revoke" : "Reject"}</button>}
      {item.status !== "verified" && <button className="btn btn-primary" onClick={() => setMode("approve")}>Approve</button>}
    </>
  ) : mode === "approve" ? (
    <><button className="btn btn-outline" onClick={() => setMode("view")} disabled={busy}>Back</button>
      <button className="btn btn-primary" disabled={busy} onClick={() => void submit("verified")}>{busy ? <><Spinner /> Approving…</> : "Confirm approval"}</button></>
  ) : (
    <><button className="btn btn-outline" onClick={() => setMode("view")} disabled={busy}>Back</button>
      <button className="btn btn-danger" disabled={busy || !reasonOk} onClick={() => void submit("rejected")}>{busy ? <><Spinner /> Saving…</> : revoking ? "Revoke approval" : "Reject application"}</button></>
  );

  return (
    <Modal title={title} wide onClose={busy ? () => undefined : onClose} footer={footer}>
      {error && <div className="alert alert-error" role="alert" style={{ marginBottom: "1rem" }}>{error}</div>}

      {mode === "approve" && (
        <>
          <p className="muted">This marks <strong>{item.account_email}</strong> as a verified {item.provider_label} and unlocks their portal.</p>
          {failed.length > 0 && <div className="alert alert-warn small" style={{ marginBottom: "1rem" }}><strong>Some automated checks need your attention:</strong><ul style={{ margin: ".4rem 0 0", paddingLeft: "1.2rem" }}>{failed.map((c) => <li key={c.name}>{c.name}: {c.detail}</li>)}</ul></div>}
          <div className="field"><label>Note for the applicant (optional)</label><input type="text" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></div>
        </>
      )}
      {mode === "reject" && (
        <>
          <p className="muted">{revoking ? "This removes access: they'll be locked out of their portal until they are approved again, and any job they are working on goes back to the job board for another professional." : "The applicant will see your reason and can correct their details and submit again."}</p>
          <div className="field"><label htmlFor="reject-reason">Reason (required, at least {MIN_REASON} characters)</label>
            <textarea id="reject-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. The ID scan is blurry — please upload a clear copy." /></div>
        </>
      )}

      {mode === "view" && (
        <>
          <div className="row" style={{ marginBottom: "1rem", justifyContent: "space-between" }}>
            <span className="badge b-info">{item.provider_label}</span><span className={`badge ${BADGE[item.status].cls}`}>{BADGE[item.status].text}</span>
          </div>
          {failed.length > 0 && <div className="alert alert-warn small" style={{ marginBottom: "1rem" }}><Icon name="alert" size={15} /> {failed.length} automated {failed.length === 1 ? "check needs" : "checks need"} your attention — see <em>Automated checks</em> below.</div>}
          <dl className="admin-detail">
            {([["Account name", item.account_name], ["Account email", item.account_email], ["Role", item.role], ["Legal name", item.full_name], ["Mobile", item.phone], ["City", item.city], ["Country", item.country_name],
              ["Credential body", item.credential_body], ["Credential number", item.credential_no], [item.id_label ?? item.id_type.toUpperCase(), item.id_masked],
              ["Submitted", fmtDateTime(item.submitted_at)], ["Verification method", item.method], ...(item.decided_at ? [["Decided", fmtDateTime(item.decided_at)]] : [])] as [string, string | null | undefined][])
              .map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v || "—"}</dd></div>)}
          </dl>
          {item.reviewer_note && <div className="alert alert-info small" style={{ margin: "1rem 0" }}><strong>Reviewer note:</strong> {item.reviewer_note}</div>}
          <h3 style={{ fontSize: "1rem", margin: "1.2rem 0 .3rem" }}>Documents</h3>
          <div className="row" style={{ marginBottom: ".5rem" }}>
            <button className="btn btn-outline btn-sm" onClick={() => void open("id")}><Icon name="file" size={15} /> View ID proof</button>
            <button className="btn btn-outline btn-sm" onClick={() => void open("credential")}><Icon name="file" size={15} /> View credential document</button>
          </div>
          <p className="tiny muted" style={{ marginTop: 0 }}>Documents open in a new tab, are never cached, and are only served to a signed-in administrator.</p>
          <h3 style={{ fontSize: "1rem", margin: "1.2rem 0 .3rem" }}>Automated checks</h3>
          <ul className="check-list">{item.checks.map((c) => <li key={c.name}><span className={`dot ${c.passed ? "ok" : "bad"}`}>{c.passed ? "✓" : "!"}</span><div><strong>{c.name}</strong><div className="small muted">{c.detail}</div></div></li>)}</ul>
          <p className="tiny muted">Automated checks validate format and consistency only; they can't prove someone is a practising professional. Verify the credential with the issuing body before approving.</p>
        </>
      )}
    </Modal>
  );
}
