import { FormEvent, useEffect, useRef, useState } from "react";
import { post } from "../api";
import { Icon } from "../icons";

interface Turn { role: "user" | "assistant"; text: string; kind?: "typing" | "error"; sources?: string[] }
const GREETING: Turn = { role: "assistant", text: "Hi! I'm the GLT assistant. Ask me about our services, pricing, supported languages, certification options, or how translator and advocate verification works." };
const STARTERS = ["How much does it cost?", "What files can I upload?", "What is court certified?", "How are translators verified?"];

export default function Chatbot() {
  const [open, setOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([GREETING]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);

  useEffect(() => { if (list.current) list.current.scrollTop = list.current.scrollHeight; }, [turns, open]);
  useEffect(() => { if (open) window.setTimeout(() => field.current?.focus(), 50); }, [open]);

  async function ask(message: string) {
    message = message.trim();
    if (!message || busy) return;
    const history = turns.filter((t) => !t.kind && t !== GREETING).map(({ role, text }) => ({ role, text }));
    setTurns((t) => [...t, { role: "user", text: message }, { role: "assistant", text: "Thinking…", kind: "typing" }]);
    setText(""); setBusy(true);
    try {
      const data = await post<{ reply: string; sources: string[] }>("/chat", { message, history });
      setTurns((t) => [...t.slice(0, -1), { role: "assistant", text: data.reply, sources: data.sources }]);
    } catch (err) {
      setTurns((t) => [...t.slice(0, -1), { role: "assistant", text: (err as Error).message || "Sorry, I couldn't reach the assistant. Please try again.", kind: "error" }]);
    } finally { setBusy(false); field.current?.focus(); }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void ask(text); };

  return (
    <>
      {open && (
        <div className="chat-panel" role="dialog" aria-label="GLT assistant">
          <div className="chat-head"><div><b>GLT Assistant</b><small>Answers from our company information</small></div><button className="x-btn" onClick={() => setOpen(false)} aria-label="Close assistant">×</button></div>
          <div className="chat-msgs" ref={list}>
            {turns.map((t, i) => (
              <div key={i} className={`bubble ${t.role === "user" ? "user" : "bot"}${t.kind === "typing" ? " typing" : ""}${t.kind === "error" ? " err" : ""}`}>
                {t.text}{t.sources && t.sources.length > 0 && <span className="src">Source: {t.sources[0]}</span>}
              </div>
            ))}
          </div>
          {turns.length === 1 && <div className="chat-suggest">{STARTERS.map((s) => <button key={s} className="chip-btn" onClick={() => void ask(s)}>{s}</button>)}</div>}
          <form className="chat-input" onSubmit={submit}>
            <input ref={field} type="text" value={text} onChange={(e) => setText(e.target.value)} disabled={busy} placeholder="Type your question…" maxLength={2000} autoComplete="off" />
            <button type="submit" aria-label="Send" disabled={busy}><Icon name="send" size={18} /></button>
          </form>
        </div>
      )}
      <button className="chat-fab" onClick={() => setOpen((o) => !o)} aria-label={open ? "Close assistant" : "Open assistant"}><Icon name={open ? "x" : "chat"} size={26} /></button>
    </>
  );
}
