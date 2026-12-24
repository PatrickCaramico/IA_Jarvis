// V9.6.3: menu do perfil. Antes o avatar abria uma janela grande com três abas que repetia o CONTROLES e falava a cada clique;
// agora é uma lista curta, calada, com os mesmos itens do menu principal (utils/menu.js: PERFIL).
import { useEffect, useMemo, useRef, useState } from "react";
import { TELA_REMOTA } from "../utils/api.js";
import { profileMenu } from "../utils/menu.js";
import { APP_VERSION } from "../utils/version.js";
import PowerOffButton from "./PowerOffButton.jsx";

function Foto({ photoUrl, name }) {
  const [falhou, setFalhou] = useState(false);
  useEffect(() => setFalhou(false), [photoUrl]);
  return (
    <span className="grid place-items-center overflow-hidden rounded-full border border-cyan-400/80 bg-cyan-950 font-['Orbitron'] text-xs text-cyan-200"
      style={{ width: 36, height: 36, flex: "none", padding: 1 }}>
      {photoUrl && !falhou
        ? <img src={photoUrl} alt="" className="h-full w-full rounded-full object-cover" onError={() => setFalhou(true)} />
        : (name || "P")[0].toUpperCase()}
    </span>
  );
}

export default function ProfileMenu({ photoUrl, name, onRun }) {
  const [open, setOpen] = useState(false);
  const wrap = useRef(null);
  const sections = useMemo(() => profileMenu({ hide: TELA_REMOTA ? ["power"] : [], remoto: TELA_REMOTA }), []);

  useEffect(() => {
    if (!open) return undefined;
    const fora = (e) => { if (!wrap.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    window.addEventListener("pointerdown", fora);
    window.addEventListener("keydown", esc);
    return () => { window.removeEventListener("pointerdown", fora); window.removeEventListener("keydown", esc); };
  }, [open]);

  return (
    <div className="pf-wrap" ref={wrap}>
      <button type="button" className="rounded-full transition hover:scale-105" onClick={() => setOpen((v) => !v)} title={name || "Perfil"}
        aria-label="Menu do perfil" aria-haspopup="menu" aria-expanded={open}>
        <Foto photoUrl={photoUrl} name={name} />
      </button>
      {open && (
        <div className="hl-controls-panel pf-menu rounded-2xl border" role="menu" aria-label="Menu do perfil">
          <div className="pf-head"><Foto photoUrl={photoUrl} name={name} /><div><b>{name || "Senhor"}</b><small>JARVIS {APP_VERSION}</small></div></div>
          {sections.map((s) => (
            <div key={s.title}>
              <div className="qp-title">{s.title}</div>
              {s.items.map((i) => (i.key === "control:power" ? ( /* para tudo: os mesmos 2 cliques de sempre */
                <PowerOffButton key={i.key} render={({ label, title, onClick }) => (
                  <button type="button" role="menuitem" className="pf-item is-red" onClick={onClick} title={title}>
                    <span aria-hidden="true">⏻</span>{label === "⏻ DESLIGAR" ? "Desligar o JARVIS" : label.replace(/^⏻ /, "")}
                  </button>
                )} />
              ) : (
                <button key={i.key} type="button" role="menuitem" className="pf-item" title={i.sub} onClick={() => { setOpen(false); onRun(i); }}>
                  <span aria-hidden="true">{i.icon}</span>{i.label}
                </button>
              )))}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
