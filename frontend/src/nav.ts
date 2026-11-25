import { useCallback, useEffect, useState } from "react";

// Tiny path router (no library): "/", "/signin/<customer|certified|court_certified|advocate_translator>", "/signup/…", "/customer", "/translator"
export function usePath(): [string, (to: string, replace?: boolean) => void] {
  const [path, setPath] = useState(window.location.pathname);
  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  const go = useCallback((to: string, replace = false) => {
    if (to === window.location.pathname + window.location.search) return;
    window.history[replace ? "replaceState" : "pushState"](null, "", to);
    setPath(window.location.pathname);   // "/reset-password?token=…" is the same page as "/reset-password"
    window.scrollTo(0, 0);
  }, []);
  return [path, go];
}
