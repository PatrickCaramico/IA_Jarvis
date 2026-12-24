// V9.6.2: pílula do timer sempre à vista (central, Modo Desk e bloqueio). Contas em utils/timerPill.js.
import { useCallback, useEffect, useState } from "react";
import { MAX_SHOWN, fmtLeft, isUrgent, liveLeft, orderTimers, progress } from "../utils/timerPill.js";
import "../timer-pill.css";
import { startPolling } from "../utils/polling.js";

/** Lê /api/timers (público) de tempos em tempos e conta segundo a segundo entre as leituras. */
export function useTimers(api, everyMs = 4000) {
  const [state, setState] = useState({ timers: [], at: Date.now() });
  const [now, setNow] = useState(Date.now());
  const load = useCallback(() => {
    api("/api/timers").then((d) => setState({ timers: Array.isArray(d?.timers) ? d.timers : [], at: Date.now() }))
      .catch(() => {});
  }, [api]);
  useEffect(() => {
    const parar = startPolling(load, everyMs);
    const onFocus = () => load();
    window.addEventListener("focus", onFocus);
    return () => {
      parar();
      window.removeEventListener("focus", onFocus);
    };
  }, [load, everyMs]);
  const running = state.timers.length > 0;
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [running]);
  return { ...state, now, reload: load, setState };
}

export default function TimerPill({ api, variant = "hud", controls = false }) {
  const { timers, at, now, setState } = useTimers(api);
  const [hover, setHover] = useState(false);
  if (!timers.length) return null;
  const ordered = orderTimers(timers);
  const shown = ordered.slice(0, MAX_SHOWN);
  const act = (id, acao) => {
    api(`/api/timers/${id}/${acao}`, { method: "POST" })
      .then((d) => setState({ timers: Array.isArray(d?.timers) ? d.timers : [], at: Date.now() }))
      .catch(() => {});
  };
  return (
    <div className={`tp tp-${variant}`} role="status" aria-live="off" aria-label="Timers"
      onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}>
      {shown.map((t) => {
        const left = liveLeft(t, at, now);
        const urgent = isUrgent(left, t.paused);
        return (
          <div key={t.id} className={`tp-item${urgent ? " is-urgent" : ""}${t.paused ? " is-paused" : ""}${left === 0 ? " is-done" : ""}`}
            style={{ "--tp-p": progress(left, t.total_seconds) }}>
            <span className="tp-ico" aria-hidden="true">{t.paused ? "⏸" : "⏱"}</span>
            <b className="tp-time">{fmtLeft(left)}</b>
            {t.label && <span className="tp-label">{t.label}</span>}
            {controls && (hover || t.paused) && (
              <span className="tp-ctl">
                <button type="button" onClick={() => act(t.id, t.paused ? "continuar" : "pausar")}
                  aria-label={t.paused ? "Continuar o timer" : "Pausar o timer"} title={t.paused ? "Continuar" : "Pausar"}>
                  {t.paused ? "▶" : "❚❚"}
                </button>
                <button type="button" onClick={() => act(t.id, "somar")} aria-label="Mais 1 minuto" title="Mais 1 minuto">+1</button>
                <button type="button" onClick={() => act(t.id, "cancelar")} aria-label="Cancelar o timer" title="Cancelar">✕</button>
              </span>
            )}
            <i className="tp-bar" aria-hidden="true" />
          </div>
        );
      })}
      {ordered.length > MAX_SHOWN && <span className="tp-more">+{ordered.length - MAX_SHOWN}</span>}
    </div>
  );
}
