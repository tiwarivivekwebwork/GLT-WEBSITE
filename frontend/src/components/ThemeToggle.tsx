import { useEffect, useRef, useState } from "react";
import { Icon } from "../icons";
import { ACCENTS, Mode, useAppearance, useTheme } from "../theme";

const MODES: { id: Mode; label: string }[] = [{ id: "light", label: "Light" }, { id: "dark", label: "Dark" }, { id: "system", label: "Device" }];

// One consistent light / dark switch plus an Appearance menu (light · dark · follow device, and the colour theme), used in every header.
export function ThemeToggle({ className = "" }: { className?: string }) {
  const [theme, toggle] = useTheme();
  const next = theme === "dark" ? "light" : "dark";
  const floating = /\bfloating\b/.test(className);
  const rest = className.replace(/\bfloating\b/, "").trim();
  return (
    <span className={`theme-group${floating ? " floating" : ""}`}>
      <button type="button" className={`theme-toggle ${rest}`.trim()} onClick={toggle} aria-label={`Switch to ${next} mode`} title={`Switch to ${next} mode`}>
        <Icon name={theme === "dark" ? "sun" : "moon"} size={19} />
      </button>
      <AppearanceMenu className={rest} />
    </span>
  );
}

function AppearanceMenu({ className }: { className: string }) {
  const { mode, accent, setMode, setAccent } = useAppearance();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <span className="appearance" ref={box}>
      <button type="button" className={`theme-toggle ${className}`.trim()} aria-label="Appearance" aria-expanded={open} aria-haspopup="dialog" title="Appearance" onClick={() => setOpen((o) => !o)}>
        <span className="swatch-dot" aria-hidden="true" />
      </button>
      {open && (
        <div className="appearance-pop" role="dialog" aria-label="Appearance">
          <div className="appearance-title">Mode</div>
          <div className="seg" role="radiogroup" aria-label="Mode">
            {MODES.map((m) => <button key={m.id} type="button" role="radio" aria-checked={mode === m.id} className={mode === m.id ? "active" : ""} onClick={() => setMode(m.id)}>{m.label}</button>)}
          </div>
          <div className="appearance-title">Colour theme</div>
          <div className="swatches" role="radiogroup" aria-label="Colour theme">
            {ACCENTS.map((a) => (
              <button key={a.id} type="button" role="radio" aria-checked={accent === a.id} aria-label={a.label} title={a.label} className={`swatch${accent === a.id ? " on" : ""}`} style={{ background: a.swatch }} onClick={() => setAccent(a.id)}>
                {accent === a.id && <Icon name="check" size={14} />}
              </button>
            ))}
          </div>
          <p className="tiny muted" style={{ margin: ".6rem 0 0" }}>Saved on this device. “Device” follows your system setting.</p>
        </div>
      )}
    </span>
  );
}
