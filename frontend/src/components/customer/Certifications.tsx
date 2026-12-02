import { useCallback, useEffect, useState } from "react";
import { api, downloadFile } from "../../api";
import { Icon } from "../../icons";
import type { Certification } from "../../types";
import { CERT_BADGE, Empty, Spinner, fmtDateTime, money, useToast } from "../../ui";

export default function Certifications() {
  const toast = useToast();
  const [rows, setRows] = useState<Certification[] | null>(null);
  const load = useCallback(async () => {
    try { setRows((await api<{ certifications: Certification[] }>("/customer/certifications")).certifications); }
    catch (err) { toast((err as Error).message, "error"); setRows((x) => x ?? []); }
  }, [toast]);
  useEffect(() => { void load(); const t = window.setInterval(() => void load(), 10000); return () => window.clearInterval(t); }, [load]);

  if (rows === null) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  if (rows.length === 0) return <div className="card"><Empty title="No certification requests yet">After you download a translation you can order a Certified, Court Certified or Advocate Translator service.</Empty></div>;

  return (
    <>
      {rows.map((c) => {
        const b = CERT_BADGE[c.status];
        return (
          <div className="card req" key={c.id}>
            <div className="req-top">
              <div>
                <div className="req-name">{c.label} — {c.original_filename}</div>
                <div className="req-meta">{c.pages} page{c.pages > 1 ? "s" : ""} · into {c.target_language} · {money(c.amount)} · requested {fmtDateTime(c.created_at)}</div>
                {c.urgency && c.urgency !== "normal" && <span className="badge b-warn" style={{ marginRight: ".4rem" }}>{c.urgency === "express" ? "Express" : "Urgent"}</span>}
                {c.delivery && c.status !== "completed" && <span className="small muted"><Icon name="clock" size={12} /> {c.delivery}{c.due_at ? ` · due ${fmtDateTime(c.due_at)}` : ""}</span>}
                <div className="row" style={{ marginTop: ".5rem" }}>
                  <span className={`badge ${b.cls}`}>{b.text}</span>
                  {c.advocate_name && <span className="small muted">Advocate: <strong>{c.advocate_name}</strong></span>}
                </div>
              </div>
              {c.status === "completed" && c.has_file && (
                <button className="btn btn-primary" onClick={() => downloadFile(`/customer/certifications/${c.id}/file`, "certified-translation").catch((e) => toast((e as Error).message, "error"))}>
                  <Icon name="download" size={17} /> Download certified file
                </button>
              )}
            </div>
            {c.ref && <p className="tiny muted mono" style={{ margin: ".6rem 0 0" }}>Request ID {c.ref}</p>}
            {c.status === "open" && <p className="small muted" style={{ margin: ".8rem 0 0" }}>Your request is in the queue for verified professionals. It is offered to the next available translator in the order it arrived, and you'll be notified when one accepts it.</p>}
            {c.status === "assigned" && <p className="small muted" style={{ margin: ".8rem 0 0" }}>A verified professional has been offered your request and has been asked to accept it. If they don't respond in time, it moves on to the next translator automatically.</p>}
            {c.status === "completed" && c.completion && (
              <div className="alert alert-success small" style={{ marginTop: ".9rem" }}>
                <strong>Certified by {c.completion.certifier_name}</strong>{c.completion.credential_no ? ` · ${c.completion.credential_body ?? ""} ${c.completion.credential_no}` : ""}
                {c.completion.court_name && <div>For: {c.completion.court_name}{c.completion.case_reference ? ` · ${c.completion.case_reference}` : ""}</div>}
                {c.completion.statement && <div style={{ marginTop: ".3rem" }}>“{c.completion.statement}”</div>}
              </div>
            )}
            {c.status === "completed" && c.notes && <div className="alert alert-info small" style={{ marginTop: ".9rem" }}><strong>Note from your translator:</strong> {c.notes}</div>}
          </div>
        );
      })}
    </>
  );
}
