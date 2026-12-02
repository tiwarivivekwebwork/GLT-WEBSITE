import { ReactNode } from "react";
import { Icon, IconName } from "../icons";
import { NotificationBell } from "./NotificationBell";
import { ThemeToggle } from "./ThemeToggle";

export interface NavItem { id: string; label: string; icon: IconName; locked?: boolean; count?: number }

// Layout shared by both portals. Each portal passes its own theme, navigation and pages, so they never overlap.
export function PortalShell({ theme, label, items, active, onSelect, user, onLogout, onHome, title, subtitle, notifications, children }: {
  theme: string; label: string; items: NavItem[]; active: string; onSelect: (id: string) => void; user: { name: string; email?: string | null };
  onLogout: () => void; onHome: () => void; title: string; subtitle?: string; notifications?: boolean; children: ReactNode;
}) {
  const home = items[0].id;
  return (
    <div className={`shell theme-${theme}`}>
      <aside className="sidebar">
        <button className="side-brand" onClick={onHome} aria-label="Back to the website" title="Back to the website">
          <img src="/logo-mark-white.png" alt="" />
          <span><b>Global Legal</b><small>{label.endsWith("admin") || label === "Admin" ? "Administration" : `${label} portal`}</small></span>
        </button>
        <nav className="side-nav" aria-label="Portal">
          <div className="side-label">Menu</div>
          {items.map((it) => (
            <button key={it.id} className={`side-link${active === it.id ? " active" : ""}${it.locked ? " locked" : ""}`} onClick={() => onSelect(it.id)} aria-current={active === it.id ? "page" : undefined}>
              <Icon name={it.locked ? "lock" : it.icon} size={19} />{it.label}{it.count ? <span className="count">{it.count}</span> : null}
            </button>
          ))}
        </nav>
        <div className="side-foot">
          <span className="who">{user.name}</span>{user.email && <span style={{ opacity: .7 }}>{user.email}</span>}
          <button className="btn btn-ghost btn-sm btn-block" onClick={onLogout}><Icon name="logout" size={16} /> Sign out</button>
        </div>
      </aside>
      <div className="main">
        <div className="topbar">
          <div>
            {/* Home = this portal's own dashboard (the first menu item). The logo at the top of the menu goes to the public website. */}
            <nav className="crumbs" aria-label="Breadcrumb">
              {active === home
                ? <span className="crumb-home current" aria-current="page"><Icon name="home" size={14} /> Home</span>
                : <><button className="crumb-home" onClick={() => onSelect(home)}><Icon name="home" size={14} /> Home</button><span className="crumb-sep" aria-hidden="true">/</span><span className="crumb-now" aria-current="page">{title}</span></>}
            </nav>
            <h1>{title}</h1>{subtitle && <div className="small muted">{subtitle}</div>}</div>
          <div className="row" style={{ flexWrap: "nowrap" }}>{notifications && <NotificationBell />}<span className="role-chip">{label}</span><ThemeToggle /></div>
        </div>
        <div className="page">{children}</div>
      </div>
    </div>
  );
}
