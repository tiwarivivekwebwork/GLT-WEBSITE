import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Icon } from "../icons";
import { AUTO_DETECT, AUTO_DETECT_LABEL, LanguageLists, searchLanguages } from "../languages";

interface Row { value: string; label: string; section: string }

/**
 * Searchable language dropdown. Sections: Recently used (yours) → Popular / Most used by customers → All languages (A–Z).
 * Typing filters the whole list; arrow keys + Enter pick; Esc closes. Every supported language stays available.
 */
export function LanguagePicker({ label, value, onChange, lists, auto, disabled }: { label: string; value: string; onChange: (v: string) => void; lists: LanguageLists; auto?: boolean; disabled?: boolean }) {
  const uid = useId();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const rows: Row[] = useMemo(() => {
    const out: Row[] = [];
    const q = query.trim();
    if (auto && (!q || searchLanguages(q, ["Auto-detect", "Detect language"]).length)) out.push({ value: AUTO_DETECT, label: AUTO_DETECT_LABEL, section: "" });
    if (q) {
      searchLanguages(q, lists.all).forEach((l) => out.push({ value: l, label: l, section: "Results" }));
    } else {
      lists.recent.forEach((l) => out.push({ value: l, label: l, section: "Recently used" }));
      lists.popular.forEach((l) => out.push({ value: l, label: l, section: lists.popularLabel }));
      lists.all.forEach((l) => out.push({ value: l, label: l, section: "All languages (A–Z)" }));
    }
    return out;
  }, [query, lists, auto]);

  useEffect(() => { setActive(0); }, [query, open]);
  useEffect(() => {
    if (!open) return;
    input.current?.focus();
    const away = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  useEffect(() => { listRef.current?.querySelector<HTMLElement>(`[data-i="${active}"]`)?.scrollIntoView?.({ block: "nearest" }); }, [active]);

  function pick(v: string) { onChange(v); setOpen(false); setQuery(""); (root.current?.querySelector(".lp-trigger") as HTMLElement | null)?.focus(); }
  function key(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => Math.min(rows.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => Math.max(0, i - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); if (rows[active]) pick(rows[active].value); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); setOpen(false); }
    else if (e.key === "Tab") setOpen(false);
  }

  const shown = value === AUTO_DETECT ? AUTO_DETECT_LABEL : value;
  let lastSection = "";
  return (
    <div className="lp" ref={root}>
      <button type="button" className="lp-trigger" disabled={disabled} aria-haspopup="listbox" aria-expanded={open} aria-label={`${label}: ${shown}`} onClick={() => setOpen((o) => !o)}>
        <span>{shown}</span><Icon name="chevron" size={16} />
      </button>
      {open && (
        <div className="lp-pop">
          <div className="lp-search"><Icon name="search" size={16} />
            <input ref={input} type="text" role="combobox" aria-expanded="true" aria-controls={`${uid}-list`} aria-activedescendant={rows[active] ? `${uid}-o${active}` : undefined} aria-label={`Search ${label.toLowerCase()} languages`}
              value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={key} placeholder="Search languages…" autoComplete="off" spellCheck={false} /></div>
          <ul className="lp-list" id={`${uid}-list`} role="listbox" aria-label={label} ref={listRef}>
            {rows.length === 0 && <li className="lp-none" role="presentation">No language matches “{query}”. Try another spelling.</li>}
            {rows.map((r, i) => {
              const head = r.section && r.section !== lastSection ? <li key={`h-${r.section}-${i}`} className="lp-head" role="presentation">{r.section}</li> : null;
              if (r.section) lastSection = r.section;
              return [head,
                <li key={`${r.section}-${r.value}`} id={`${uid}-o${i}`} data-i={i} role="option" aria-selected={r.value === value} className={`lp-opt${i === active ? " active" : ""}${r.value === value ? " selected" : ""}`}
                  onMouseEnter={() => setActive(i)} onMouseDown={(e) => { e.preventDefault(); pick(r.value); }}>
                  {r.label}{r.value === value && <Icon name="check" size={15} />}
                </li>];
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
