import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "glt_theme";

function stored(): Theme | null {
  try { const v = localStorage.getItem(KEY); return v === "light" || v === "dark" ? v : null; } catch { return null; }
}
const systemDark = () => !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;

let current: Theme = stored() ?? (systemDark() ? "dark" : "light");
const listeners = new Set<() => void>();

function apply(t: Theme) {
  document.documentElement.dataset.theme = t;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? "#0b1220" : "#0b2454");
}
apply(current);

export function setTheme(t: Theme, remember = true) {
  current = t;
  apply(t);
  if (remember) { try { localStorage.setItem(KEY, t); } catch { /* private mode: just don't persist */ } }
  listeners.forEach((l) => l());
}

// Follow the operating system's setting until the person picks a theme themselves.
window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", (e) => { if (!stored()) setTheme(e.matches ? "dark" : "light", false); });

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

/** [theme, toggle] — every toggle button on the page stays in sync. */
export function useTheme(): [Theme, () => void] {
  const theme = useSyncExternalStore(subscribe, () => current);
  return [theme, () => setTheme(current === "dark" ? "light" : "dark")];
}
