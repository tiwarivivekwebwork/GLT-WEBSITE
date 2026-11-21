import { useCallback, useEffect, useState } from "react";
import { getAdminToken, setAdminToken } from "../../api";
import { ToastProvider } from "../../ui";
import AdminDashboard from "./AdminDashboard";
import AdminLogin from "./AdminLogin";

// The /admin route. It has its own session: a signed-in customer or advocate gets no access from their own account —
// the server only accepts a token issued by POST /api/admin/login for the admin key.
export default function AdminApp({ go }: { go: (to: string) => void }) {
  const [signedIn, setSignedIn] = useState(() => !!getAdminToken());
  const [notice, setNotice] = useState("");

  useEffect(() => {  // keep this page out of search engines
    const meta = document.createElement("meta");
    meta.name = "robots"; meta.content = "noindex,nofollow";
    document.head.appendChild(meta);
    document.title = "GLT Admin";
    return () => { meta.remove(); document.title = "Global Legal Translations"; };
  }, []);

  const expire = useCallback((message: string) => { setAdminToken(null); setSignedIn(false); setNotice(message); }, []);
  const signOut = useCallback(() => { setAdminToken(null); setSignedIn(false); setNotice(""); }, []);

  return (
    <ToastProvider>
      {signedIn
        ? <AdminDashboard onSignOut={signOut} onExpired={expire} onHome={() => go("/")} />
        : <AdminLogin notice={notice} onSignedIn={() => { setNotice(""); setSignedIn(true); }} onHome={() => go("/")} />}
    </ToastProvider>
  );
}
