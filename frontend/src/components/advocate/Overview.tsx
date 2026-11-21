import { useEffect, useState } from "react";
import { api } from "../../api";
import type { Earnings, ProviderType } from "../../types";
import { Empty, Spinner, fmtDateTime, money, useToast } from "../../ui";
import TypePanel from "./TypePanel";

export default function Overview({ kind, verified, tokens, goSection }: { kind: ProviderType; verified: boolean; tokens?: number; goSection: (id: string) => void }) {
  const toast = useToast();
  const [e, setE] = useState<Earnings | null>(null);
  useEffect(() => { api<Earnings>("/advocate/earnings").then(setE).catch((err) => toast((err as Error).message, "error")); }, [toast]);
  if (!e) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  const max = Math.max(1, ...e.series.map((s) => s.amount));
  const sym = e.symbol;
  return (
    <>
      <TypePanel kind={kind} verified={verified} tokens={tokens} goSection={goSection} />
      <div className="grid-4" style={{ marginBottom: "1.4rem" }}>
        <div className="card stat accent"><div className="l">Total earned</div><div className="v">{money(e.total, sym)}</div><div className="s">You keep {Math.round(e.share * 100)}% of each fee</div></div>
        <div className="card stat"><div className="l">This month</div><div className="v">{money(e.this_month, sym)}</div></div>
        <div className="card stat"><div className="l">Jobs completed</div><div className="v">{e.jobs_completed}</div></div>
        <div className="card stat"><div className="l">In progress</div><div className="v">{money(e.in_progress_value, sym)}</div><div className="s">{e.in_progress_jobs} job(s) pending completion</div></div>
      </div>

      <div className="grid-2 cols-1-1_4" style={{ alignItems: "start", marginBottom: "1.4rem" }}>
        <div className="card card-pad">
          <h3 style={{ fontSize: "1.1rem" }}>Earnings by month</h3>
          <div className="bars">{e.series.map((s) => (
            <div className="bar-col" key={s.month}><b>{s.amount ? money(s.amount, sym) : ""}</b><div className="b" style={{ height: `${Math.max(3, (s.amount / max) * 100)}%`, opacity: s.amount ? 1 : .25 }} />{s.label}</div>))}</div>
        </div>
        <div className="card card-pad">
          <h3 style={{ fontSize: "1.1rem" }}>{verified ? "Get paid for certifying" : "Start earning"}</h3>
          <p className="muted small">{verified ? "Open the job board, accept a certification job, upload your certified version and the payout lands in your ledger instantly." : "Complete KYC verification to unlock the job board and start earning."}</p>
          <button className="btn btn-primary" onClick={() => goSection(verified ? "jobs" : "verification")}>{verified ? "Browse open jobs" : "Complete verification"}</button>
        </div>
      </div>

      <div className="card">
        <div className="card-pad" style={{ paddingBottom: 0 }}><h3 style={{ fontSize: "1.1rem", margin: 0 }}>Earnings &amp; job history</h3></div>
        {e.ledger.length === 0 ? <Empty title="No completed jobs yet">Your completed certification jobs and payouts will appear here.</Empty> : (
          <div className="table-wrap"><table className="table stack-sm">
            <thead><tr><th>Completed</th><th>Service</th><th style={{ textAlign: "right" }}>Fee paid</th><th style={{ textAlign: "right" }}>Platform</th><th style={{ textAlign: "right" }}>Your payout</th></tr></thead>
            <tbody>{e.ledger.map((r) => (
              <tr key={r.id}><td data-label="Completed">{fmtDateTime(r.created_at)}</td><td data-label="Service"><strong>{r.label}</strong></td><td data-label="Fee paid" className="mono" style={{ textAlign: "right" }}>{money(r.gross, sym)}</td>
                <td data-label="Platform" className="mono muted" style={{ textAlign: "right" }}>−{money(r.fee, sym)}</td><td data-label="Your payout" className="mono" style={{ textAlign: "right", fontWeight: 800, color: "var(--accent)" }}>{money(r.amount, sym)}</td></tr>))}</tbody>
          </table></div>)}
      </div>
    </>
  );
}
