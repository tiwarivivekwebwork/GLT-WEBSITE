import { useEffect, useRef, useState } from "react";
import { Icon, type IconName } from "../icons";
import { PROVIDERS } from "../providers";
import { usePricing, perPage } from "../ui";

export const WELCOME_KEY = "glt_welcome_seen";
export const FREE_WORDS = 200;

type Step = "gift" | "who" | "customer" | "certified" | "court_certified" | "advocate_translator";

const PRO_DETAIL: Record<string, { tagline: string; perks: { icon: IconName; text: string }[] }> = {
  certified: {
    tagline: "Be the trusted signature behind every translation.",
    perks: [
      { icon: "briefcase", text: "A live job board made for Certified work" },
      { icon: "award", text: "Sign a certificate of accuracy for each job" },
      { icon: "wallet", text: "Keep 70% of every certification fee" },
    ],
  },
  court_certified: {
    tagline: "Court-ready work, paid at a premium.",
    perks: [
      { icon: "scale", text: "Jobs for courts, tribunals and authorities" },
      { icon: "file", text: "Record the court and case on every job" },
      { icon: "wallet", text: "Keep 70% of every certification fee" },
    ],
  },
  advocate_translator: {
    tagline: "Translate, attest and practise from one place.",
    perks: [
      { icon: "layers", text: "Take every kind of certification job" },
      { icon: "pen", text: "Case records, leads and drafting tools" },
      { icon: "wallet", text: "Highest-paying jobs, 70% yours" },
    ],
  },
};

