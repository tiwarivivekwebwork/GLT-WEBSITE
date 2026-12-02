import { useState } from "react";
import { Icon } from "../../icons";
import { providerLabel } from "../../providers";
import type { ProviderType, User } from "../../types";
import { useToast } from "../../ui";
import { PortalShell, NavItem } from "../PortalShell";
import Jobs from "./Jobs";
import Overview from "./Overview";
import Profile from "../Profile";
import Verification from "./Verification";
import { Cases, Drafts, Leads } from "./Workspace";

type Section = "overview" | "jobs" | "cases" | "leads" | "drafts" | "verification" | "profile";
const HOME: Record<ProviderType, [string, string]> = {
  certified: ["Certified work", "Your earnings and the translations you've certified"],
  court_certified: ["Court work", "Your earnings and court-ready certifications"],
  advocate_translator: ["Practice & earnings", "Earnings, jobs and your legal-practice tools"],
};
const JOBS_LABEL: Record<ProviderType, string> = { certified: "Certified jobs", court_certified: "Court jobs", advocate_translator: "Certification jobs" };
const TITLES: Record<Section, [string, string]> = {
  overview: ["Earnings & history", "What you've earned and the jobs you've completed"],
  jobs: ["Certification jobs", "Accept jobs, certify translations, get paid"],
  cases: ["Case records", "Manage cases and affix admissibility seals"],
  leads: ["Lead network", "Unlock cross-border client leads with tokens"],
  drafts: ["Drafting", "Generate drafts of legal instruments"],
  verification: ["Verification", "Confirm your professional credentials and identity"],
  profile: ["Profile", "Your account, country, password and profile completion"],
};
const KYC_MSG = {
  not_submitted: "Complete your KYC verification to unlock your portal.",
  pending: "Your KYC is under review. Your portal unlocks once you're approved.",
  rejected: "Your KYC was rejected. Please re-submit your details to continue.",
  verified: "",
};

export default function AdvocatePortal({ user, onLogout, onHome, onRefreshUser }: { user: User; onLogout: () => void; onHome: () => void; onRefreshUser: () => void }) {
  const toast = useToast();
  const status = user.kyc_status ?? "not_submitted";
  const verified = status === "verified";
  const [section, setSection] = useState<Section>(verified ? "overview" : "verification");

  const kind: ProviderType = user.provider_type ?? "advocate_translator";
  const isAdvocate = kind === "advocate_translator";
  const items: NavItem[] = [
    { id: "overview", label: "Home", icon: "home" },
    { id: "jobs", label: JOBS_LABEL[kind], icon: "briefcase", locked: !verified },
    // case records, leads and drafting are legal-practice tools: Advocate Translators only
    ...(isAdvocate ? ([
      { id: "cases", label: "Cases", icon: "scale", locked: !verified },
      { id: "leads", label: "Lead network", icon: "users", locked: !verified },
      { id: "drafts", label: "Drafting", icon: "pen", locked: !verified },
    ] as NavItem[]) : []),
    { id: "verification", label: "Verification", icon: "userCheck" },
    { id: "profile", label: "Profile", icon: "user" },
  ];
  function select(id: string) {
    const locked = items.find((i) => i.id === id)?.locked;
    if (locked) { toast(KYC_MSG[status], "info"); setSection("verification"); } else setSection(id as Section);
  }
  const [title, subtitle] = section === "overview" ? HOME[kind] : section === "jobs" ? [JOBS_LABEL[kind], TITLES.jobs[1]] : TITLES[section];

  return (
    <PortalShell theme={kind} label={providerLabel(user.provider_type)} items={items} active={section} onSelect={select} user={user} onLogout={onLogout} onHome={onHome} title={title} subtitle={subtitle} notifications>
      {!verified && section !== "verification" && (
        <div className="alert alert-warn row" style={{ marginBottom: "1.2rem", justifyContent: "space-between" }}>
          <span><Icon name="lock" size={16} /> {KYC_MSG[status]}</span>
          <button className="btn btn-primary btn-sm" onClick={() => setSection("verification")}>Go to verification</button>
        </div>
      )}
      {section === "overview" && <Overview kind={kind} verified={verified} tokens={user.tokens} goSection={(id) => select(id)} />}
      {section === "jobs" && <Jobs kind={kind} />}
      {section === "cases" && <Cases />}
      {section === "leads" && <Leads />}
      {section === "drafts" && <Drafts />}
      {section === "verification" && <Verification onChanged={onRefreshUser} />}
      {section === "profile" && <Profile user={user} onChanged={onRefreshUser} goSection={(id) => select(id)} />}
    </PortalShell>
  );
}
