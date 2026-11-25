import { DragEvent, useEffect, useMemo, useRef, useState } from "react";
import { api, uploadWithProgress } from "../../api";
import { Icon } from "../../icons";
import { AUTO_DETECT, buildLanguageLists } from "../../languages";
import { LanguageSuggestions, Pricing, Urgency } from "../../types";
import { LanguagePicker } from "../LanguagePicker";
import { UrgencySelect } from "../UrgencySelect";
import { Spinner, fmtBytes, money, perPage, useToast } from "../../ui";

const MAX_BYTES = 2 * 1024 ** 3; // 2 GB
const ACCEPT = [".pdf", ".docx", ".txt"];

export default function Translate({ pricing, onUploaded }: { pricing: Pricing | null; onUploaded: () => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState(AUTO_DETECT);
  const [target, setTarget] = useState("English");
  const [urgency, setUrgency] = useState<Urgency>("normal");
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [sugg, setSugg] = useState<LanguageSuggestions | null>(null);   // what customers translate most + this person's recent languages

  useEffect(() => { api<LanguageSuggestions>("/languages/suggestions").then(setSugg).catch(() => undefined); }, []);   // (without it the built-in popular list is used)
  const targetLists = useMemo(() => buildLanguageLists({ usage: sugg?.popular_target, recent: sugg?.recent_target, basis: sugg?.basis }), [sugg]);
  const sourceLists = useMemo(() => buildLanguageLists({ usage: sugg?.popular_source, recent: sugg?.recent_source, basis: sugg?.basis }), [sugg]);
  const canSwap = source !== AUTO_DETECT;

  function choose(f?: File) {
    if (!f) return;
    const ext = "." + (f.name.split(".").pop() ?? "").toLowerCase();
    if (!ACCEPT.includes(ext)) return toast(ext === ".doc" ? "Old .doc files aren't supported — save it as .docx and try again." : "Please upload a PDF, Word (.docx) or TXT file.", "error");
    if (f.size === 0) return toast("That file is empty.", "error");
    if (f.size > MAX_BYTES) return toast("That file is larger than the 2 GB limit.", "error");
    setFile(f);
  }
  function drop(e: DragEvent) { e.preventDefault(); setDrag(false); choose(e.dataTransfer.files[0]); }

  async function submit() {
    if (!file) return toast("Choose a document first.", "error");
    if (source !== AUTO_DETECT && source === target) return toast("The source and target languages are the same.", "error");
    const form = new FormData();
    form.append("document", file); form.append("target_language", target); form.append("source_language", source); form.append("urgency", urgency);
    setProgress(0);
    try {
      await uploadWithProgress("/customer/requests", form, setProgress);
      toast("Uploaded — translation has started.");
      setFile(null);
      onUploaded();
    } catch (err) {
      toast((err as Error).message, "error");
    } finally {
      setProgress(null);
    }
  }

  const busy = progress !== null;
  return (
    <div className="grid-2 cols-1_5-1" style={{ alignItems: "start" }}>
      <div className="card card-pad">
        <h2 className="card-title">New translation</h2>
        <p className="muted small">The whole document is translated and returned in the same format and layout.</p>
        <div className={`dropzone${drag ? " drag" : ""}${file ? " has-file" : ""}`} onClick={() => !busy && input.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)} onDrop={drop}
          role="button" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}>
          {file ? (
            <div className="file-chip"><Icon name="file" size={18} />{file.name} · {fmtBytes(file.size)}
              {!busy && <button className="x-btn" onClick={(e) => { e.stopPropagation(); setFile(null); if (input.current) input.current.value = ""; }} aria-label="Remove file">×</button>}</div>
          ) : (
            <><div className="dz-icon"><Icon name="upload" size={26} /></div><span className="big">Drop your document here, or click to browse</span><span className="small muted">PDF, Word (.docx) or TXT · up to 2 GB</span></>
          )}
        </div>
        <input ref={input} type="file" accept={ACCEPT.join(",")} style={{ display: "none" }} onChange={(e) => choose(e.target.files?.[0])} />
        {busy && <div className="progress" style={{ margin: ".9rem 0 0" }}><div style={{ width: `${progress}%` }} /></div>}
        <div className="field-row" style={{ marginTop: "1.2rem" }}>
          <div className="field"><label>Translate from</label><LanguagePicker label="Translate from" value={source} onChange={setSource} lists={sourceLists} auto disabled={busy} /></div>
          <div className="field"><label>Translate to</label><LanguagePicker label="Translate to" value={target} onChange={setTarget} lists={targetLists} disabled={busy} />
            {canSwap && <button type="button" className="link-btn swap-btn" disabled={busy} onClick={() => { setSource(target); setTarget(source); }}><Icon name="refresh" size={14} /> Swap languages</button>}</div>
        </div>
        <UrgencySelect value={urgency} onChange={setUrgency} pricing={pricing} service="ai" disabled={busy} />
        <button className="btn btn-primary btn-lg btn-block" onClick={submit} disabled={busy || !file}>
          {busy ? <><Spinner /> {progress! < 100 ? `Uploading… ${progress}%` : "Starting translation…"}</> : <>Translate document <Icon name="arrow" size={18} /></>}
        </button>
        {(file?.size ?? 0) > 200 * 1024 ** 2 && <div className="alert alert-info small" style={{ marginTop: "1rem" }}>Large files take longer to translate. You can leave this page — progress is saved in My translations.</div>}
      </div>
      <div className="stack">
        <div className="card card-pad">
          <h3 style={{ fontSize: "1.05rem" }}>Pricing</h3>
          <div className="sum-line"><span>AI translation</span><span className="mono">{money(perPage(pricing, "ai"))} / page</span></div>
          {pricing?.complexity?.map((c) => <div className="sum-line small" key={c.id}><span className="muted">{c.label} text <span className="tiny">· {c.blurb}</span></span><span className="mono">{money(Math.round(perPage(pricing, "ai") * c.multiplier_ai))}</span></div>)}
          <p className="small muted" style={{ margin: ".7rem 0 0" }}>The price follows how difficult your text is: plain text costs less, dense legal wording a little more. Urgent and Express add +50% / +100%. You'll see the exact page count and total once your document is translated. Pay only when you download. Payments are a demo — nothing is charged.</p>
        </div>
        <div className="card card-pad">
          <h3 style={{ fontSize: "1.05rem" }}>Good to know</h3>
          <ul className="ticks"><li>Scanned (image-only) PDFs and images aren't supported yet.</li><li>Password-protected PDFs must be unlocked first.</li><li>Every translation gets an honest accuracy estimate.</li></ul>
        </div>
      </div>
    </div>
  );
}
