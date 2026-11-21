import type { CertType, Pricing, TranslationRequest } from "../types";
import { CERT_TYPES, Modal, money } from "../ui";
import { Icon } from "../icons";

const ICON = { certified: "award", court_certified: "scale", advocate_translator: "pen" } as const;

// Shown right after a translation is downloaded: offer a human-certified version of the same document.
export function CertPopup({ request, pricing, ordered, onChoose, onClose }: {
  request: TranslationRequest; pricing: Pricing | null; ordered: Set<string>; onChoose: (t: CertType) => void; onClose: () => void;
}) {
  const pages = request.pages ?? 1;
  return (
    <Modal title="Download complete — need it certified?" onClose={onClose} wide
      footer={<button className="btn btn-outline" onClick={onClose}>Not now</button>}>
      <p className="muted" style={{ marginBottom: ".4rem" }}>
        Your AI translation of <strong>{request.original_filename}</strong> has been downloaded. For official, court or government use, have a
        verified translator or advocate certify it. Choose a service for this {pages}-page document:
      </p>
      <div className="cert-options">
        {CERT_TYPES.map((t) => {
          const svc = pricing?.services.find((s) => s.id === t);
          const done = ordered.has(t);
          return (
            <div key={t} className={`cert-option${done ? " done" : ""}`}>
              <div className="row" style={{ flex: 1, flexWrap: "nowrap", gap: ".9rem" }}>
                <span className="dd-icon" style={{ background: "var(--gold-soft)", color: "var(--gold-ink)", flex: "none" }}><Icon name={ICON[t]} /></span>
                <div><strong>{svc?.label ?? t}</strong><span className="small muted">{svc?.blurb}</span></div>
              </div>
              <div>
                <div className="p">{svc ? money(svc.per_page * pages) : "—"}</div>
                <button className="btn btn-gold btn-sm btn-block" style={{ marginTop: ".4rem" }} disabled={done || !svc} onClick={() => onChoose(t)}>{done ? "Requested" : "Choose"}</button>
              </div>
            </div>
          );
        })}
      </div>
    </Modal>
  );
}
