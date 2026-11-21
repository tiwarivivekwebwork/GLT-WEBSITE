import { useEffect, useState } from "react";
import { api } from "../../api";
import type { PaymentHistory } from "../../types";
import { Empty, Spinner, fmtDateTime, money, useToast } from "../../ui";

export default function Payments() {
  const toast = useToast();
  const [data, setData] = useState<PaymentHistory | null>(null);
  useEffect(() => { api<PaymentHistory>("/customer/payments").then(setData).catch((e) => toast((e as Error).message, "error")); }, [toast]);
  if (!data) return <div className="center muted" style={{ padding: "3rem" }}><Spinner /></div>;
  return (
    <>
      <div className="grid-3" style={{ marginBottom: "1.2rem" }}>
        <div className="card stat accent"><div className="l">Total spent</div><div className="v">{money(data.total_spent, data.symbol)}</div><div className="s">Demo payments — nothing was charged</div></div>
        <div className="card stat"><div className="l">Successful payments</div><div className="v">{data.count}</div></div>
        <div className="card stat"><div className="l">Failed attempts</div><div className="v">{data.payments.filter((p) => p.status === "failed").length}</div></div>
      </div>
      <div className="card">
        {data.payments.length === 0 ? <Empty title="No payments yet">Payments appear here after you download a translation or order a certification.</Empty> : (
          <div className="table-wrap"><table className="table stack-sm">
            <thead><tr><th>Date</th><th>Item</th><th>Document</th><th>Method</th><th>Invoice</th><th style={{ textAlign: "right" }}>Amount</th></tr></thead>
            <tbody>{data.payments.map((p) => (
              <tr key={p.id}>
                <td data-label="Date">{fmtDateTime(p.created_at)}</td>
                <td data-label="Item"><strong>{p.label}</strong><div className="tiny muted">{p.pages} page(s)</div></td>
                <td data-label="Document" style={{ maxWidth: 200, wordBreak: "break-word" }}>{p.document}</td>
                <td data-label="Method">{p.method}{p.status === "failed" && <div className="tiny error-text">{p.failure_reason}</div>}</td>
                <td data-label="Invoice" className="tiny mono">{p.status === "succeeded" ? p.invoice_no : <span className="badge b-danger">Failed</span>}</td>
                <td data-label="Amount" className="mono" style={{ textAlign: "right", fontWeight: 700, textDecoration: p.status === "failed" ? "line-through" : undefined, opacity: p.status === "failed" ? .5 : 1 }}>{money(p.amount, data.symbol)}</td>
              </tr>))}</tbody>
          </table></div>)}
      </div>
    </>
  );
}
