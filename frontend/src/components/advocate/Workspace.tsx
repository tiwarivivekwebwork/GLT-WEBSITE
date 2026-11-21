import { useCallback, useEffect, useState } from "react";
import { api, post } from "../../api";
import type { CaseRecord, Draft, Lead } from "../../types";
import { Empty, Spinner, fmtDateTime, useToast } from "../../ui";

export function Cases() {
  const toast = useToast();
  const [cases, setCases] = useState<CaseRecord[] | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setCases((await api<{ cases: CaseRecord[] }>("/advocate/cases")).cases); } catch (e) { toast((e as Error).message, "error"); setCases([]); } }, [toast]);
  useEffect(() => { void load(); }, [load]);
  async function add() {
    if (!name.trim()) return toast("Enter a case name.", "error");
    setBusy(true);
    try { await post("/advocate/cases", { case_name: name }); setName(""); await load(); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
  }
  async function seal(id: string) { try { toast((await post<{ message: string }>(`/advocate/cases/${id}/seal`)).message); await load(); } catch (e) { toast((e as Error).message, "error"); } }
  return (
    <>
      <div className="card card-pad" style={{ marginBottom: "1rem" }}>
        <div className="field"><label>New case name</label><input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. M/S Alpha vs Beta Corp" /></div>
        <button className="btn btn-primary" disabled={busy} onClick={add}>{busy ? <Spinner /> : "Add case record"}</button>
      </div>
      {cases === null ? <div className="center muted"><Spinner /></div> : cases.length === 0 ? <div className="card"><Empty title="No case records yet" /></div> : cases.map((c) => (
        <div className="card job" key={c.id} style={{ marginBottom: ".8rem" }}>
          <div><strong style={{ color: "var(--navy-900)" }}>{c.case_name}</strong><div className="small muted">{c.status.replace("_", " ")} · {fmtDateTime(c.created_at)}</div></div>
          {c.sealed ? <span className="badge b-success">Sealed</span> : <button className="btn btn-primary btn-sm" onClick={() => void seal(c.id)}>Affix admissibility seal</button>}
        </div>))}
    </>
  );
}

export function Leads() {
  const toast = useToast();
  const [leads, setLeads] = useState<Lead[] | null>(null);
  const [tokens, setTokens] = useState<number | null>(null);
  const load = useCallback(async () => {
    try { const d = await api<{ leads: Lead[]; tokens: number }>("/advocate/leads"); setLeads(d.leads); setTokens(d.tokens); }
    catch (e) { toast((e as Error).message, "error"); setLeads([]); }
  }, [toast]);
  useEffect(() => { void load(); }, [load]);
  async function unlock(id: string) { try { await post(`/advocate/leads/${id}/unlock`); await load(); } catch (e) { toast((e as Error).message, "error"); } }
  return (
    <>
      <div className="token-banner"><div><strong>Token balance</strong><div className="small muted">Spend tokens to unlock client contact details.</div></div><div className="token-count">{tokens ?? "–"} tokens</div></div>
      {leads === null ? <div className="center muted"><Spinner /></div> : leads.map((l) => (
        <div className="card job" key={l.id} style={{ marginBottom: ".8rem" }}>
          <div>
            <strong style={{ color: "var(--navy-900)" }}>Matter #{l.matter_ref}</strong><div className="small muted">{l.requirement}</div>
            {l.unlocked && <div className="contact-reveal"><strong>Client:</strong> {l.client_name}<br /><strong>Email:</strong> {l.email}<br /><strong>Phone:</strong> {l.phone}</div>}
          </div>
          {!l.unlocked && <button className="btn btn-primary btn-sm" onClick={() => void unlock(l.id)}>Unlock ({l.token_cost} token)</button>}
        </div>))}
    </>
  );
}

const INSTRUMENTS = ["Breach of Contract Demand Notice", "International Non-Disclosure Agreement", "Commercial Arbitration Statement"];
export function Drafts() {
  const toast = useToast();
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [instrument, setInstrument] = useState(INSTRUMENTS[0]);
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setDrafts((await api<{ drafts: Draft[] }>("/advocate/drafts")).drafts); } catch (e) { toast((e as Error).message, "error"); setDrafts([]); } }, [toast]);
  useEffect(() => { void load(); }, [load]);
  async function generate() {
    if (!context.trim()) return toast("Please provide the factual context.", "error");
    setBusy(true);
    try { await post("/advocate/drafts", { instrument_type: instrument, context }); toast("Draft saved."); setContext(""); await load(); } catch (e) { toast((e as Error).message, "error"); } finally { setBusy(false); }
  }
  return (
    <>
      <div className="card card-pad" style={{ marginBottom: "1rem" }}>
        <div className="field"><label>Instrument required</label><select value={instrument} onChange={(e) => setInstrument(e.target.value)}>{INSTRUMENTS.map((i) => <option key={i}>{i}</option>)}</select></div>
        <div className="field"><label>Core factual context</label><textarea rows={4} value={context} onChange={(e) => setContext(e.target.value)} placeholder="Briefly state transaction dates, breach terms, or specific claims…" /></div>
        <button className="btn btn-primary" disabled={busy} onClick={() => void generate()}>{busy ? <><Spinner /> Generating…</> : "Generate draft"}</button>
      </div>
      {drafts === null ? <div className="center muted"><Spinner /></div> : drafts.length === 0 ? <div className="card"><Empty title="No drafts yet" /></div> : drafts.map((d) => (
        <div className="card req" key={d.id}><strong style={{ color: "var(--navy-900)" }}>{d.instrument_type}</strong><div className="small muted">{fmtDateTime(d.created_at)}</div><div className="text-box" style={{ marginTop: ".7rem" }}>{d.generated_text}</div></div>))}
    </>
  );
}
