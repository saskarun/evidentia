import { createContext, ReactNode, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ChevronRight, PanelLeft, X } from "lucide-react";

/* ---- Screen: slim desktop toolbar (title left, controls right) + content ---- */
export function Screen({ title, actions, children, scroll = true, header, subtitle }: { title: string; actions?: ReactNode; children: ReactNode; scroll?: boolean; header?: ReactNode; subtitle?: string }) {
  return (
    <div className="screen">
      <header className="toolbar">
        <div className="toolbar-title"><h1>{title}</h1>{subtitle && <span>{subtitle}</span>}</div>
        {header && <div className="toolbar-mid">{header}</div>}
        <div className="toolbar-actions">{actions}</div>
      </header>
      {scroll ? <div className="scroll"><div className="page">{children}</div></div> : children}
    </div>
  );
}

/* ---- Sidebar navigation (Dia-style: floating, collapsible, keyboard shortcuts) ---- */
export function Sidebar<T extends string>({ tabs, value, onChange, collapsed, onToggle, top, bottom }: { tabs: { id: T; label: string; icon: ReactNode }[]; value: T; onChange: (t: T) => void; collapsed: boolean; onToggle: () => void; top?: ReactNode; bottom?: ReactNode }) {
  return (
    <aside className={"sidebar" + (collapsed ? " collapsed" : "")}>
      <div className="brand">
        <span className="brand-mark" aria-hidden />{!collapsed && <span className="brand-name">Evidentia</span>}
        <button className="icon-btn ghost" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title="Toggle sidebar (Ctrl+B)" onClick={onToggle}><PanelLeft size={17} /></button>
      </div>
      {top}
      <nav aria-label="Main"><div className="nav-list" role="tablist" aria-orientation="vertical">
        {tabs.map((t, i) => (
          <button key={t.id} role="tab" className="tab" aria-selected={value === t.id} aria-label={t.label} title={`${t.label} (Ctrl+${i + 1})`} onClick={() => onChange(t.id)}>
            {t.icon}{!collapsed && <><span className="tab-label">{t.label}</span><kbd>{i + 1}</kbd></>}
          </button>
        ))}
      </div></nav>
      <div className="sidebar-foot">{bottom}</div>
    </aside>
  );
}

export function Segmented<T extends string>({ options, value, onChange, full, label }: { options: { id: T; label: string }[]; value: T; onChange: (v: T) => void; full?: boolean; label?: string }) {
  return (
    <div className={"segmented" + (full ? " full" : "")} role="group" aria-label={label}>
      {options.map((o) => <button key={o.id} aria-pressed={value === o.id} onClick={() => onChange(o.id)}>{o.label}</button>)}
    </div>
  );
}

export function Switch({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button role="switch" aria-checked={checked} aria-label={label} className="switch" onClick={() => onChange(!checked)} />;
}

/* ---- Right-hand inspector drawer (keeps class names "sheet" for tests) ---- */
export function Sheet({ open, onClose, title, children, action }: { open: boolean; onClose: () => void; title: string; children: ReactNode; action?: ReactNode }) {
  const [mounted, setMounted] = useState(open), [closing, setClosing] = useState(false);
  useEffect(() => {
    if (open) { setMounted(true); setClosing(false); }
    else if (mounted) { setClosing(true); const t = setTimeout(() => { setMounted(false); setClosing(false); }, 180); return () => clearTimeout(t); }
  }, [open]); // eslint-disable-line
  useEffect(() => {
    if (!open) return;
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!mounted) return null;
  return (
    <>
      <div className={"scrim" + (closing ? " closing" : "")} onClick={onClose} />
      <aside className={"sheet" + (closing ? " closing" : "")} role="dialog" aria-modal="true" aria-label={title}>
        <div className="sheet-head"><h2>{title}</h2><span className="sheet-action">{action}</span>
          <button className="icon-btn ghost" aria-label="Done" title="Close (Esc)" onClick={onClose}><X size={17} /></button></div>
        <div className="sheet-body">{children}</div>
      </aside>
    </>
  );
}

/* ---- Grouped inset list ---- */
export function Section({ header, footer, children }: { header?: string; footer?: string; children: ReactNode }) {
  return (<section>{header && <div className="section-header">{header}</div>}<div className="group">{children}</div>{footer && <div className="section-footer">{footer}</div>}</section>);
}
export function Row({ title, sub, value, icon, onClick, children, chevron }: { title?: ReactNode; sub?: ReactNode; value?: ReactNode; icon?: ReactNode; onClick?: () => void; children?: ReactNode; chevron?: boolean }) {
  const inner = (<>{icon}<div className="grow">{title && <div className="title">{title}</div>}{sub && <div className="sub">{sub}</div>}{children}</div>{value !== undefined && <div className="value">{value}</div>}{(chevron ?? !!onClick) && <ChevronRight size={15} className="chev" />}</>);
  return onClick ? <button className="row" onClick={onClick}>{inner}</button> : <div className="row">{inner}</div>;
}

/* ---- Toast ---- */
const ToastCtx = createContext<(m: string) => void>(() => {});
export const useToast = () => useContext(ToastCtx);
export function ToastProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState<string | null>(null), t = useRef<number>(0);
  const show = useCallback((m: string) => { setMsg(m); window.clearTimeout(t.current); t.current = window.setTimeout(() => setMsg(null), 2600); }, []);
  return (<ToastCtx.Provider value={show}>{children}{msg && <div className="toast" role="status">{msg}</div>}</ToastCtx.Provider>);
}

export const Spinner = () => <div className="center"><div className="spinner" role="progressbar" aria-label="Loading" /></div>;

/* ---- polling hook ---- */
export function usePoll<T>(fn: () => Promise<T>, ms: number, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null), [err, setErr] = useState<string | null>(null);
  const ref = useRef(fn); ref.current = fn;
  const reload = useCallback(() => ref.current().then((d) => { setData(d); setErr(null); }).catch((e) => setErr(String(e.message || e))), []);
  useEffect(() => { reload(); if (!ms) return; const id = setInterval(reload, ms); return () => clearInterval(id); }, [ms, reload, ...deps]); // eslint-disable-line
  return { data, err, reload };
}
