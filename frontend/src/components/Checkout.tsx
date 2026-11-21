import { FormEvent, useState } from "react";
import { post } from "../api";
import type { CertType, CheckoutResult, Urgency } from "../types";
import { Icon } from "../icons";
import { Modal, Spinner, fmtDateTime, money } from "../ui";

interface Props {
  title: string;
  lines: { label: string; amount: number }[];
  kind: "translation" | "certification";
  requestId: string;
  certType?: CertType;
  urgency?: Urgency;   // delivery speed of a certification (the server prices it)
  delivery?: string;
  onClose: () => void;
  onPaid: (result: CheckoutResult) => void;
}

const TEST_CARDS = [
  { label: "✓ Success", number: "4242 4242 4242 4242" },
  { label: "✗ Declined", number: "4000 0000 0000 0002" },
  { label: "✗ Insufficient funds", number: "4000 0000 0000 9995" },
];

// DUMMY checkout: nothing is charged and nothing leaves this app's own server.
export function Checkout({ title, lines, kind, requestId, certType, urgency, delivery, onClose, onPaid }: Props) {
  const [method, setMethod] = useState<"card" | "upi">("card");
  const [card, setCard] = useState("");
  const [expiry, setExpiry] = useState("");
  const [cvc, setCvc] = useState("");
  const [holder, setHolder] = useState("");
  const [upi, setUpi] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<CheckoutResult | null>(null);
  const total = lines.reduce((s, l) => s + l.amount, 0);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const body = { kind, request_id: requestId, certification_type: certType, ...(kind === "certification" && urgency ? { urgency } : {}), method,
        ...(method === "card" ? { card_number: card, expiry, cvc, holder } : { upi_id: upi }) };
      setResult(await post<CheckoutResult>("/customer/payments/checkout", body));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    const p = result.payment;
    return (
      <Modal title="Payment receipt" onClose={() => onPaid(result)} footer={<button className="btn btn-primary" onClick={() => onPaid(result)}>Continue</button>}>
        <div className="receipt">
          <div className="ok"><Icon name="check" size={30} /></div>
          <h3 style={{ marginBottom: ".2rem" }}>{money(p.amount)} paid</h3>
          <div className="small muted">Demo payment — no money was charged.</div>
          <dl>
            <dt>Item</dt><dd>{p.label}</dd><dt>Document</dt><dd style={{ wordBreak: "break-all" }}>{p.document}</dd>
            <dt>Pages</dt><dd>{p.pages}</dd><dt>Method</dt><dd>{p.method}</dd><dt>Invoice</dt><dd>{p.invoice_no}</dd>
            <dt>Transaction</dt><dd>{p.txn_id}</dd><dt>Date</dt><dd>{fmtDateTime(p.created_at)}</dd>
          </dl>
        </div>
      </Modal>
    );
  }

  return (
    <Modal title={title} onClose={onClose}>
      <div className="alert alert-warn small" style={{ marginBottom: "1rem" }}><strong>Demo mode.</strong> This is a prototype checkout — no real payment is taken. Please don't enter a real card number.</div>
      <div style={{ marginBottom: "1rem" }}>
        {lines.map((l) => <div className="sum-line" key={l.label}><span>{l.label}</span><span className="mono">{money(l.amount)}</span></div>)}
        <div className="sum-line total"><span>Total</span><span className="mono">{money(total)}</span></div>
      </div>
      {delivery && <div className="small muted" style={{ margin: "-.4rem 0 1rem" }}>Delivery: <strong>{delivery}</strong></div>}
      <div className="method-tabs">
        <button type="button" className={method === "card" ? "active" : ""} onClick={() => { setMethod("card"); setError(""); }}>Card</button>
        <button type="button" className={method === "upi" ? "active" : ""} onClick={() => { setMethod("upi"); setError(""); }}>UPI</button>
      </div>
      {error && <div className="alert alert-error" style={{ marginBottom: "1rem" }}>{error}</div>}
      <form onSubmit={submit}>
        {method === "card" ? (
          <>
            <div className="test-chips">
              <span className="tiny muted" style={{ alignSelf: "center" }}>Test cards:</span>
              {TEST_CARDS.map((t) => (
                <button type="button" key={t.number} className="chip-btn" onClick={() => { setCard(t.number); setExpiry("12/40"); setCvc("123"); setHolder(holder || "Test User"); }}>{t.label}</button>
              ))}
            </div>
            <div className="field"><label>Card number</label>
              <input inputMode="numeric" autoComplete="off" placeholder="4242 4242 4242 4242" value={card} maxLength={23}
                onChange={(e) => setCard(e.target.value.replace(/[^\d]/g, "").slice(0, 19).replace(/(.{4})/g, "$1 ").trim())} /></div>
            <div className="field"><label>Name on card</label><input type="text" autoComplete="off" value={holder} onChange={(e) => setHolder(e.target.value)} /></div>
            <div className="field-row">
              <div className="field"><label>Expiry (MM/YY)</label>
                <input inputMode="numeric" placeholder="12/40" maxLength={5} value={expiry}
                  onChange={(e) => { const d = e.target.value.replace(/\D/g, "").slice(0, 4); setExpiry(d.length > 2 ? `${d.slice(0, 2)}/${d.slice(2)}` : d); }} /></div>
              <div className="field"><label>CVC</label><input inputMode="numeric" autoComplete="off" maxLength={4} value={cvc} onChange={(e) => setCvc(e.target.value.replace(/\D/g, ""))} /></div>
            </div>
          </>
        ) : (
          <div className="field"><label>UPI ID</label>
            <input type="text" placeholder="name@bank" value={upi} onChange={(e) => setUpi(e.target.value)} />
            <span className="hint">Try <button type="button" className="link-btn" onClick={() => setUpi("demo@okbank")}>demo@okbank</button> (success) or <button type="button" className="link-btn" onClick={() => setUpi("fail@upi")}>fail@upi</button> (declined).</span></div>
        )}
        <button className="btn btn-primary btn-block btn-lg" disabled={busy}>{busy ? <><Spinner /> Processing…</> : `Pay ${money(total)}`}</button>
      </form>
    </Modal>
  );
}
