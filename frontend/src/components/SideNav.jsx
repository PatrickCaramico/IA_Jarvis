// V9.6.3: menu lateral por intenção, com busca (utils/menu.js). Antes eram 10 telas soltas, e o resto ficava escondido no
// CONTROLES ou no Ctrl+K. O CONTROLES e o Ctrl+K continuam iguais.
import { useEffect, useMemo, useState } from "react";
import { TELA_REMOTA } from "../utils/api.js";
import { byGroup, menuItems, searchMenu } from "../utils/menu.js";
import { APP_VERSION } from "../utils/version.js";
import PowerOffButton from "./PowerOffButton.jsx";

const canCast = () => typeof window !== "undefined" && typeof window.JarvisApp?.cast === "function";

function Item({ item, active, onRun }) {
  const body = (
    <>
      <span className="snav-icon" aria-hidden="true">{item.icon}</span>
      <span className="snav-labels">
        <span className="snav-label">{item.label}</span>
        {item.sub && <span className="snav-sub">{item.sub}</span>}
      </span>
      {active && <span className="snav-active-bar" aria-hidden="true" />}
    </>
  );
  if (item.key === "control:power") { // para tudo: os mesmos 2 cliques do CONTROLES
    return (
      <PowerOffButton render={({ label, title, onClick }) => (
        <button type="button" className="snav-item cursor-pointer" onClick={onClick} title={title}>
          <span className="snav-icon" aria-hidden="true">⏻</span>
          <span className="snav-labels"><span className="snav-label">{label.replace(/^⏻ /, "")}</span><span className="snav-sub">{item.sub}</span></span>
        </button>
      )} />
    );
  }
  return (
    <button type="button" className={`snav-item cursor-pointer${active ? " snav-active" : ""}`} onClick={() => onRun(item)} aria-current={active ? "page" : undefined}>
      {body}
    </button>
  );
}

export default function SideNav({ activeSection, onRun, onClose }) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState("hoje");
  const items = useMemo(() => menuItems({ hide: [...(canCast() ? [] : ["cast"]), ...(TELA_REMOTA ? ["power"] : [])], remoto: TELA_REMOTA }), []);
  const found = query.trim() ? searchMenu(items, query) : null;

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const isActive = (i) => i.run.type === "nav" && i.run.id === activeSection;
  return (
    <>
      <div className="snav-backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="snav-root" role="navigation" aria-label="Navegação principal">
        <div className="snav-brand flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="snav-logo-ring" aria-hidden="true" />
            <div className="snav-brand-text"><strong>J.A.R.V.I.S.</strong><span>CENTRO DE CONTROLE</span></div>
          </div>
          <button type="button" onClick={onClose} className="text-cyan-400/60 hover:text-white p-1 rounded hover:bg-cyan-500/20 transition-colors text-sm cursor-pointer" title="Fechar menu (Esc)" aria-label="Fechar menu">✕</button>
        </div>
        <input type="search" className="snav-search" value={query} onChange={(e) => setQuery(e.target.value)} autoFocus
          onKeyDown={(e) => { if (e.key === "Enter" && found?.[0] && found[0].key !== "control:power") onRun(found[0]); }}
          placeholder="Buscar uma função" aria-label="Buscar uma função" />
        <nav className="snav-list">
          {found && found.map((i) => <Item key={i.key} item={i} active={isActive(i)} onRun={onRun} />)}
          {found && !found.length && <p className="snav-empty">Nada com esse nome. No Ctrl+K dá para perguntar ao JARVIS.</p>}
          {!found && byGroup(items).map((g) => (
            <section key={g.id}>
              <button type="button" className="snav-group" aria-expanded={open === g.id} onClick={() => setOpen(open === g.id ? "" : g.id)}>
                <span aria-hidden="true">{g.icon}</span><b>{g.label}</b><i aria-hidden="true">{open === g.id ? "▾" : "▸"}</i>
              </button>
              {open === g.id && g.items.map((i) => <Item key={i.key} item={i} active={isActive(i)} onRun={onRun} />)}
            </section>
          ))}
        </nav>
        <div className="snav-footer">
          <button type="button" className="snav-close" onClick={onClose}>◀ FECHAR</button>
          <span className="snav-version">v{APP_VERSION}</span>
        </div>
      </aside>
    </>
  );
}
