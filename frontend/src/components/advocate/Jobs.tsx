import { useCallback, useEffect, useState } from "react";
import { api, downloadFile, post, uploadWithProgress } from "../../api";
import { Icon } from "../../icons";
import type { CertType, Job, ProviderType, Workload } from "../../types";
import { Empty, Spinner, fmtDateTime, money, useToast } from "../../ui";

const TYPE_LABEL: Record<CertType, string> = { certified: "Certified", court_certified: "Court Certified", advocate_translator: "Advocate Translator" };

const HINT: Record<ProviderType, string> = {
  certified: "Certified jobs: review the AI draft against the original and issue a signed certificate of accuracy.",
  court_certified: "Court Certified jobs: you'll record the court or authority and case reference when you complete a job.",
  advocate_translator: "As an Advocate Translator you can take every kind of job and attest it as an enrolled advocate.",
};

export default function Jobs({ kind }: { kind: ProviderType }) {
  const toast = useToast();
  const [tab, setTab] = useState<"open" | "mine">("open");
  const [type, setType] = useState<"" | CertType>("");
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [eligible, setEligible] = useState<CertType[]>([]);   // the job types this account type may take (decided by the server)
  const [busy, setBusy] = useState<string | null>(null);
  const [load_, setWorkload] = useState<Workload | null>(null);   // how many jobs you hold, the limit, and the availability switch
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = window.setInterval(() => setNow(Date.now()), 30000); return () => window.clearInterval(t); }, []);

  const load = useCallback(async () => {
    try {
      const d = await api<{ jobs: Job[]; eligible: CertType[]; workload?: Workload }>(`/advocate/jobs?scope=${tab}${tab === "open" && type ? `&type=${type}` : ""}`);
      setJobs(d.jobs); setEligible(d.eligible); if (d.workload) setWorkload(d.workload);
    }
    catch (err) { toast((err as Error).message, "error"); setJobs((j) => j ?? []); }
  }, [tab, type, toast]);
  useEffect(() => { setJobs(null); void load(); }, [load]);

  async function accept(id: string) {
    setBusy(id);
    try { toast((await post<{ message: string }>(`/advocate/jobs/${id}/accept`)).message); setTab("mine"); }
    catch (err) { toast((err as Error).message, "error"); void load(); }   // e.g. someone else took it first
    finally { setBusy(null); }
  }

  async function decline(id: string) {
    setBusy(id);
    try { toast((await post<{ message: string }>(`/advocate/jobs/${id}/decline`, {})).message); void load(); }
    catch (err) { toast((err as Error).message, "error"); void load(); }
    finally { setBusy(null); }
  }
  async function setAvailable(available: boolean) {
    try { await post(`/advocate/availability`, { available }); toast(available ? "You're available for new jobs." : "You're unavailable — new jobs won't be offered to you."); void load(); }
    catch (err) { toast((err as Error).message, "error"); }
  }

  return (
    <>
      {load_ && (
        <div className="card card-pad workload-bar">
          <div><strong>{load_.offered + load_.in_progress} of {load_.limit}</strong> job slots in use <span className="muted small">· {load_.offered} offered to you, {load_.in_progress} in progress</span>
            <div className="meter" role="img" aria-label={`${load_.offered + load_.in_progress} of ${load_.limit} slots used`}><span style={{ width: `${Math.min(100, ((load_.offered + load_.in_progress) / load_.limit) * 100)}%` }} /></div></div>
          <label className="switch-row"><input type="checkbox" role="switch" checked={load_.available} onChange={(e) => void setAvailable(e.target.checked)} /><span>{load_.available ? "Available for new jobs" : "Unavailable"}</span></label>
        </div>
      )}
      <div className="spread">
        <div className="sub-tabs" style={{ marginBottom: ".5rem", flex: 1 }}>
          <button className={tab === "open" ? "active" : ""} onClick={() => setTab("open")}>Open jobs</button>
          <button className={tab === "mine" ? "active" : ""} onClick={() => setTab("mine")}>My jobs</button>
        </div>
        {tab === "open" && eligible.length > 1 && (
          <div className="field" style={{ margin: 0, minWidth: 230 }}>
            <select value={type} onChange={(e) => setType(e.target.value as "" | CertType)} aria-label="Filter by certification type">
              <option value="">All my job types</option>{eligible.map((t) => <option key={t} value={t}>{TYPE_LABEL[t]}</option>)}</select>
          </div>
        )}
        {tab === "open" && eligible.length === 1 && <span className="badge b-gold">Showing {TYPE_LABEL[eligible[0]]} jobs</span>}
      </div>
      <p className="small muted" style={{ margin: ".4rem 0 0" }}>{HINT[kind]}</p>
      <div style={{ marginTop: "1rem" }}>
        {jobs === null ? <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>
          : jobs.length === 0 ? <div className="card"><Empty title={tab === "open" ? "No open jobs right now" : "You haven't accepted any jobs yet"}>{tab === "open" ? "New certification requests from customers appear here." : "Accept a job from the Open jobs tab, or wait for one to be offered to you."}</Empty></div>
          : jobs.map((j) => tab === "open" || j.status === "assigned" ? (
            <div className="card job" key={j.id}>
              <div>
                <div className="row" style={{ gap: ".5rem" }}>{j.status === "assigned" && <span className="badge b-info">Offered to you</span>}<span className="badge b-gold">{j.label}</span>{j.ref && <span className="small muted mono">{j.ref}</span>}{j.urgency && j.urgency !== "normal" && <span className={`badge ${j.urgency === "express" ? "b-danger" : "b-warn"}`}>{j.urgency === "express" ? "Express" : "Urgent"}</span>}<span className="small muted">{j.due_at ? `Due ${fmtDateTime(j.due_at)}` : fmtDateTime(j.created_at)}</span></div>
                <div style={{ margin: ".55rem 0 .2rem", fontWeight: 700, color: "var(--navy-900)" }}>{j.source_language ?? "Auto"} → {j.target_language} · {j.pages} page{j.pages > 1 ? "s" : ""}</div>
                <div className="small muted">{j.accuracy != null ? `AI draft quality (est.): ${j.accuracy}/100` : "No AI quality estimate"} · document name shown after you accept</div>
              </div>
              <div className="payout"><b>{money(j.payout)}</b><span>Your payout</span><button className="btn btn-primary btn-sm btn-block" style={{ marginTop: ".6rem" }} disabled={busy === j.id} onClick={() => void accept(j.id)}>{busy === j.id ? <Spinner /> : "Accept job"}</button>
                {j.status === "assigned" && <><button className="btn btn-outline btn-sm btn-block" style={{ marginTop: ".4rem" }} disabled={busy === j.id} onClick={() => void decline(j.id)}>Decline</button>
                  {j.offer_expires_at && <span className="tiny muted">{minutesLeft(j.offer_expires_at, now)}</span>}</>}</div>
            </div>
          ) : <MyJob key={j.id} job={j} onDone={load} />)}
      </div>
    </>
  );
}

