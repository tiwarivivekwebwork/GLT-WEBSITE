import { ReactNode, createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import type { CertType, Pricing, RequestStatus } from "./types";
import { api } from "./api";

// ---------- formatters ----------
export const money = (n: number, symbol = "₹") => `${symbol}${Math.round(n).toLocaleString("en-IN")}`;
export const fmtDate = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
export const fmtDateTime = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
/** "just now", "5 min ago", "3 h ago", "2 d ago" — for how long an application has been waiting. */
export function timeAgo(iso: string, now = Date.now()) {
  const mins = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  if (mins < 60 * 24) return `${Math.round(mins / 60)} h ago`;
  return `${Math.round(mins / 1440)} d ago`;
}
export function fmtBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export const STATUS_BADGE: Record<RequestStatus, { cls: string; text: string }> = {
  processing: { cls: "b-info", text: "Translating" },
  completed: { cls: "b-success", text: "Translated" },
  failed: { cls: "b-danger", text: "Failed" },
  not_configured: { cls: "b-warn", text: "Needs setup" },
};
export const CERT_BADGE: Record<string, { cls: string; text: string }> = {
  open: { cls: "b-warn", text: "Waiting for a professional" },
  assigned: { cls: "b-info", text: "Assigned — awaiting acceptance" },
  in_progress: { cls: "b-info", text: "In progress" },
  completed: { cls: "b-success", text: "Completed" },
  cancelled: { cls: "b-muted", text: "Cancelled" },
};

// ---------- pricing (loaded once, shared) ----------
let pricingCache: Promise<Pricing> | null = null;
export function usePricing(): Pricing | null {
  const [p, setP] = useState<Pricing | null>(null);
  useEffect(() => {
    pricingCache ??= api<Pricing>("/pricing");
    pricingCache.then(setP).catch(() => { pricingCache = null; });
  }, []);
  return p;
}
export const perPage = (p: Pricing | null, id: string) => p?.services.find((s) => s.id === id)?.per_page ?? 0;
export const CERT_TYPES: CertType[] = ["certified", "court_certified", "advocate_translator"];

// ---------- toasts ----------
type ToastKind = "success" | "error" | "info";
const ToastCtx = createContext<(message: string, kind?: ToastKind) => void>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; message: string; kind: ToastKind }[]>([]);
  const next = useRef(1);
  const push = useCallback((message: string, kind: ToastKind = "success") => {
    const id = next.current++;
    setItems((l) => [...l, { id, message, kind }]);
    window.setTimeout(() => setItems((l) => l.filter((t) => t.id !== id)), 5500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast toast-${t.kind}`}>{t.message}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}

// ---------- modal ----------
export function Modal({ title, onClose, wide, children, footer }: { title: ReactNode; onClose: () => void; wide?: boolean; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal${wide ? " modal-lg" : ""}`} role="dialog" aria-modal="true">
        <div className="modal-head"><h3>{title}</h3><button className="x-btn" onClick={onClose} aria-label="Close">×</button></div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export const Spinner = () => <span className="spinner" aria-hidden="true" />;

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><strong>{title}</strong>{children}</div>;
}