export default function WelcomeFlow({ go, onClose }: { go: (to: string) => void; onClose: () => void }) {
  const pricing = usePricing();
  const [step, setStep] = useState<Step>("gift");
  const [history, setHistory] = useState<Step[]>([]);
  const [count, setCount] = useState(0);
  const card = useRef<HTMLDivElement>(null);

  // word counter animates up to 200 — the "surprise" moment
  useEffect(() => {
    if (step !== "gift") return;
    let n = 0;
    const t = window.setInterval(() => { n += 8; if (n >= FREE_WORDS) { n = FREE_WORDS; window.clearInterval(t); } setCount(n); }, 28);
    return () => window.clearInterval(t);
  }, [step]);

  // close on Esc, lock page scroll, focus the dialog
  useEffect(() => {
    const key = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("keydown", key);
    document.body.style.overflow = "hidden";
    card.current?.focus();
    return () => { document.removeEventListener("keydown", key); document.body.style.overflow = ""; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const remember = () => { try { localStorage.setItem(WELCOME_KEY, "1"); } catch { /* ignore */ } };
  const close = () => { remember(); onClose(); };
  const next = (s: Step) => { setHistory((h) => [...h, step]); setStep(s); };
  const back = () => { setStep(history[history.length - 1] ?? "gift"); setHistory((h) => h.slice(0, -1)); };
  const leave = (to: string) => { remember(); onClose(); go(to); };

  const sym = pricing?.symbol ?? "₹";
  const idx = step === "gift" ? 0 : step === "who" ? 1 : 2;

  return (
    <div className="wf-backdrop" onMouseDown={(e) => e.target === e.currentTarget && close()}>
      <div className="wf-card" role="dialog" aria-modal="true" aria-label="Welcome to Global Legal Translations" tabIndex={-1} ref={card}>
        <button className="wf-x" onClick={close} aria-label="Close welcome">×</button>
        <div className="wf-dots" aria-hidden="true">{[0, 1, 2].map((i) => <span key={i} className={i <= idx ? "on" : ""} />)}</div>

        {step === "gift" && (
          <div className="wf-step wf-center" key="gift">
            <div className="wf-gift"><span className="wf-burst" /><Icon name="bolt" size={34} /></div>
            <span className="wf-eyebrow">Welcome gift · new users</span>
            <h2>Your first <span className="wf-num">{count}</span> words are on us.</h2>
            <p className="muted">Translate a real legal document into any of 80+ languages — no card, no catch. See the quality before you pay for anything.</p>
            <div className="wf-actions">
              <button className="btn btn-gold btn-lg btn-block" onClick={() => leave("/signup/customer")}>Claim my {FREE_WORDS} free words <Icon name="arrow" size={18} /></button>
              <button className="btn btn-outline btn-block" onClick={() => next("who")}>I'm not a customer — show me more</button>
            </div>
            <button className="link-btn wf-small" onClick={() => leave("/signin/customer")}>Already have an account? Sign in</button>
          </div>
        )}

        {step === "who" && (
          <div className="wf-step" key="who">
            <button className="wf-back" onClick={back}><Icon name="arrow" size={14} /> Back</button>
            <span className="wf-eyebrow">Step 2 of 3</span>
            <h2>So, who are you?</h2>
            <p className="muted">Pick one — we'll show you exactly what's waiting.</p>
            <div className="wf-options">
              <button className="wf-opt" style={{ ["--i" as string]: 0 }} onClick={() => next("customer")}>
                <span className="wf-ico c"><Icon name="file" size={22} /></span>
                <span><strong>I need a translation</strong><small>Customer · {FREE_WORDS} words free</small></span><Icon name="chevron" size={16} />
              </button>
              {PROVIDERS.map((p, i) => (
                <button key={p.id} className="wf-opt" style={{ ["--i" as string]: i + 1 }} onClick={() => next(p.id)}>
                  <span className={`wf-ico ${p.id}`}><Icon name={p.icon} size={22} /></span>
                  <span><strong>{p.label}</strong><small>{p.blurb}</small></span><Icon name="chevron" size={16} />
                </button>
              ))}
            </div>
          </div>
        )}

        {step === "customer" && (
          <div className="wf-step" key="customer">
            <button className="wf-back" onClick={back}><Icon name="arrow" size={14} /> Back</button>
            <span className="wf-eyebrow">Step 3 of 3 · Customer</span>
            <h2>Here's how your {FREE_WORDS} free words work</h2>
            <ul className="wf-perks">
              <li style={{ ["--i" as string]: 0 }}><Icon name="upload" size={18} /> Upload a PDF, Word or TXT file</li>
              <li style={{ ["--i" as string]: 1 }}><Icon name="globe" size={18} /> Choose from 80+ languages</li>
              <li style={{ ["--i" as string]: 2 }}><Icon name="download" size={18} /> Download it in the original layout</li>
              <li style={{ ["--i" as string]: 3 }}><Icon name="shield" size={18} /> Need it on record? Certify from {sym}{perPage(pricing, "certified") || 399}/page</li>
            </ul>
            <div className="wf-actions">
              <button className="btn btn-gold btn-lg btn-block" onClick={() => leave("/signup/customer")}>Create free account <Icon name="arrow" size={18} /></button>
              <button className="btn btn-ghost btn-block" onClick={() => leave("/signin/customer")}>I already have an account</button>
            </div>
          </div>
        )}

        {(step === "certified" || step === "court_certified" || step === "advocate_translator") && (
          <div className="wf-step" key={step}>
            <button className="wf-back" onClick={back}><Icon name="arrow" size={14} /> Back</button>
            <span className="wf-eyebrow">Step 3 of 3 · {PROVIDERS.find((p) => p.id === step)?.label}</span>
            <h2>{PRO_DETAIL[step].tagline}</h2>
            <ul className="wf-perks">
              {PRO_DETAIL[step].perks.map((p, i) => <li key={p.text} style={{ ["--i" as string]: i }}><Icon name={p.icon} size={18} /> {p.text}</li>)}
            </ul>
            <p className="small muted">Accounts are verified before you can take jobs — it keeps the platform trusted.</p>
            <div className="wf-actions">
              <button className="btn btn-primary btn-lg btn-block" onClick={() => leave(`/signup/${step}`)}>Join as {PROVIDERS.find((p) => p.id === step)?.label} <Icon name="arrow" size={18} /></button>
              <button className="btn btn-ghost btn-block" onClick={() => leave(`/signin/${step}`)}>Already verified? Sign in</button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
