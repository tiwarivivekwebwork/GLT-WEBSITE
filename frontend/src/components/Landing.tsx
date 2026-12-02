import { useEffect, useState, type MouseEvent as ReactMouseEvent } from "react";
import { Icon } from "../icons";
import { PROVIDERS, portalPath } from "../providers";
import type { DropdownOption } from "./TypeDropdown";
import type { User } from "../types";
import { usePricing } from "../ui";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";
import { TypeDropdown } from "./TypeDropdown";

// Sign-in has just two choices; "Translator" opens a second level with every kind of translator / advocate.
const SIGNIN_ROOT: DropdownOption[] = [
  { id: "customer", label: "Customer", blurb: "Translate documents and order certification", icon: "file" },
  { id: "translator", label: "Translator", blurb: "Certified, Court Certified or Advocate Translator", icon: "award" },
];
const SIGNIN_BACK: DropdownOption = { id: "back", label: "Back", blurb: "Customer or Translator", icon: "back" };

export default function Landing({ user, go }: { user: User | null; go: (to: string) => void }) {
  const pricing = usePricing();
  const [translatorMenu, setTranslatorMenu] = useState(false);
  const [mobileTranslator, setMobileTranslator] = useState(false);
  const share = pricing ? Math.round(pricing.advocate_share * 100) : 70;
  const [menu, setMenu] = useState(false);
  useEffect(() => { document.body.style.overflow = menu ? "hidden" : ""; return () => { document.body.style.overflow = ""; }; }, [menu]);
  const nav = (to: string) => { setMenu(false); go(to); };
  // Real links (keyboard-focusable, open-in-new-tab works) that still navigate without a page reload
  const link = (to: string) => ({ href: to, onClick: (e: ReactMouseEvent) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; e.preventDefault(); go(to); } });

  return (
    <>
      {!user && <div className="free-strip">🎁 New here? Your first 200 words are free. <button onClick={() => go("/signup/customer")}>Claim now</button></div>}
      <header className="nav">
        <div className="container nav-inner">
          <Logo onClick={() => go("/")} />
          <nav className="nav-links" aria-label="Main">
            <a href="#how">How it works</a><a href="#advocates">For professionals</a>
          </nav>
          {user ? (
            <div className="nav-actions">
              <button className="btn btn-primary" onClick={() => go(portalPath(user))}>Go to dashboard <Icon name="arrow" size={16} /></button>
            </div>
          ) : (
            <div className="nav-actions">
              {/* one dropdown: customer + the three professional types */}
              <TypeDropdown
                title={translatorMenu ? "Sign in as a translator" : "Sign in as"}
                trigger={<>Sign in</>}
                options={translatorMenu ? [SIGNIN_BACK, ...PROVIDERS] : SIGNIN_ROOT}
                onClose={() => setTranslatorMenu(false)}
                onSelect={(id) => {
                  if (id === "translator") { setTranslatorMenu(true); return "stay"; }
                  if (id === "back") { setTranslatorMenu(false); return "stay"; }
                  go(`/signin/${id}`);
                }}
              />
              <button className="btn btn-primary" onClick={() => go("/signup/customer")}>Get started</button>
            </div>
          )}
          <ThemeToggle />
          <button className="nav-toggle" aria-label={menu ? "Close menu" : "Open menu"} aria-expanded={menu} onClick={() => setMenu((m) => !m)}>
            <Icon name={menu ? "x" : "menu"} size={22} />
          </button>
        </div>
        {menu && (
          <div className="mobile-menu" role="dialog" aria-label="Menu">
            <div className="container">
              {["how:How it works", "advocates:For professionals"].map((x) => {
                const [id, label] = x.split(":");
                return <a key={id} href={`#${id}`} onClick={() => setMenu(false)}>{label}</a>;
              })}
              <div className="mobile-menu-actions">
                {user ? (
                  <button className="btn btn-primary btn-block btn-lg" onClick={() => nav(portalPath(user))}>Go to dashboard</button>
                ) : (
                  <>
                    <button className="btn btn-primary btn-block btn-lg" onClick={() => nav("/signup/customer")}>Get started</button>
                    <div className="dd-label">Sign in</div>
                    <button className="btn btn-outline btn-block" onClick={() => nav("/signin/customer")}><Icon name="file" size={17} /> Customer</button>
                    <button className="btn btn-outline btn-block" aria-expanded={mobileTranslator} onClick={() => setMobileTranslator((o) => !o)}><Icon name="award" size={17} /> Translator <Icon name="chevron" size={15} /></button>
                    {mobileTranslator && PROVIDERS.map((p) => <button key={p.id} className="btn btn-outline btn-block" style={{ marginLeft: "1rem", width: "calc(100% - 1rem)" }} onClick={() => nav(`/signin/${p.id}`)}><Icon name={p.icon} size={17} /> {p.label}</button>)}
                  </>
                )}
              </div>
            </div>
          </div>
        )}
      </header>

      <section className="hero">
        <div className="container hero-grid">
          <div>
            <span className="eyebrow">Legal translation, done right</span>
            <h1>Translate legal documents with <em>confidence.</em></h1>
            <p className="hero-sub">Upload a contract, affidavit or court filing and get the whole document translated in its original format — then upgrade to certification by a verified professional when it needs to go on record.</p>
            <div className="hero-cta">
              <button className="btn btn-gold btn-lg" onClick={() => go(user ? portalPath(user) : "/signup/customer")}>Translate a document <Icon name="arrow" size={18} /></button>
              <button className="btn btn-line-light btn-lg" onClick={() => go("/signup/certified")}>I'm a translator or advocate</button>
            </div>
            <p className="hero-note">PDF · Word · TXT up to 2 GB · 80+ languages · original layout preserved</p>
          </div>
          <div aria-hidden="true">
            <div className="doc-mock">
              <div className="doc-mock-head"><strong>Rental Agreement.pdf</strong><span className="badge b-success">Translated</span></div>
              <div className="doc-panes">
                <div className="doc-pane"><span className="tag">Original · French</span><div className="sk navy" /><div className="sk" /><div className="sk" style={{ width: "88%" }} /><div className="sk" style={{ width: "94%" }} /><div className="sk" style={{ width: "60%" }} /></div>
                <div className="doc-pane"><span className="tag">Translated · English</span><div className="sk navy" style={{ background: "var(--gold)" }} /><div className="sk gold" /><div className="sk gold" style={{ width: "90%" }} /><div className="sk gold" style={{ width: "84%" }} /><div className="sk gold" style={{ width: "55%" }} /></div>
              </div>
              <div className="doc-mock-foot"><span className="small muted">Layout, tables &amp; images kept</span><span className="badge b-gold">Illustrative example</span></div>
            </div>
          </div>
        </div>
      </section>

      <section className="section" id="who">
        <div className="container">
          <div className="section-head"><span className="eyebrow" style={{ color: "var(--gold-ink)" }}>Choose your path</span><h2>Who are you today?</h2></div>
          <div className="who-grid">
            <button className="who-card" onClick={() => go("/signup/customer")}><strong>Customer</strong><span className="sub">Translate documents — first 200 words free.</span><span className="go">Start free <Icon name="arrow" size={14} /></span></button>
            {PROVIDERS.map((p) => <button key={p.id} className="who-card" onClick={() => go(`/signup/${p.id}`)}><strong>{p.label}</strong><span className="sub">{p.blurb}</span><span className="go">Join <Icon name="arrow" size={14} /></span></button>)}
          </div>
        </div>
      </section>

      <section className="section section-alt" id="how">
        <div className="container">
          <div className="section-head"><span className="eyebrow" style={{ color: "var(--gold-ink)" }}>How it works</span><h2>From upload to certified</h2></div>
          <div className="steps">
            <div className="step"><h3>Upload</h3><p>Drop in a PDF, Word or text file and pick the languages.</p></div>
            <div className="step"><h3>We translate</h3><p>The whole document is translated with its layout intact, plus an honest accuracy estimate.</p></div>
            <div className="step"><h3>Download</h3><p>Download it in the same format as your original.</p></div>
            <div className="step"><h3>Certify (optional)</h3><p>Have a verified professional certify it for court or official use.</p></div>
          </div>
        </div>
      </section>

      <section className="section section-dark" id="advocates">
        <div className="container">
          <div style={{ maxWidth: 640 }}>
            <span className="eyebrow">For translators &amp; advocates</span>
            <h2 style={{ fontSize: "clamp(1.9rem,3.4vw,2.7rem)" }}>Certify translations. Keep {share}% of every fee.</h2>
            <p style={{ fontSize: "1.05rem" }}>Verified professionals pick up certification jobs from a live board, review the AI draft against the original, upload their certified version and get paid — with a clear earnings dashboard and full job history. Join as a Certified Translator, a Court Certified Translator or an Advocate Translator.</p>
            <div className="hero-cta" style={{ marginTop: "1.6rem" }}>
              <button className="btn btn-gold btn-lg" onClick={() => go("/signup/certified")}>Join as a professional</button>
              <button className="btn btn-line-light btn-lg" onClick={() => go("/signin/certified")}>Professional sign in</button>
            </div>
          </div>
        </div>
      </section>

      <footer className="footer">
        <div className="container">
          <div className="footer-grid">
            <div><img src="/logo-full-white.png" alt="Global Legal Translations" /><p className="small">Legal document translation with certification by verified translators and advocates.</p></div>
            <div><h4>Account</h4><a {...link("/signin/customer")}>Customer sign in</a><a {...link("/signin/certified")}>Translator sign in</a><a {...link("/signup/certified")}>Become a verified professional</a></div>
          </div>
          <div className="footer-bottom"><span>© {new Date().getFullYear()} Global Legal Translations. All rights reserved.</span><span>Prototype: payments are simulated. AI translations are estimates, not legal advice — order certification for official use.</span></div>
        </div>
      </footer>
    </>
  );
}
