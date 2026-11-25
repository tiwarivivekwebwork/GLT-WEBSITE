import { useState } from "react";
import { Icon } from "../icons";

/** 0 = empty … 4 = strong. A guide for the person typing, not a rule (the server enforces the real minimum). */
export function passwordScore(pw: string): number {
  if (!pw) return 0;
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) s++;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) s++;
  return pw.length < 8 ? 1 : Math.max(s, 1);
}
const METER = ["", "Too weak", "Okay", "Good", "Strong"];

/** Password field with a Show / Hide eye button (and an optional strength meter for choosing a new password). */
export function PasswordInput({ id, value, onChange, autoComplete, placeholder = "••••••••", required = true, minLength, meter, invalid, describedBy, autoFocus }: {
  id: string; value: string; onChange: (v: string) => void; autoComplete: string; placeholder?: string; required?: boolean; minLength?: number;
  meter?: boolean; invalid?: boolean; describedBy?: string; autoFocus?: boolean;
}) {
  const [show, setShow] = useState(false);
  const score = passwordScore(value);
  return (
    <>
      <div className="pw-wrap">
        <input id={id} type={show ? "text" : "password"} required={required} minLength={minLength} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
          autoComplete={autoComplete} autoFocus={autoFocus} aria-invalid={invalid || undefined} aria-describedby={describedBy} autoCapitalize="none" spellCheck={false} />
        <button type="button" className="pw-toggle" onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"} aria-pressed={show} aria-controls={id} title={show ? "Hide password" : "Show password"}>
          <Icon name={show ? "eyeOff" : "eye"} size={18} />
        </button>
      </div>
      {meter && value && (
        <div className="pw-meter" aria-live="polite">
          <div className={`pw-bars s${score}`} aria-hidden="true"><i /><i /><i /><i /></div>
          <span className="tiny muted">{METER[score]}{value.length < 8 ? ` · ${8 - value.length} more character${8 - value.length === 1 ? "" : "s"} needed` : ""}</span>
        </div>
      )}
    </>
  );
}
