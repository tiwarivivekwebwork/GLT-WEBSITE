import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { api, uploadWithProgress } from "../../api";
import { Icon } from "../../icons";
import type { KycOptions, KycRecord, KycStatus } from "../../types";
import { Spinner, fmtDate, useToast } from "../../ui";

const BADGE: Record<KycStatus, { cls: string; text: string }> = {
  not_submitted: { cls: "b-muted", text: "Not submitted" }, pending: { cls: "b-warn", text: "Under review" },
  verified: { cls: "b-success", text: "Verified" }, rejected: { cls: "b-danger", text: "Rejected" },
};

export default function Verification({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [opts, setOpts] = useState<KycOptions | null>(null);
  const [state, setState] = useState<{ status: KycStatus; kyc: KycRecord | null } | null>(null);
  const [country, setCountry] = useState("");   // ID proof, phone format and bar bodies depend on the country ("" = the one chosen at sign-up, else India)
  const adopted = useRef(false);
  const [f, setF] = useState({ full_name: "", credential_body: "", credential_no: "", phone: "", city: "", id_type: "pan", id_number: "" });
  const [idDoc, setIdDoc] = useState<File | null>(null);
  const [credDoc, setCredDoc] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try { setState(await api("/advocate/kyc")); } catch (e) { toast((e as Error).message, "error"); }
  }, [toast]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (adopted.current) { adopted.current = false; return; }   // the country was just filled in from the first answer: nothing new to load
    api<KycOptions>(`/advocate/kyc/options${country ? `?country=${country}` : ""}`).then((o) => {
      if (!country && o.country) { adopted.current = true; setCountry(o.country); }
      setOpts(o);
      // a different country has different ID documents and bodies: keep the choice only if it still exists there
      setF((x) => ({ ...x, id_type: (o.id_type_info?.map((i) => i.id) ?? o.id_types).includes(x.id_type) ? x.id_type : (o.id_type_info?.[0]?.id ?? o.id_types[0] ?? ""),
        credential_body: o.body_options.includes(x.credential_body) ? x.credential_body : "" }));
    }).catch(() => undefined);
  }, [country]);
  const idInfo = opts?.id_type_info?.find((i) => i.id === f.id_type);
  const idTypes = opts?.id_type_info ?? [{ id: "pan", label: "PAN card", placeholder: "ABCPD1234E", hint: "" }, { id: "aadhaar", label: "Aadhaar", placeholder: "12-digit number", hint: "" }];

  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault(); setError("");
    if (!idDoc || !credDoc) return setError(`Please attach both your ID proof and your ${opts?.doc_label.toLowerCase() ?? "credential document"}.`);
    const form = new FormData();
    Object.entries(f).forEach(([k, v]) => form.append(k, v));
    form.append("country", country);
    form.append("id_document", idDoc); form.append("credential_document", credDoc);
    setBusy(true);
    try {
      const res = await uploadWithProgress<{ message: string }>("/advocate/kyc", form, () => undefined);
      toast(res.message); await load(); onChanged();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  if (!state) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  const { status, kyc } = state;

  if (kyc && (status === "verified" || status === "pending" || status === "rejected")) {
    return (
      <div className="card card-pad">
        <div className="spread"><h2 className="card-title" style={{ margin: 0 }}>Verification status</h2><span className={`badge ${BADGE[status].cls}`}>{BADGE[status].text}</span></div>
        {status === "verified" && <div className="alert alert-success" style={{ margin: "1rem 0" }}>You're verified — all advocate features are unlocked.</div>}
        {status === "pending" && <div className="alert alert-warn" style={{ margin: "1rem 0" }}>Your details are being reviewed. Advocate features unlock as soon as you're approved.</div>}
        {status === "rejected" && <div className="alert alert-error" style={{ margin: "1rem 0" }}><strong>Your submission was rejected.</strong>{kyc.reviewer_note && <> Reason: {kyc.reviewer_note}</>} Please correct your details and submit again.</div>}
        <div className="grid-2" style={{ margin: "1rem 0" }}>
          {([["Legal name", kyc.full_name], [opts?.body_label ?? "Credential body", kyc.credential_body], [opts?.number_label ?? "Registration no.", kyc.credential_no], ["Mobile", kyc.phone], ["City", kyc.city], ...(kyc.country_name ? [["Country", kyc.country_name]] : []), [kyc.id_label ?? kyc.id_type.toUpperCase(), kyc.id_masked]] as [string, string][]).map(([k, v]) => (
            <div key={k}><div className="tiny muted" style={{ textTransform: "uppercase", letterSpacing: ".08em", fontWeight: 700 }}>{k}</div><div style={{ fontWeight: 600 }}>{v}</div></div>))}
        </div>
        <h3 style={{ fontSize: "1.05rem" }}>Checks</h3>
        <ul className="check-list">{kyc.checks.map((c) => <li key={c.name}><span className={`dot ${c.passed ? "ok" : "bad"}`}>{c.passed ? "✓" : "!"}</span><div><strong>{c.name}</strong><div className="small muted">{c.detail}</div></div></li>)}</ul>
        <p className="tiny muted" style={{ marginTop: "1rem" }}>Submitted {fmtDate(kyc.submitted_at)} · Method: {kyc.method}</p>
        {status === "rejected" && <button className="btn btn-primary" onClick={() => setState({ status: "not_submitted", kyc: null })}>Submit again</button>}
      </div>
    );
  }

  return (
    <form className="card card-pad" onSubmit={submit}>
      <h2 className="card-title">{opts ? `${opts.provider_label} verification (KYC)` : "Verification (KYC)"}</h2>
      <p className="muted small">Confirm who you are and that you hold the credentials for your account type. Your documents are stored privately and used only for verification. Your portal unlocks once you're verified.</p>
      {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div>}
      {!opts ? <div className="center muted" style={{ padding: "2rem" }}><Spinner /></div> : (
        <>
          {opts.countries && opts.countries.length > 1 && (
            <div className="field"><label htmlFor="kyc-country">Country of residence / ID issue</label>
              <select id="kyc-country" value={country || opts.country || "IN"} onChange={(e) => setCountry(e.target.value)}>{opts.countries.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select>
              <span className="hint">ID proof and phone format follow your country.</span></div>
          )}
          <div className="field-row">
            <div className="field"><label>Full legal name</label><input type="text" required value={f.full_name} onChange={set("full_name")} placeholder="As on your credential" /></div>
            <div className="field"><label>Mobile number</label><input type="tel" required value={f.phone} onChange={set("phone")} placeholder={opts.phone_example ?? "10-digit mobile"} /></div>
          </div>
          <div className="field"><label>{opts.body_label}</label>
            <select required value={f.credential_body} onChange={set("credential_body")}><option value="">Select…</option>{opts.body_options.map((b) => <option key={b}>{b}</option>)}</select></div>
          <div className="field-row">
            <div className="field"><label>{opts.number_label}</label><input type="text" required value={f.credential_no} onChange={set("credential_no")} placeholder={opts.number_placeholder} /><span className="hint">{opts.number_hint}</span></div>
            <div className="field"><label>City of practice</label><input type="text" required value={f.city} onChange={set("city")} /></div>
          </div>
          <div className="field-row">
            <div className="field"><label>ID proof</label><select value={f.id_type} onChange={set("id_type")}>{idTypes.map((i) => <option key={i.id} value={i.id}>{i.label}</option>)}</select></div>
            <div className="field"><label>{(idInfo ?? idTypes.find((i) => i.id === f.id_type))?.label ?? "ID"} number</label><input type="text" required value={f.id_number} onChange={set("id_number")} placeholder={(idInfo ?? idTypes.find((i) => i.id === f.id_type))?.placeholder} autoComplete="off" /><span className="hint">Only the last 4 characters are kept on screen.</span></div>
          </div>
          <div className="field-row">
            <div className="field"><label>ID proof document</label><input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setIdDoc(e.target.files?.[0] ?? null)} /><span className="hint">PDF, JPG or PNG, up to 15 MB.</span></div>
            <div className="field"><label>{opts.doc_label}</label><input type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(e) => setCredDoc(e.target.files?.[0] ?? null)} /><span className="hint">PDF, JPG or PNG, up to 15 MB.</span></div>
          </div>
        </>
      )}
      <button className="btn btn-primary btn-lg" disabled={busy || !opts}>{busy ? <><Spinner /> Verifying…</> : <><Icon name="userCheck" size={18} /> Submit for verification</>}</button>
    </form>
  );
}
