import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
export type Mode = Theme | "system";
export type Accent = "navy" | "emerald" | "violet" | "rose" | "ocean" | "graphite";
export const ACCENTS: { id: Accent; label: string; swatch: string }[] = [
  { id: "navy", label: "Classic navy", swatch: "#0b2454" }, { id: "emerald", label: "Emerald", swatch: "#0a3d31" }, { id: "violet", label: "Royal violet", swatch: "#2b1a6b" },
  { id: "rose", label: "Burgundy", swatch: "#561628" }, { id: "ocean", label: "Ocean", swatch: "#0a4a5f" }, { id: "graphite", label: "Graphite", swatch: "#1c2531" },
];
const MODE_KEY = "glt_theme", ACCENT_KEY = "glt_accent";
const META = { light: { navy: "#0b2454", emerald: "#0a3d31", violet: "#2b1a6b", rose: "#561628", ocean: "#0a4a5f", graphite: "#1c2531" }, dark: "#0b1220" };

function read(key: string): string | null { try { return localStorage.getItem(key); } catch { return null; } }
function write(key: string, v: string) { try { localStorage.setItem(key, v); } catch { /* private mode: just don't persist */ } }
const systemDark = () => !!window.matchMedia?.("(prefers-color-scheme: dark)").matches;

const storedMode = (): Mode => { const v = read(MODE_KEY); return v === "light" || v === "dark" ? v : "system"; };   // no choice yet = follow the device
const storedAccent = (): Accent => { const v = read(ACCENT_KEY) as Accent | null; return ACCENTS.some((a) => a.id === v) ? (v as Accent) : "navy"; };

let mode: Mode = storedMode();
let accent: Accent = storedAccent();
const resolve = (): Theme => (mode === "system" ? (systemDark() ? "dark" : "light") : mode);
let snapshot = `${resolve()}|${mode}|${accent}`;
const listeners = new Set<() => void>();

function apply() {
  const t = resolve();
  const root = document.documentElement;
  root.dataset.theme = t;
  if (accent === "navy") delete root.dataset.accent; else root.dataset.accent = accent;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", t === "dark" ? META.dark : META.light[accent]);
  snapshot = `${t}|${mode}|${accent}`;
  listeners.forEach((l) => l());
}
apply();

export function setMode(m: Mode) { mode = m; if (m === "system") { try { localStorage.removeItem(MODE_KEY); } catch { /* ignore */ } } else write(MODE_KEY, m); apply(); }
export function setAccent(a: Accent) { accent = a; if (a === "navy") { try { localStorage.removeItem(ACCENT_KEY); } catch { /* ignore */ } } else write(ACCENT_KEY, a); apply(); }
/** Kept for existing callers: pick light or dark explicitly. */
export const setTheme = (t: Theme, remember = true) => { if (remember) setMode(t); else { mode = t; apply(); } };

// While the person has not chosen light or dark, follow the operating system live.
window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", () => { if (mode === "system") apply(); });

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };
const getSnapshot = () => snapshot;

/** [theme, toggle] — every toggle button on the page stays in sync. */
export function useTheme(): [Theme, () => void] {
  const s = useSyncExternalStore(subscribe, getSnapshot);
  const theme = s.split("|")[0] as Theme;
  return [theme, () => setMode(theme === "dark" ? "light" : "dark")];
}
/** Full appearance state for the Appearance menu. */
export function useAppearance() {
  const s = useSyncExternalStore(subscribe, getSnapshot);
  const [theme, m, a] = s.split("|") as [Theme, Mode, Accent];
  return { theme, mode: m, accent: a, setMode, setAccent };
}
