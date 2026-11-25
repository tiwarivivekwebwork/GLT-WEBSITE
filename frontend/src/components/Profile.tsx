import { FormEvent, useCallback, useEffect, useState } from "react";
import { api, post, setToken } from "../api";
import { Icon } from "../icons";
import type { AccountProfile, User } from "../types";
import { Empty, Spinner, fmtDate, useToast } from "../ui";
import { PasswordInput } from "./PasswordInput";

/** Account page for every role: profile completion, name (and country for professionals), and password change. */
export default function Profile({ user, onChanged, goSection }: { user: User; onChanged: () => void; goSection: (id: string) => void }) {
  const toast = useToast();
  const [p, setP] = useState<AccountProfile | null>(null);
  const [failed, setFailed] = useState(false);
  const [name, setName] = useState(user.name);
  const [country, setCountry] = useState("");
  const [saving, setSaving] = useState(false);
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [pwError, setPwError] = useState("");
  const [pwBusy, setPwBusy] = useState(false);
  const mismatch = again.length > 0 && again !== next;

  const load = useCallback(() => {
    api<AccountProfile>("/account/profile").then((d) => { setP(d); setName(d.name); setCountry(d.country); setFailed(false); }).catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);

  async function save(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const body: { name: string; country?: string } = { name };
      if (p?.role === "advocate" && country) body.country = country;
      await api<AccountProfile>("/account/profile", { method: "PATCH", body: JSON.stringify(body) });
      toast("Profile saved."); load(); onChanged();
    } catch (err) { toast((err as Error).message, "error"); } finally { setSaving(false); }
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    if (next !== again) { setPwError("The two new passwords don't match."); return; }
    setPwError(""); setPwBusy(true);
    try {
      const r = await post<{ token: string; message: string }>("/account/password", { current_password: cur, new_password: next });
      setToken(r.token);                       // this device stays signed in; every other session is signed out by the server
      setCur(""); setNext(""); setAgain(""); toast(r.message);
    } catch (err) { setPwError((err as Error).message); } finally { setPwBusy(false); }
  }

  if (failed) return <Empty title="We couldn't load your profile"><button className="btn btn-outline btn-sm" style={{ marginTop: ".8rem" }} onClick={load}><Icon name="refresh" size={15} /> Try again</button></Empty>;
  if (!p) return <div className="center muted" style={{ padding: "3rem" }} role="status"><Spinner /> Loading your profile…</div>;

  const pro = p.role === "advocate";
  return (
    <div className="grid-2 cols-1_5-1" style={{ alignItems: "start" }}>
      <div className="stack">
        <form className="card card-pad" onSubmit={save}>
          <h2 className="card-title">Your details</h2>
          <div className="field"><label htmlFor="pf-name">Full name</label><input id="pf-name" type="text" required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" /></div>
          <div className="field"><label htmlFor="pf-email">Email</label><input id="pf-email" type="email" value={p.email} readOnly aria-readonly="true" /><span className="hint">Your email is your sign-in and can't be changed here.</span></div>
          {pro && (
            <div className="field"><label htmlFor="pf-country">Country</label>
              <select id="pf-country" value={country} onChange={(e) => setCountry(e.target.value)}><option value="">Select your country…</option>{p.countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
              <span className="hint">Used to show the right ID documents at verification.</span></div>
          )}
          <p className="tiny muted">Member since {fmtDate(p.created_at)}</p>
          <button className="btn btn-primary" disabled={saving || !name.trim()}>{saving ? <><Spinner /> Saving…</> : "Save changes"}</button>
        </form>

        <form className="card card-pad" onSubmit={changePassword}>
          <h2 className="card-title">Change password</h2>
          {pwError && <div className="alert alert-error" style={{ marginBottom: "1rem" }} role="alert">{pwError}</div>}
          <div className="field"><label htmlFor="pw-cur">Current password</label><PasswordInput id="pw-cur" value={cur} onChange={setCur} autoComplete="current-password" /></div>
          <div className="field"><label htmlFor="pw-new">New password (min 8 characters)</label><PasswordInput id="pw-new" value={next} onChange={setNext} minLength={8} autoComplete="new-password" meter /></div>
          <div className="field"><label htmlFor="pw-again">Confirm new password</label><PasswordInput id="pw-again" value={again} onChange={setAgain} minLength={8} autoComplete="new-password" invalid={mismatch} describedBy={mismatch ? "pw-mismatch" : undefined} />
            {mismatch && <span id="pw-mismatch" className="error-text" role="alert">The two passwords don't match.</span>}</div>
          <p className="tiny muted">Changing your password signs you out on every other device.</p>
          <button className="btn btn-primary" disabled={pwBusy || !cur || next.length < 8 || mismatch || !again}>{pwBusy ? <><Spinner /> Changing…</> : "Change password"}</button>
        </form>
      </div>

      <div className="card card-pad">
        <h2 className="card-title">Profile completion</h2>
        <div className="pf-pct"><b>{p.completion.percent}%</b><span className="muted small">complete</span></div>
        <div className="progress" style={{ marginTop: ".7rem" }} role="progressbar" aria-valuenow={p.completion.percent} aria-valuemin={0} aria-valuemax={100} aria-label="Profile completion"><div style={{ width: `${p.completion.percent}%` }} /></div>
        <ul className="pf-steps">
          {p.completion.steps.map((s) => (
            <li key={s.id} className={s.done ? "done" : ""}>
              <span className="pf-dot" aria-hidden="true">{s.done ? "✓" : ""}</span>
              <div className="grow"><strong>{s.label}</strong><div className="tiny muted">{s.done ? "Done" : s.hint}</div></div>
              {!s.done && s.go && <button type="button" className="btn btn-outline btn-sm" onClick={() => goSection(s.go as string)}>Do this</button>}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
