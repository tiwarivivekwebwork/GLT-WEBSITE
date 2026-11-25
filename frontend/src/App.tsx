import { useCallback, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api";
import AdminApp from "./components/admin/AdminApp";
import AdvocatePortal from "./components/advocate/AdvocatePortal";
import AuthPage from "./components/AuthPage";
import Chatbot from "./components/Chatbot";
import CustomerPortal from "./components/customer/CustomerPortal";
import ForgotPassword from "./components/ForgotPassword";
import Landing from "./components/Landing";
import ResetPassword from "./components/ResetPassword";
import WelcomeFlow, { WELCOME_KEY } from "./components/WelcomeFlow";
import { usePath } from "./nav";
import { Kind, portalPath } from "./providers";
import type { User } from "./types";
import { ToastProvider } from "./ui";

// "/signin/court_certified" -> { mode: "signin", kind: "court_certified" }
function parseAuth(path: string): { mode: "signin" | "signup"; kind: Kind } | null {
  const m = path.match(/^\/(signin|signup)\/(customer|certified|court_certified|advocate_translator)\/?$/);
  return m ? { mode: m[1] as "signin" | "signup", kind: m[2] as Kind } : null;
}

const KINDS: Kind[] = ["customer", "certified", "court_certified", "advocate_translator"];
const queryOf = (name: string) => new URLSearchParams(window.location.search).get(name) ?? "";

export default function App() {
  const [path, go] = usePath();
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(() => !!getToken());
  const [welcome, setWelcome] = useState(() => { try { return !localStorage.getItem(WELCOME_KEY); } catch { return true; } });

  useEffect(() => {  // restore the session from a saved token
    if (!getToken()) return;
    api<{ user: User }>("/auth/me").then((d) => setUser(d.user)).catch(() => setToken(null)).finally(() => setChecking(false));
  }, []);

  const refreshUser = useCallback(() => { api<{ user: User }>("/auth/me").then((d) => setUser(d.user)).catch(() => undefined); }, []);
  const logout = useCallback(() => { setToken(null); setUser(null); go("/"); }, [go]);

  const auth = parseAuth(path);
  const clean = path.replace(/\/$/, "");
  const portal = clean === "/customer" ? "/customer" : clean === "/translator" || clean === "/advocate" ? "/translator" : null;

  // Keep the URL consistent with who is signed in (separate, non-overlapping portals)
  useEffect(() => {
    if (checking) return;
    if (!user && portal) go(portal === "/customer" ? "/signin/customer" : "/signin/certified", true);
    else if (user && (auth || (portal && portal !== portalPath(user)))) go(portalPath(user), true);
  }, [checking, user, auth, portal, go]);

  // Admin dashboard: its own route and its own session (independent of the customer / advocate sign-in), so it doesn't wait for them.
  if (clean === "/admin") return <AdminApp go={go} />;

  if (checking) return null;

  let page;
  if (clean === "/forgot-password") {          // open to everyone, signed in or not (a reset link must always work)
    const k = queryOf("kind") as Kind;
    page = <ForgotPassword kind={KINDS.includes(k) ? k : "customer"} go={go} />;
  } else if (clean === "/reset-password") {
    page = <ResetPassword token={queryOf("token")} go={go} />;
  } else if (user && portal === portalPath(user)) {
    page = user.role === "customer"
      ? <CustomerPortal user={user} onLogout={logout} onHome={() => go("/")} onRefreshUser={refreshUser} />
      : <AdvocatePortal user={user} onLogout={logout} onHome={() => go("/")} onRefreshUser={refreshUser} />;
  } else if (!user && auth) {
    page = <AuthPage key={`${auth.mode}-${auth.kind}`} kind={auth.kind} mode={auth.mode} go={go} onAuth={(u) => { setUser(u); go(portalPath(u)); }} />;
  } else if (!user && portal) {
    page = null; // redirecting to sign-in
  } else {
    page = <Landing user={user} go={go} />;
  }

  const showWelcome = welcome && !user && clean === "";
  return <ToastProvider>{page}{showWelcome && <WelcomeFlow go={go} onClose={() => setWelcome(false)} />}<Chatbot /></ToastProvider>;
}
