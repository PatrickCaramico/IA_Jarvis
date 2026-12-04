import { useEffect, useState } from "react";
import {
  ACTION_LABELS, COMMANDS, actionsFor, badgeOf, headline, isLive, mergeMission, progress, shouldHide, stepMark,
} from "../utils/mission.js";

// V9.6.2: cartão MISSÃO. O PC manda {type: "mission", mission} a cada passo (backend/core/missions/runner.py).
// Mostra os passos numerados com o selo (🔵 consulta, 🟡 ação, 🔴 precisa de "sim"), o progresso ao vivo
// (✓ ⏳ ✕) e os botões PAUSAR/CONTINUAR e CANCELAR, que mandam a mesma frase que o usuário diria.
export default function MissionCard({ onCommand }) {
  const [mission, setMission] = useState(null);
  const [finishedAt, setFinishedAt] = useState(0);
  const [open, setOpen] = useState(true);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    const on = (e) => {
      if (e.detail?.type !== "mission") return;
      setMission((cur) => {
        const next = mergeMission(cur, e.detail.mission);
        if (next !== cur && next?.id !== cur?.id) setOpen(true);
        return next;
      });
    };
    window.addEventListener("jarvis_ws_event", on);
    return () => window.removeEventListener("jarvis_ws_event", on);
  }, []);

  useEffect(() => {
    if (mission && !isLive(mission)) setFinishedAt((t) => t || Date.now());
    else setFinishedAt(0);
  }, [mission?.id, mission?.status]);

  useEffect(() => {
    if (!finishedAt) return undefined;
    const id = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(id);
  }, [finishedAt]);

  if (!mission || shouldHide(mission, finishedAt, now)) return null;
  const prog = progress(mission);
  const live = isLive(mission);
  const actions = actionsFor(mission);

  return (
    <section className={`mission-card is-${mission.status}`} aria-live="polite" aria-label="Missão do JARVIS">
      <header className="mission-head">
        <button type="button" className="mission-toggle" onClick={() => setOpen((v) => !v)}
          aria-expanded={open} title={open ? "Recolher" : "Mostrar os passos"}>
          <span className="mission-tag">MISSÃO</span>
          <span className="mission-title">{String(mission.titulo || "Missão").slice(0, 60)}</span>
        </button>
        <span className="mission-state">{headline(mission)}</span>
        {!live && (
          <button type="button" className="mission-close" onClick={() => setMission(null)} aria-label="Fechar">×</button>
        )}
      </header>
      <div className="mission-bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={prog.pct}>
        <i style={{ transform: `scaleX(${prog.pct / 100})` }} />
      </div>
      <div className="mission-count">{prog.text} passos</div>
      {open && (
        <ol className="mission-steps">
          {mission.passos.map((s) => {
            const mark = stepMark(s);
            const badge = badgeOf(s.permissao);
            return (
              <li key={s.n} className={`mission-step tone-${mark.tone}`}>
                <span className="mission-mark" aria-label={mark.label}>{mark.mark}</span>
                <div className="mission-body">
                  <div className="mission-line">
                    <span className="mission-badge" title={badge.label} aria-label={badge.label}>{badge.icon}</span>
                    <span className="mission-step-title">{String(s.titulo || "").slice(0, 60)}</span>
                    {s.alternativa ? <span className="mission-alt">alternativa</span> : null}
                  </div>
                  {s.nota || s.porque ? (
                    <div className="mission-note">{String(s.nota || s.porque).slice(0, 160)}</div>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      {!live && mission.relatorio ? <p className="mission-report">{mission.relatorio}</p> : null}
      {actions.length > 0 && (
        <div className="mission-actions">
          {actions.map((a) => (
            <button key={a} type="button" className={`mission-btn btn-${a}`} onClick={() => onCommand?.(COMMANDS[a])}>
              {ACTION_LABELS[a]}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
