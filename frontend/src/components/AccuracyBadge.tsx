import { useState } from "react";
import type { Quality } from "../types";
import { Modal } from "../ui";

const cls = (label: string) => `c-${label.toLowerCase()}`;

export function Ring({ score, label, size = 52 }: { score: number; label: string; size?: number }) {
  return (
    <span className={`ring ${cls(label)}`} style={{ ["--pct" as string]: score, ["--s" as string]: `${size}px` }} aria-hidden="true">
      <span>{score}</span>
    </span>
  );
}

// Shows an *estimated* quality score. Clicking opens the evidence behind the number, never just a bare percentage.
export function AccuracyBadge({ quality }: { quality: Quality }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="accuracy-btn" onClick={() => setOpen(true)} title="See how this estimate was calculated">
        <span className={`ring ${cls(quality.label)}`} style={{ ["--pct" as string]: quality.score }}><span>{quality.score}</span></span>
        <span>
          <strong style={{ display: "block", fontSize: ".86rem", color: "var(--navy-900)" }}>{quality.label} quality (est.)</strong>
          <span className="tiny muted">See breakdown</span>
        </span>
      </button>
      {open && (
        <Modal title="Estimated translation quality" onClose={() => setOpen(false)} wide
          footer={<button className="btn btn-primary" onClick={() => setOpen(false)}>Close</button>}>
          <div className="row" style={{ marginBottom: "1.1rem", gap: "1.2rem" }}>
            <Ring score={quality.score} label={quality.label} size={84} />
            <div>
              <div style={{ fontFamily: "var(--serif)", fontSize: "1.5rem", color: "var(--navy-900)" }}>{quality.label} — {quality.score}/100</div>
              <div className="small muted">An estimate from automated checks, not a guarantee.</div>
            </div>
          </div>
          {quality.checks.map((c) => (
            <div key={c.key} style={{ marginBottom: ".85rem" }}>
              <div className="bar-row" style={{ marginBottom: ".1rem" }}>
                <span style={{ fontWeight: 700 }}>{c.label}</span>
                <div className="progress"><div style={{ width: `${c.score ?? 0}%`, background: c.score === null ? "#ccc" : undefined }} /></div>
                <span className="mono">{c.score === null ? "n/a" : c.score}</span>
              </div>
              <div className="tiny muted">{c.detail}</div>
            </div>
          ))}
          {quality.notes.length > 0 && (
            <div className="alert alert-warn" style={{ margin: "1rem 0" }}>
              <strong>Things to check</strong>
              <ul style={{ margin: ".4rem 0 0", paddingLeft: "1.2rem" }}>{quality.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
            </div>
          )}
          <div className="alert alert-info small">{quality.disclaimer}</div>
        </Modal>
      )}
    </>
  );
}
