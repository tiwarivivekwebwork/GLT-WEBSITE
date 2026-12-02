import { KeyboardEvent, ReactNode, useEffect, useRef, useState } from "react";
import { Icon, IconName } from "../icons";

export interface DropdownOption { id: string; label: string; blurb: string; icon: IconName }

// An accessible dropdown (button + listbox): click to open, arrow keys to move, Enter to choose, Esc / outside click to close.
export function TypeDropdown({ trigger, title, options, value, onSelect, onClose, variant = "menu", align = "right" }: {
  trigger: ReactNode; title?: string; options: DropdownOption[]; value?: string; variant?: "menu" | "field"; align?: "left" | "right";
  onSelect: (id: string) => void | "stay"; onClose?: () => void;   // onSelect may return "stay" to keep the menu open (a choice that opens a second level)
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const away = (e: MouseEvent) => root.current && !root.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, []);
  useEffect(() => { if (open) { setActive(Math.max(0, options.findIndex((o) => o.id === value))); window.setTimeout(() => list.current?.focus(), 0); } }, [open, options, value]);

  const wasOpen = useRef(false);
  useEffect(() => { if (wasOpen.current && !open) onClose?.(); wasOpen.current = open; }, [open, onClose]);
  const choose = (id: string) => { if (onSelect(id) !== "stay") setOpen(false); };
  function onKey(e: KeyboardEvent) {
    if (e.key === "Escape") { setOpen(false); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setActive((i) => (i + 1) % options.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((i) => (i - 1 + options.length) % options.length); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(options[active].id); }
  }

  return (
    <div className="dropdown" ref={root}>
      <button type="button" className={variant === "field" ? "dd-field" : "btn btn-outline"} aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {trigger}<span className={`dd-caret${open ? " open" : ""}`}><Icon name="chevron" size={16} /></span>
      </button>
      {open && (
        <div className={`dropdown-menu${variant === "field" ? " field" : ""}${align === "left" ? " left" : ""}`} role="listbox" tabIndex={-1} ref={list} onKeyDown={onKey} aria-label={title}>
          {title && <div className="dd-label">{title}</div>}
          {options.map((o, i) => (
            <button type="button" key={o.id} role="option" aria-selected={o.id === value} className={`dropdown-item${i === active ? " hl" : ""}${o.id === value ? " selected" : ""}`}
              onMouseEnter={() => setActive(i)} onClick={() => choose(o.id)}>
              <span className="dd-icon adv"><Icon name={o.icon} /></span>
              <span><strong>{o.label}</strong><span className="sub">{o.blurb}</span></span>
              {o.id === value && <span className="dd-check"><Icon name="check" size={16} /></span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
