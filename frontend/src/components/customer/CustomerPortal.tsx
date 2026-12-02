import { useCallback, useEffect, useState } from "react";
import { api } from "../../api";
import { Icon } from "../../icons";
import type { CustomerSummary, User } from "../../types";
import { money, usePricing } from "../../ui";
import { Ring } from "../AccuracyBadge";
import { PortalShell, NavItem } from "../PortalShell";
import Certifications from "./Certifications";
import History from "./History";
import Payments from "./Payments";
import Profile from "../Profile";
import Translate from "./Translate";

type Section = "overview" | "translate" | "history" | "certifications" | "payments" | "profile";
const TITLES: Record<Section, [string, string]> = {
  overview: ["Overview", "Your translations and spending at a glance"],
  translate: ["New translation", "Upload a document to translate it in full"],
  history: ["My translations", "Every document you've translated, with accuracy estimates"],
  certifications: ["Certifications", "Track documents certified by verified professionals"],
  payments: ["Payments", "Your spending and invoices"],
  profile: ["Profile", "Your account, password and profile completion"],
};

export default function CustomerPortal({ user, onLogout, onHome, onRefreshUser }: { user: User; onLogout: () => void; onHome: () => void; onRefreshUser?: () => void }) {
  const pricing = usePricing();
  const [section, setSection] = useState<Section>("overview");
  const [summary, setSummary] = useState<CustomerSummary | null>(null);
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => { api<CustomerSummary>("/customer/summary").then(setSummary).catch(() => undefined); }, [tick, section]);

  const items: NavItem[] = [
    { id: "overview", label: "Home", icon: "home" },
    { id: "translate", label: "New translation", icon: "upload" },
    { id: "history", label: "My translations", icon: "history" },
    { id: "certifications", label: "Certifications", icon: "award", count: summary?.certifications_active || undefined },
    { id: "payments", label: "Payments", icon: "wallet" },
    { id: "profile", label: "Profile", icon: "user" },
  ];
  const [title, subtitle] = TITLES[section];

  return (
    <PortalShell theme="customer" label="Customer" items={items} active={section} onSelect={(id) => setSection(id as Section)} user={user} onLogout={onLogout} onHome={onHome} title={title} subtitle={subtitle} notifications>
      {section === "overview" && (
        <>
          <div className="grid-4" style={{ marginBottom: "1.4rem" }}>
            <div className="card stat accent"><div className="l">Documents translated</div><div className="v">{summary?.completed ?? "–"}</div><div className="s">{summary?.documents ?? 0} uploaded in total</div></div>
            <div className="card stat"><div className="l">Total spent</div><div className="v">{summary ? money(summary.total_spent, summary.symbol) : "–"}</div><div className="s">{summary ? money(summary.spent_this_month, summary.symbol) : "–"} this month</div></div>
            <div className="card stat"><div className="l">Avg. accuracy (est.)</div>
              <div className="row" style={{ marginTop: ".35rem" }}>{summary?.avg_accuracy != null ? <><Ring score={summary.avg_accuracy} label={summary.avg_accuracy >= 90 ? "High" : summary.avg_accuracy >= 75 ? "Good" : summary.avg_accuracy >= 60 ? "Fair" : "Low"} size={46} /><span className="s">across your documents</span></> : <div className="v">–</div>}</div></div>
            <div className="card stat"><div className="l">Certifications</div><div className="v">{summary?.certifications_done ?? 0}</div><div className="s">{summary?.certifications_active ?? 0} in progress</div></div>
          </div>
          <div className="spread" style={{ marginBottom: ".9rem" }}>
            <h2 style={{ fontSize: "1.3rem", margin: 0 }}>Recent translations</h2>
            <div className="row"><button className="btn btn-outline btn-sm" onClick={() => setSection("history")}>View all</button><button className="btn btn-primary btn-sm" onClick={() => setSection("translate")}><Icon name="upload" size={16} /> New translation</button></div>
          </div>
          <History refreshKey={tick} pricing={pricing} compact onChange={refresh} goCerts={() => setSection("certifications")} />
        </>
      )}
      {section === "translate" && <Translate pricing={pricing} onUploaded={() => { refresh(); setSection("history"); }} />}
      {section === "history" && <History refreshKey={tick} pricing={pricing} onChange={refresh} goCerts={() => setSection("certifications")} />}
      {section === "certifications" && <Certifications />}
      {section === "payments" && <Payments />}
      {section === "profile" && <Profile user={user} onChanged={() => onRefreshUser?.()} goSection={(id) => setSection(id as Section)} />}
    </PortalShell>
  );
}
