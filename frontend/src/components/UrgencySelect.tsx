import { useId } from "react";
import type { PriceBreakdown, Pricing, Urgency } from "../types";
import { money } from "../ui";

const FALLBACK = [
  { id: "normal", label: "Normal", multiplier: 1, blurb: "Standard delivery" },
  { id: "urgent", label: "Urgent", multiplier: 1.5, blurb: "Delivered faster · +50%" },
  { id: "express", label: "Express", multiplier: 2, blurb: "Fastest delivery · +100%" },
] as const;

/** Delivery-speed dropdown. When prices for this document are known they are shown in the options; the server decides the real price. */
export function UrgencySelect({ value, onChange, pricing, service, quotes, disabled, label = "Delivery speed" }: {
  value: Urgency; onChange: (u: Urgency) => void; pricing: Pricing | null; service?: string;
  quotes?: Record<string, Record<Urgency, PriceBreakdown>>; disabled?: boolean; label?: string;
}) {
  const id = useId();
  const options = pricing?.urgency?.length ? pricing.urgency : FALLBACK;
  const delivery = service ? (quotes?.[service]?.[value]?.delivery ?? pricing?.delivery?.[service]?.[value]) : undefined;
  return (
    <div className="field urgency-field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as Urgency)}>
        {options.map((o) => {
          const q = service ? quotes?.[service]?.[o.id] : undefined;
          return <option key={o.id} value={o.id}>{o.label} — {o.blurb}{q ? ` · ${money(q.total, pricing?.symbol)}` : ""}</option>;
        })}
      </select>
      {delivery && <span className="hint">Delivery: <strong>{delivery}</strong></span>}
    </div>
  );
}
