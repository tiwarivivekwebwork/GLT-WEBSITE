import { useCallback, useEffect, useState } from "react";
import { api, downloadFile } from "../../api";
import { Icon } from "../../icons";
import type { CertType, Certification, CheckoutResult, Pricing, TextPreview, TranslationRequest, Urgency } from "../../types";
import { Empty, STATUS_BADGE, Spinner, fmtBytes, fmtDateTime, money, perPage, useToast } from "../../ui";
import { AccuracyBadge } from "../AccuracyBadge";
import { DownloadPanel } from "../DownloadPanel";
import { Checkout } from "../Checkout";
import { TranslationPreview } from "../TranslationPreview";

type Pay = { req: TranslationRequest; cert?: CertType; urgency?: Urgency };

export default function History({ pricing, onChange, goCerts, compact, refreshKey }: { pricing: Pricing | null; onChange: () => void; goCerts: () => void; compact?: boolean; refreshKey?: number }) {
  const toast = useToast();
  const [rows, setRows] = useState<TranslationRequest[] | null>(null);
  const [certs, setCerts] = useState<Certification[]>([]);
  const [pay, setPay] = useState<Pay | null>(null);
  const [panelId, setPanelId] = useState<string | null>(null);      // the open "Your translation is ready" panel
  const [downloaded, setDownloaded] = useState<Set<string>>(new Set());
  const [text, setText] = useState<{ req: TranslationRequest; preview: TextPreview } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, c] = await Promise.all([api<{ requests: TranslationRequest[] }>("/customer/requests"), api<{ certifications: Certification[] }>("/customer/certifications")]);
      setRows(r.requests); setCerts(c.certifications);
    } catch (err) { toast((err as Error).message, "error"); setRows((x) => x ?? []); }
  }, [toast]);

  // reload in place when the portal says something changed (never remount: an open panel must survive a payment)
  useEffect(() => { void load(); }, [load, refreshKey]);
  // live progress: keep refreshing while anything is still being translated
  const working = rows?.some((r) => r.status === "processing");
  useEffect(() => {
    if (!working) return;
    const t = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(t);
  }, [working, load]);

  const ordered = (id: string) => new Set(certs.filter((c) => c.request_id === id && c.status !== "cancelled").map((c) => c.type));
  const mustPay = (r: TranslationRequest) => pricing?.payment_required !== false && r.payment_status !== "paid";

  async function download(r: TranslationRequest) {
    setBusyId(r.id);
    try {
      await downloadFile(`/customer/requests/${r.id}/translation`, `translated.${r.output_format ?? "docx"}`);
      setDownloaded((d) => new Set(d).add(r.id));
    } catch (err) { toast((err as Error).message, "error"); }
    finally { setBusyId(null); }
  }

  async function viewText(r: TranslationRequest) {
    try { setText({ req: r, preview: await api<TextPreview>(`/customer/requests/${r.id}/text`) }); }   // a short sample only, never the full text
    catch (err) { toast((err as Error).message, "error"); }
  }

  async function paid(p: Pay, res: CheckoutResult) {
    setPay(null);
    await load(); onChange();
    if (p.cert) { toast("Certification requested — verified professionals can now accept it."); setPanelId(null); goCerts(); }
    else { toast(res.message); void download(p.req); }
  }

  if (rows === null) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  const list = compact ? rows.slice(0, 5) : rows;
  const panelReq = panelId ? rows.find((r) => r.id === panelId) ?? null : null;
  if (rows.length === 0) return <div className="card"><Empty title="No translations yet">Upload your first document from <strong>New translation</strong>.</Empty></div>;

  return (
    <>
      {list.map((r) => {
        const sb = STATUS_BADGE[r.status];
        const chips = certs.filter((c) => c.request_id === r.id && c.status !== "cancelled");
        return (
          <div className="card req" key={r.id}>
            <div className="req-top">
              <div style={{ minWidth: 0 }}>
                <div className="req-name">{r.original_filename}</div>
                <div className="req-meta">{fmtBytes(r.file_size)}{r.pages ? ` · ${r.pages} page${r.pages > 1 ? "s" : ""}` : ""} · {fmtDateTime(r.created_at)}</div>
                <div className="row" style={{ marginTop: ".5rem", gap: ".5rem" }}>
                  <span className="pair">{r.source_language ?? "Auto-detect"} <Icon name="arrow" size={12} /> {r.target_language}</span>
                  <span className={`badge ${sb.cls}`}>{sb.text}</span>
                  {r.status === "completed" && r.payment_status === "paid" && <span className="badge b-muted">Paid</span>}
                  {chips.map((c) => <span key={c.id} className="badge b-gold">{c.label}</span>)}
                </div>
              </div>
              {r.quality && <AccuracyBadge quality={r.quality} />}
            </div>

            {r.status === "processing" && (
              <div style={{ marginTop: "1rem" }}>
                <div className="spread small muted" style={{ marginBottom: ".35rem" }}><span>{r.stage === "compressing" ? "Optimising your large PDF before translating…" : "Translating the full document…"}</span><span className="mono">{r.progress ?? 0}%</span></div>
                <div className={`progress${(r.progress ?? 0) === 0 ? " indeterminate" : ""}`}><div style={{ width: `${r.progress ?? 0}%` }} /></div>
              </div>
            )}
            {r.compression?.used && r.status !== "processing" && <div className="tiny muted" style={{ marginTop: ".6rem" }}>Large PDF optimised before translating: {fmtBytes(r.compression.original_bytes)} → {fmtBytes(r.compression.compressed_bytes)} ({r.compression.saved_percent}% smaller). Your original file is unchanged.</div>}
            {r.status === "failed" && <div className="alert alert-error small" style={{ marginTop: ".9rem" }}>{r.translation_error ?? "Something went wrong with this document."}</div>}
            {r.status === "not_configured" && <div className="alert alert-warn small" style={{ marginTop: ".9rem" }}>{r.translation_error}</div>}

            {r.status === "completed" && (
              <div className="req-actions">
                <button className="btn btn-primary" onClick={() => setPanelId(r.id)}><Icon name="download" size={17} /> Download</button>
              </div>
            )}
          </div>
        );
      })}

      {panelReq && <DownloadPanel request={panelReq} pricing={pricing} ordered={ordered(panelReq.id)} mustPay={mustPay(panelReq)} busy={busyId === panelReq.id} downloaded={downloaded.has(panelReq.id)}
        onDownload={() => (mustPay(panelReq) ? setPay({ req: panelReq }) : void download(panelReq))} onViewText={() => void viewText(panelReq)}
        onChoose={(t, u) => setPay({ req: panelReq, cert: t, urgency: u })} onClose={() => setPanelId(null)} />}
      {pay && (() => {
        const q = pay.cert ? pay.req.quotes?.[pay.cert]?.[pay.urgency ?? "normal"] : pay.req.price_breakdown;
        const name = pay.cert ? pricing?.services.find((s) => s.id === pay.cert)?.label : "AI translation";
        const each = q?.per_page ?? perPage(pricing, pay.cert ?? "ai");
        const speed = pay.urgency && pay.urgency !== "normal" ? ` · ${pricing?.urgency?.find((u) => u.id === pay.urgency)?.label ?? pay.urgency}` : "";
        return (
          <Checkout kind={pay.cert ? "certification" : "translation"} requestId={pay.req.id} certType={pay.cert} urgency={pay.urgency} delivery={pay.cert ? q?.delivery : undefined}
            title={pay.cert ? pricing?.services.find((s) => s.id === pay.cert)?.label ?? "Certification" : "Pay to download"}
            lines={[{ label: `${name}${speed} · ${pay.req.pages ?? 1} page(s) × ${money(each)}`, amount: q?.total ?? each * (pay.req.pages ?? 1) }]}
            onClose={() => setPay(null)} onPaid={(res) => void paid(pay, res)} />
        );
      })()}
      {text && <TranslationPreview name={text.req.original_filename} preview={text.preview} canDownload
        downloadLabel={mustPay(text.req) ? `Pay ${money(text.req.price ?? 0, pricing?.symbol)} & download` : "Download full translation"}
        onDownload={() => { const r = text.req; setText(null); if (mustPay(r)) setPay({ req: r }); else void download(r); }} onClose={() => setText(null)} />}
    </>
  );
}
