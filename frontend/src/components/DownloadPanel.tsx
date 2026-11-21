import { useState } from "react";
import { Icon } from "../icons";
import type { CertType, Pricing, TranslationRequest, Urgency } from "../types";
import { CERT_TYPES, Modal, Spinner, money } from "../ui";
import { AccuracyBadge } from "./AccuracyBadge";
import { UrgencySelect } from "./UrgencySelect";

const ICON = { certified: "award", court_certified: "scale", advocate_translator: "pen" } as const;

/** Everything about a finished translation in one place: get the file, read it, or have it certified. */
export function DownloadPanel({ request, pricing, ordered, mustPay, busy, downloaded, onDownload, onViewText, onChoose, onClose }: {
  request: TranslationRequest; pricing: Pricing | null; ordered: Set<string>; mustPay: boolean; busy: boolean; downloaded: boolean;
  onDownload: () => void; onViewText: () => void; onChoose: (t: CertType, urgency: Urgency) => void; onClose: () => void;
}) {
  const pages = request.pages ?? 1;
  const ext = request.output_format ?? "docx";
  const [urgency, setUrgency] = useState<Urgency>("normal");
  const why = request.complexity, bd = request.price_breakdown;
  return (
    <Modal title="Your translation is ready" onClose={onClose} wide footer={<button className="btn btn-outline" onClick={onClose}>Close</button>}>
      <div className="spread" style={{ gap: "1rem", alignItems: "flex-start" }}>
        <div style={{ minWidth: 0 }}>
          <div className="req-name">{request.original_filename}</div>
          <div className="req-meta">{request.source_language ?? "Auto-detect"} → {request.target_language} · {pages} page{pages > 1 ? "s" : ""}</div>
        </div>
        {request.quality && <AccuracyBadge quality={request.quality} />}
      </div>

      <div className="row" style={{ margin: "1.1rem 0 .4rem" }}>
        <button className="btn btn-primary btn-lg" disabled={busy} onClick={onDownload}>
          {busy ? <Spinner /> : <Icon name={mustPay ? "card" : "download"} size={18} />}
          {mustPay ? ` Pay ${money(request.price ?? 0, pricing?.symbol)} & download` : downloaded ? ` Download .${ext} again` : ` Download .${ext}`}
        </button>
        <button className="btn btn-outline btn-lg" onClick={onViewText}><Icon name="eye" size={18} /> View text</button>
      </div>
      {downloaded && <p className="small" style={{ color: "var(--success)", margin: ".2rem 0 0" }}>✓ Downloaded</p>}

      {why && bd && (
        <div className="price-why">
          <div className="row" style={{ gap: ".5rem" }}>
            <span className={`badge ${why.level === "complex" ? "b-warn" : why.level === "simple" ? "b-success" : "b-info"}`}>{why.level === "simple" ? "Simple text" : why.level === "complex" ? "Complex text" : "Standard text"}</span>
            <span className="small muted">
              {bd.complexity_multiplier < 1 ? "Easy to translate, so it costs less." : bd.complexity_multiplier > 1 ? "Dense legal wording needs more processing." : "A typical document."}
              {bd.urgency !== "normal" ? ` ${bd.urgency === "express" ? "Express" : "Urgent"} priority included.` : ""}
            </span>
          </div>
          <ul className="why-list">{why.factors.slice(0, 3).map((f) => <li key={f.key}><strong>{f.label}:</strong> {f.detail}</li>)}</ul>
          {request.tokens != null && <div className="tiny muted">{request.tokens.toLocaleString("en-IN")} AI tokens used</div>}
        </div>
      )}

      <h4 style={{ margin: "1.5rem 0 .2rem", fontFamily: "var(--serif)", fontSize: "1.15rem" }}>Need it certified?</h4>
      <p className="muted small" style={{ margin: "0 0 .6rem" }}>For court, government or official use, a verified professional can certify this translation.</p>
      <UrgencySelect value={urgency} onChange={setUrgency} pricing={pricing} />
      <div className="cert-options">
        {CERT_TYPES.map((t) => {
          const svc = pricing?.services.find((s) => s.id === t);
          const done = ordered.has(t);
          const q = request.quotes?.[t]?.[urgency];
          const delivery = q?.delivery ?? pricing?.delivery?.[t]?.[urgency];
          return (
            <div key={t} className={`cert-option${done ? " done" : ""}`}>
              <div className="row" style={{ flex: 1, flexWrap: "nowrap", gap: ".9rem" }}>
                <span className="dd-icon" style={{ background: "var(--gold-soft)", color: "var(--gold-ink)", flex: "none" }}><Icon name={ICON[t]} /></span>
                <div><strong>{svc?.label ?? t}</strong><span className="small muted">{svc?.blurb}</span>{delivery && <span className="chip-time"><Icon name="clock" size={12} /> {delivery}</span>}</div>
              </div>
              <div>
                <div className="p">{q ? money(q.total, pricing?.symbol) : svc ? money(svc.per_page * pages) : "—"}</div>
                <button className="btn btn-gold btn-sm btn-block" style={{ marginTop: ".4rem" }} disabled={done || !svc} onClick={() => onChoose(t, urgency)}>{done ? "Requested" : "Choose"}</button>
              </div>
            </div>
          );
        })}
      </div>
    </Modal>
  );
}
