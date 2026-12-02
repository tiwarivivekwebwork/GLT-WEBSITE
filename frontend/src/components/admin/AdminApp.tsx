import { useCallback, useEffect, useState } from "react";
import { AdminAuthError, adminApi, getAdminToken, setAdminToken } from "../../api";
import type { AdminMe, AdminSession } from "../../types";
import { ToastProvider } from "../../ui";
import { NavItem, PortalShell } from "../PortalShell";
import { Admins, AuditTrail, MyAccount, SetupScreen } from "./AdminAccounts";
import AdminKyc from "./AdminKyc";
import AdminLogin from "./AdminLogin";
import AdminLogs from "./AdminLogs";
import { Allocation, Tokens, Translators } from "./AdminDispatch";
import { Jobs, Orders, Overview, Payments, Users } from "./AdminOps";

type Section = "overview" | "kyc" | "users" | "orders" | "payments" | "jobs" | "allocation" | "translators" | "tokens" | "logs" | "admins" | "audit" | "account";
const TITLES: Record<Section, [string, string]> = {
  overview: ["Overview", "What is happening across Global Legal Translations"],
  kyc: ["Verification", "Approve or reject translator and advocate identity checks"],
  users: ["Users", "Find people, see their status, suspend or restore accounts"],
  orders: ["Translations", "Every uploaded document — file names and status only, never the text"],
  payments: ["Payments", "Paid and declined payments"],
  jobs: ["Certification jobs", "Who is doing what — and reassign when needed"],
  allocation: ["Allocation", "Request queue, translator availability and averages per category"],
  translators: ["Translators", "Workload, availability and track record of every translator"],
  tokens: ["Token usage", "AI tokens per document, customer and translator — actual vs estimated"],
  logs: ["Logs", "Requests, errors, token usage, payments and security events"],
  admins: ["Admins", "Create and manage administrator accounts"],
  audit: ["Admin activity", "Everything every admin did, with names and times"],
  account: ["My account", "Your password and authenticator app"],
};
// The key sign-in has no personal account; it is treated as the super admin it always was.
const KEY_ME: AdminMe = { id: null, name: "Administrator", email: null, role: "super_admin", role_label: "Super admin", via: "key", active: true, totp_enabled: false, setup_required: null };

// The /admin route. It has its own session: a signed-in customer or advocate gets no access from their own account —
// the server only accepts a token issued by the admin sign-in.
export default function AdminApp({ go }: { go: (to: string) => void }) {
  const [signedIn, setSignedIn] = useState(() => !!getAdminToken());
  const [me, setMe] = useState<AdminMe | null>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {  // keep this page out of search engines
    const meta = document.createElement("meta");
    meta.name = "robots"; meta.content = "noindex,nofollow";
    document.head.appendChild(meta);
    document.title = "GLT Admin";
    return () => { meta.remove(); document.title = "Global Legal Translations"; };
  }, []);

  const expire = useCallback((message: string) => { setAdminToken(null); setMe(null); setSignedIn(false); setNotice(message); }, []);
  const signOut = useCallback(() => { setAdminToken(null); setMe(null); setSignedIn(false); setNotice(""); }, []);
  const onSession = useCallback((s: AdminSession) => setMe({ ...s.admin, setup_required: s.setup_required }), []);

  useEffect(() => {   // who is signed in (role decides which pages exist)
    if (!signedIn || me) return;
    let live = true;
    adminApi<AdminMe>("/admin/me").then((m) => { if (live) setMe(m); })
      .catch((e) => { if (!live) return; if (e instanceof AdminAuthError) expire(e.message); else setMe(KEY_ME); });
    return () => { live = false; };
  }, [signedIn, me, expire]);

  return (
    <ToastProvider>
      {!signedIn
        ? <AdminLogin notice={notice} onSignedIn={(s) => { setNotice(""); if (s) setMe({ ...s.admin, setup_required: s.setup_required }); setSignedIn(true); }} onHome={() => go("/")} />
        : !me ? null
        : me.setup_required ? <SetupScreen me={me} onSession={onSession} onSignOut={signOut} onExpired={expire} />
        : <AdminShell me={me} onSession={onSession} onSignOut={signOut} onExpired={expire} onHome={() => go("/")} />}
    </ToastProvider>
  );
}

function AdminShell({ me, onSession, onSignOut, onExpired, onHome }: { me: AdminMe; onSession: (s: AdminSession) => void; onSignOut: () => void; onExpired: (m: string) => void; onHome: () => void }) {
  const [section, setSection] = useState<Section>("overview");
  const isSuper = me.role === "super_admin";
  const items: NavItem[] = [
    { id: "overview", label: "Home", icon: "home" }, { id: "kyc", label: "Verification", icon: "userCheck" }, { id: "users", label: "Users", icon: "users" },
    { id: "orders", label: "Translations", icon: "file" }, { id: "payments", label: "Payments", icon: "wallet" }, { id: "jobs", label: "Jobs", icon: "briefcase" }, { id: "allocation", label: "Allocation", icon: "chart" }, { id: "translators", label: "Translators", icon: "users" }, { id: "tokens", label: "Tokens", icon: "file" }, { id: "logs", label: "Logs", icon: "chart" },
    ...(isSuper ? ([{ id: "admins", label: "Admins", icon: "shield" }, { id: "audit", label: "Admin activity", icon: "eye" }] as NavItem[]) : []),
    { id: "account", label: "My account", icon: "user" },
  ];
  const [title, subtitle] = TITLES[section];
  return (
    <PortalShell theme="admin" label={me.role_label} items={items} active={section} onSelect={(id) => setSection(id as Section)} user={{ name: me.name, email: me.email }} onLogout={onSignOut} onHome={onHome} title={title} subtitle={subtitle}>
      {section === "overview" && <Overview onExpired={onExpired} go={(id) => setSection(id as Section)} />}
      {section === "kyc" && <AdminKyc onExpired={onExpired} />}
      {section === "users" && <Users onExpired={onExpired} />}
      {section === "orders" && <Orders onExpired={onExpired} />}
      {section === "payments" && <Payments onExpired={onExpired} />}
      {section === "jobs" && <Jobs onExpired={onExpired} />}
      {section === "allocation" && <Allocation onExpired={onExpired} />}
      {section === "translators" && <Translators onExpired={onExpired} />}
      {section === "tokens" && <Tokens onExpired={onExpired} />}
      {section === "logs" && <AdminLogs onExpired={onExpired} />}
      {section === "admins" && isSuper && <Admins onExpired={onExpired} />}
      {section === "audit" && isSuper && <AuditTrail onExpired={onExpired} />}
      {section === "account" && <MyAccount me={me} onSession={onSession} onExpired={onExpired} />}
    </PortalShell>
  );
}