/** "Respond within 24 min" / "Offer expired" for an offer's deadline. */
function minutesLeft(iso: string, now: number): string {
  const m = Math.ceil((new Date(iso).getTime() - now) / 60000);
  return m <= 0 ? "Offer is expiring…" : `Respond within ${m} min`;
}

// What a certifier must declare depends on the kind of job: a certificate of accuracy, a court submission record, or an attestation.
const FORM = {
  certified: {
    statementLabel: "Certificate of accuracy (shown to the customer)",
    statementDefault: "I certify that this is a true and accurate translation of the original document.",
    declaration: "I certify that this translation is a true and accurate rendering of the original document.",
  },
  court_certified: {
    statementLabel: "Notes for the court submission (optional)", statementDefault: "",
    declaration: "I confirm this translation meets the court's language and format requirements and carries my seal or stamp.",
  },
  advocate_translator: {
    statementLabel: "Attestation statement (shown to the customer)",
    statementDefault: "I personally translated this document and attest that it is complete and accurate.",
    declaration: "As an enrolled advocate I attest that I personally translated this document and that it is true and accurate.",
  },
} as const;

function MyJob({ job, onDone }: { job: Job; onDone: () => void }) {
  const toast = useToast();
  const cfg = FORM[job.type];
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState("");
  const [statement, setStatement] = useState<string>(cfg.statementDefault);
  const [court, setCourt] = useState("");
  const [caseRef, setCaseRef] = useState("");
  const [declared, setDeclared] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const dl = (what: "original" | "draft") => downloadFile(`/advocate/jobs/${job.id}/${what}`, what).catch((e) => toast((e as Error).message, "error"));

  async function complete() {
    if (!file) return toast("Choose your certified translation file (PDF or Word).", "error");
    if (job.type === "court_certified" && court.trim().length < 3) return toast("Enter the court or authority this translation is for.", "error");
    if (!declared) return toast("Please tick the declaration to confirm your certification.", "error");
    const form = new FormData();
    form.append("certified_file", file); form.append("notes", notes); form.append("declaration", "true");
    form.append("statement", statement); form.append("court_name", court); form.append("case_reference", caseRef);
    setProgress(0);
    try { toast((await uploadWithProgress<{ message: string }>(`/advocate/jobs/${job.id}/complete`, form, setProgress)).message); onDone(); }
    catch (err) { toast((err as Error).message, "error"); }
    finally { setProgress(null); }
  }

  const done = job.status === "completed";
  const c = job.completion;
  return (
    <div className="card req">
      <div className="req-top">
        <div>
          <div className="req-name">{job.label} — {job.original_filename}</div>
          <div className="req-meta">{job.source_language ?? "Auto"} → {job.target_language} · {job.pages} page(s) · {job.customer_ref}</div>
          <div className="row" style={{ marginTop: ".5rem" }}><span className={`badge ${done ? "b-success" : "b-info"}`}>{done ? "Completed" : "In progress"}</span>{job.accuracy != null && <span className="badge b-muted">AI draft est. {job.accuracy}/100</span>}</div>
        </div>
        <div className="payout"><b>{money(job.payout)}</b><span>{done ? "Earned" : "Payout on completion"}</span></div>
      </div>
      {done ? (
        <div className="small muted" style={{ marginTop: ".9rem" }}>
          {c?.court_name && <div>Submitted to: <strong>{c.court_name}</strong>{c.case_reference ? ` · ${c.case_reference}` : ""}</div>}
          {c?.statement && <div>Statement: {c.statement}</div>}{job.notes && <div>Note: {job.notes}</div>}
        </div>
      ) : (
        <>
          <div className="req-actions">
            <button className="btn btn-outline btn-sm" onClick={() => void dl("original")}><Icon name="download" size={15} /> Original document</button>
            <button className="btn btn-outline btn-sm" onClick={() => void dl("draft")}><Icon name="download" size={15} /> AI draft translation</button>
          </div>
          <div style={{ marginTop: "1rem", paddingTop: "1rem", borderTop: "1px dashed var(--line)" }}>
            <div className="field"><label>Your certified translation (PDF or Word)</label><input type="file" accept=".pdf,.docx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
            {job.type === "court_certified" && (
              <div className="field-row">
                <div className="field"><label>Court / authority</label><input type="text" value={court} onChange={(e) => setCourt(e.target.value)} placeholder="e.g. Delhi High Court" /></div>
                <div className="field"><label>Case reference (optional)</label><input type="text" value={caseRef} onChange={(e) => setCaseRef(e.target.value)} placeholder="e.g. CS/123/2026" /></div>
              </div>
            )}
            <div className="field"><label>{cfg.statementLabel}</label><textarea rows={2} maxLength={1500} value={statement} onChange={(e) => setStatement(e.target.value)} /></div>
            <div className="field"><label>Private note to the customer (optional)</label><input type="text" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="e.g. Seal affixed on page 3." /></div>
            <label className="decl"><input type="checkbox" checked={declared} onChange={(e) => setDeclared(e.target.checked)} /><span>{cfg.declaration}</span></label>
            {progress !== null && <div className="progress" style={{ marginBottom: ".8rem" }}><div style={{ width: `${progress}%` }} /></div>}
            <button className="btn btn-primary" disabled={progress !== null || !file} onClick={() => void complete()}>{progress !== null ? <><Spinner /> Uploading…</> : <><Icon name="check" size={16} /> Complete &amp; get paid</>}</button>
          </div>
        </>
      )}
    </div>
  );
}
