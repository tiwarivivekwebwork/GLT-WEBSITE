import { ReactNode } from "react";
import type { Kind } from "../providers";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";

export const ASIDE: Record<Kind, { title: string; points: string[] }> = {
  customer: { title: "Legal translation you can trust", points: ["Whole documents, original layout kept", "Honest accuracy estimate on every file", "Upgrade to certified in one click"] },
  certified: { title: "Certify translations. Get paid.", points: ["A job board built for Certified work", "Sign a certificate of accuracy for each job", "Keep 70% of every certification fee"] },
  court_certified: { title: "Court-ready translations, certified by you", points: ["A job board built for court submissions", "Record the court and case on every job", "Keep 70% of every certification fee"] },
  advocate_translator: { title: "Translate, attest and practise in one place", points: ["Take any kind of certification job", "Case records, leads and drafting tools", "Keep 70% of every certification fee"] },
};

/** The split-screen layout shared by sign in, sign up, forgot password and reset password. */
export function AuthShell({ kind, go, children, after }: { kind: Kind; go: (to: string) => void; children: ReactNode; after?: ReactNode }) {
  return (
    <div className="auth-wrap">
      <aside className={`auth-aside k-${kind}`}>
        <img src="/logo-full-white.png" alt="Global Legal Translations" style={{ cursor: "pointer" }} onClick={() => go("/")} />
        <div style={{ position: "relative", zIndex: 1 }}>
          <h2>{ASIDE[kind].title}</h2>
          <ul className="ticks">{ASIDE[kind].points.map((p) => <li key={p}>{p}</li>)}</ul>
        </div>
        <p className="small" style={{ color: "#9fb0d2", position: "relative", zIndex: 1, margin: 0 }}>© {new Date().getFullYear()} Global Legal Translations</p>
      </aside>
      <main className="auth-main">
        <ThemeToggle className="floating" />
        <div className="auth-card">
          <div style={{ marginBottom: "1.6rem" }}><Logo onClick={() => go("/")} /></div>
          {children}
        </div>
      </main>
      {after}
    </div>
  );
}
