import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { AdminAuthError, adminApi } from "../../api";
import { Icon } from "../../icons";
import type { Paged } from "../../types";
import { Empty, Spinner } from "../../ui";

/** Loads one page of an admin list; the latest request wins, and an expired session goes back to the sign-in. */
export function usePaged<T>(path: string, params: Record<string, string | number>, onExpired: (m: string) => void) {
  const [data, setData] = useState<Paged<T> & Record<string, unknown> | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const latest = useRef(0);
  const key = JSON.stringify(params);
  const load = useCallback(async () => {
    const mine = ++latest.current;
    setLoading(true); setError("");
    try {
      const qs = new URLSearchParams(Object.entries(JSON.parse(key) as Record<string, string | number>).filter(([, v]) => v !== "" && v != null).map(([k, v]) => [k, String(v)]));
      const d = await adminApi<Paged<T> & Record<string, unknown>>(`${path}?${qs}`);
      if (mine === latest.current) setData(d);
    } catch (err) {
      if (mine !== latest.current) return;
      if (err instanceof AdminAuthError) onExpired(err.message); else { setError((err as Error).message); setData(null); }
    } finally { if (mine === latest.current) setLoading(false); }
  }, [path, key, onExpired]);
  useEffect(() => { void load(); }, [load]);
  return { data, error, loading, reload: load };
}

export function Pager({ page, pages, total, onPage }: { page: number; pages: number; total: number; onPage: (p: number) => void }) {
  return (
    <div className="admin-pager">
      <span className="tiny muted" aria-live="polite">{total} in total · page {page} of {pages}</span>
      <div className="row">
        <button className="btn btn-outline btn-sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
        <button className="btn btn-outline btn-sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
      </div>
    </div>
  );
}

export function SearchBox({ value, onChange, label, placeholder }: { value: string; onChange: (v: string) => void; label: string; placeholder: string }) {
  return <label className="admin-search"><Icon name="search" size={17} /><input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={label} autoComplete="off" /></label>;
}

/** Card with a toolbar, loading / error / empty states and a pager: the frame every admin list uses. */
export function ListCard<T>({ state, toolbar, emptyTitle, emptyText, children, page, onPage }: {
  state: { data: (Paged<T> & Record<string, unknown>) | null; error: string; loading: boolean; reload: () => void }; toolbar?: ReactNode;
  emptyTitle: string; emptyText: string; children: (items: T[]) => ReactNode; page: number; onPage: (p: number) => void;
}) {
  const { data, error, loading, reload } = state;
  return (
    <div className="card">
      {toolbar && <div className="admin-toolbar">{toolbar}</div>}
      {loading && !data ? <div className="center muted" style={{ padding: "3rem" }}><Spinner /> <span style={{ marginLeft: ".5rem" }}>Loading…</span></div>
        : error ? <div className="card-pad"><div className="alert alert-error" role="alert">{error}</div><button className="btn btn-primary" style={{ marginTop: "1rem" }} onClick={reload}>Try again</button></div>
        : data && data.items.length === 0 ? <Empty title={emptyTitle}>{emptyText}</Empty>
        : data && (<><div className="table-wrap" style={{ opacity: loading ? .55 : 1 }}>{children(data.items)}</div><Pager page={page} pages={data.pages} total={data.total} onPage={onPage} /></>)}
    </div>
  );
}

export const STATUS_BADGE: Record<string, string> = {
  assigned: "b-info", accepted: "b-warn", completed: "b-success", succeeded: "b-success", verified: "b-success", open: "b-info", in_progress: "b-warn", processing: "b-warn", pending: "b-warn",
  failed: "b-danger", rejected: "b-danger", suspended: "b-danger", cancelled: "b-muted", paid: "b-success", unpaid: "b-muted", not_submitted: "b-muted",
};
export const pretty = (s: string | null | undefined) => (s ? s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "—");
export const Status = ({ value }: { value: string | null | undefined }) => <span className={`badge ${STATUS_BADGE[value ?? ""] ?? "b-muted"}`}>{pretty(value)}</span>;
