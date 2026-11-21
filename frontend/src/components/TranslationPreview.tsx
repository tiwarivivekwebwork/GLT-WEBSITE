import type { ClipboardEvent, DragEvent, MouseEvent } from "react";
import type { TextPreview } from "../types";
import { Icon } from "../icons";
import { Modal } from "../ui";

const stop = (e: ClipboardEvent | DragEvent | MouseEvent) => e.preventDefault();

/** A short sample of a finished translation. The server only ever sends this excerpt; the full translation is the paid file download.
 *  Selecting / copying / printing the sample is switched off as well — a deterrent only, which is why the real limit is on the server. */
export function TranslationPreview({ name, preview, canDownload, downloadLabel, onDownload, onClose }: {
  name: string; preview: TextPreview; canDownload: boolean; downloadLabel: string; onDownload: () => void; onClose: () => void;
}) {
  return (
    <Modal title={<>Preview <span className="badge b-gold" style={{ marginLeft: ".4rem", verticalAlign: "middle" }}>Sample only</span></>} wide onClose={onClose}
      footer={<><button className="btn btn-outline" onClick={onClose}>Close</button>{canDownload && <button className="btn btn-primary" onClick={onDownload}><Icon name="download" size={17} /> {downloadLabel}</button>}</>}>
      <div className="req-name" style={{ marginBottom: ".6rem" }}>{name}</div>
      <div className="preview-box" onCopy={stop} onCut={stop} onDragStart={stop} onContextMenu={stop} aria-label="Preview of the translation (read only)">
        <div className="preview-text" dir="auto">{preview.text || "(nothing to preview)"}</div>
        {preview.truncated && <div className="preview-fade" aria-hidden="true" />}
      </div>
      <div className="alert alert-info small" style={{ marginTop: "1rem" }}>
        <strong>{preview.truncated ? `Showing about ${preview.percent}% of the translation.` : "This is the whole translation."}</strong>{" "}
        {preview.notice} Use the preview to judge the quality; the full document keeps your original layout.
      </div>
    </Modal>
  );
}
