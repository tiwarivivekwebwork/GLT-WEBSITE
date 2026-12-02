import { useCallback, useEffect, useRef, useState } from "react";
import { api, post } from "../api";
import { Icon } from "../icons";
import type { AppNotification } from "../types";
import { timeAgo } from "../ui";

/** Assignment / progress notices for the signed-in customer or translator. Quietly shows nothing if the server can't be reached. */
export function NotificationBell() {
  const [items, setItems] = useState<AppNotification[]>([]);
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  const load = useCallback(() => api<{ notifications: AppNotification[]; unread: number }>("/notifications").then((d) => { setItems(d.notifications); setUnread(d.unread); }).catch(() => undefined), []);
  useEffect(() => { void load(); const t = window.setInterval(() => void load(), 60000); return () => window.clearInterval(t); }, [load]);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next) { await load(); }
  }
  async function readAll() { try { await post("/notifications/read", {}); setItems((l) => l.map((n) => ({ ...n, read: true }))); setUnread(0); } catch { /* ignore */ } }

  return (
    <div className="bell" ref={box}>
      <button className="icon-btn" onClick={() => void toggle()} aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"} aria-expanded={open} aria-haspopup="true"><Icon name="bell" size={19} />{unread > 0 && <span className="bell-dot">{unread > 9 ? "9+" : unread}</span>}</button>
      {open && (
        <div className="bell-pop card" role="region" aria-label="Notifications">
          <div className="spread" style={{ padding: ".7rem .9rem", borderBottom: "1px solid var(--line)" }}><strong>Notifications</strong>{unread > 0 && <button className="link-btn small" onClick={() => void readAll()}>Mark all read</button>}</div>
          {items.length === 0 ? <p className="muted small center" style={{ padding: "1.6rem 1rem", margin: 0 }}>Nothing yet. Assignment and progress updates appear here.</p>
            : <ul className="bell-list">{items.map((n) => <li key={n.id} className={n.read ? "" : "unread"}><div className="bell-title">{n.title}</div>{n.body && <div className="small muted">{n.body}</div>}<div className="tiny muted">{timeAgo(n.created_at)}</div></li>)}</ul>}
        </div>
      )}
    </div>
  );
}
