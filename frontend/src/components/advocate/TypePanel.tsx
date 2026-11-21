import { useEffect, useState } from "react";
import { api } from "../../api";
import { Icon } from "../../icons";
import type { Job, ProviderType } from "../../types";

// The top of each user type's home page, written around what that kind of professional actually does.
export default function TypePanel({ kind, verified, tokens, goSection }: { kind: ProviderType; verified: boolean; tokens?: number; goSection: (id: string) => void }) {
  const [open, setOpen] = useState<number | null>(null);
  useEffect(() => {
    if (!verified) return;
    api<{ jobs: Job[] }>("/advocate/jobs?scope=open").then((d) => setOpen(d.jobs.length)).catch(() => setOpen(null));
  }, [verified]);
  const count = open === null ? "–" : open;

  if (kind === "advocate_translator") {
    return (
      <div className="card card-pad" style={{ marginBottom: "1.4rem" }}>
        <div className="spread"><div><h3 style={{ fontSize: "1.15rem", margin: 0 }}>Your practice</h3><div className="small muted">Every kind of certification job, plus your legal-practice tools.</div></div>
          <button className="btn btn-primary" disabled={!verified} onClick={() => goSection("jobs")}><Icon name="briefcase" size={17} /> {count} open job{open === 1 ? "" : "s"}</button></div>
        <div className="tool-tiles">
          <button className="tool-tile" disabled={!verified} onClick={() => goSection("cases")}><Icon name="scale" size={22} /><strong>Case records</strong><span>Track cases and affix admissibility seals</span></button>
          <button className="tool-tile" disabled={!verified} onClick={() => goSection("leads")}><Icon name="users" size={22} /><strong>Lead network</strong><span>{tokens ?? 0} tokens to unlock client leads</span></button>
          <button className="tool-tile" disabled={!verified} onClick={() => goSection("drafts")}><Icon name="pen" size={22} /><strong>Drafting</strong><span>Draft notices, NDAs and statements</span></button>
        </div>
      </div>
    );
  }

  const court = kind === "court_certified";
  const steps = court
    ? [["Check the rules", "the court or authority's language and format requirements."], ["Apply your seal or stamp", "to the translation before you upload it."], ["Record the submission", "— name the court and case reference when you complete the job."]]
    : [["Compare", "the AI draft against the original document."], ["Correct and certify", "the translation, signing a certificate of accuracy."], ["Upload and get paid", "— your payout lands in your earnings ledger."]];
  return (
    <div className="type-panel">
      <div className="card card-pad">
        <h3 style={{ fontSize: "1.15rem", margin: 0 }}>{court ? "Court submission checklist" : "How a Certified job works"}</h3>
        <ol className="type-steps">{steps.map(([b, t]) => <li key={b}><span><strong>{b}</strong> {t}</span></li>)}</ol>
      </div>
      <div className="card card-pad center" style={{ display: "flex", flexDirection: "column", justifyContent: "center", alignItems: "center" }}>
        <div className="small muted" style={{ textTransform: "uppercase", letterSpacing: ".08em", fontWeight: 700 }}>Open {court ? "court" : "certified"} jobs</div>
        <div className="big-number">{count}</div>
        <button className="btn btn-primary" disabled={!verified} onClick={() => goSection("jobs")}>Browse jobs</button>
      </div>
    </div>
  );
}
