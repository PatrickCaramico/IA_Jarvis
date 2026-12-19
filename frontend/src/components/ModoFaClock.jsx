// V9.6.2: Modo Fã — relógio digital da missão. Na central: dias, horas, minutos e segundos até a sessão, barra da
// missão, nível de ameaça e o checklist (clique marca). Na tela de bloqueio (compact): só a contagem e o título,
// sem cinema nem assento (o bloqueio recebe o resumo público). Nos últimos 10 s, a contagem final ocupa o cartão.
import { useEffect, useState } from "react";
import {
  CHECKLIST, NIVEIS, checklistDone, pad, parts, phaseOf, progress, showClock, showDone, targetOf, threatLevel, whenLabel,
} from "../utils/modoFa.js";

function useNow(active) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

function Digits({ p, compact }) {
  return (
    <div className={`fa-digits${compact ? " is-compact" : ""}`} role="timer"
      aria-label={`Faltam ${p.days} dias, ${p.hours} horas e ${p.minutes} minutos`}>
      <span><b>{pad(p.days)}</b><small>{p.days === 1 ? "DIA" : "DIAS"}</small></span>
      <i>:</i>
      <span><b>{pad(p.hours)}</b><small>H</small></span>
      <i>:</i>
      <span><b>{pad(p.minutes)}</b><small>MIN</small></span>
      <i>:</i>
      <span><b>{pad(p.seconds)}</b><small>S</small></span>
    </div>
  );
}

export function ModoFaMini({ st }) {
  const on = Boolean(st?.ativo);
  const now = useNow(on);
  if (!showClock(st, now)) return null;
  const p = parts(targetOf(st), now);
  return (
    <div className={`fa-mini fa-${phaseOf(p)}`} aria-label="Contagem do Modo Fã">
      <span className="fa-mini-tag">◈ MISSÃO · {st.titulo}</span>
      {p.done ? <strong className="fa-now">A MISSÃO COMEÇOU</strong> : <Digits p={p} compact />}
    </div>
  );
}

export default function ModoFaClock({ st, onToggleCheck, onOff }) {
  const on = Boolean(st?.ativo);
  const now = useNow(on);
  if (!showClock(st, now)) return null;
  const p = parts(targetOf(st), now);
  const phase = phaseOf(p);
  const level = p.done ? 5 : threatLevel(p.ms);
  const pct = progress(st, now);
  const done = checklistDone(st);
  const place = [st.cinema, st.sala && `sala ${st.sala}`, st.assento && `assento ${st.assento}`].filter(Boolean).join(" · ");

  return (
    <section className={`fa-card fa-${phase}`} aria-label="Modo Fã: contagem da missão">
      <header className="fa-head">
        <span className="fa-tag">◈ MODO FÃ · MISSÃO</span>
        {onOff && <button type="button" className="fa-x" onClick={onOff} title="Desligar o Modo Fã" aria-label="Desligar o Modo Fã">✕</button>}
      </header>
      <h3 className="fa-title">{st.titulo}</h3>
      {/* V9.6.2: faixa de runas antigas sob o título (só aparece no tema Doomsday) */}
      <div className="fa-runeband" aria-hidden="true">ᚠ ᚢ ᚦ ᚨ ᚱ ᚲ ◈ ᚷ ᚹ ᚺ ᚾ ᛁ ᛃ ◈ ᛇ ᛈ ᛉ ᛊ ᛏ ᛒ</div>
      {phase === "final" ? (
        <strong className="fa-final" aria-live="assertive">{Math.max(1, p.seconds)}</strong>
      ) : p.done ? (
        <strong className="fa-now">A MISSÃO COMEÇOU · BOM FILME</strong>
      ) : (
        <Digits p={p} />
      )}
      <p className="fa-when">{whenLabel(st)}{place ? ` · ${place}` : ""}</p>

      <div className="fa-bar" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100} aria-label="Progresso da missão">
        <span style={{ transform: `scaleX(${pct / 100})` }} />
      </div>

      <div className="fa-threat" aria-label={`Nível de ameaça: ${NIVEIS[level - 1]}`}>
        <span className="fa-threat-label">AMEAÇA</span>
        <span className="fa-threat-meter">
          {NIVEIS.map((n, i) => <i key={n} className={i < level ? "is-on" : ""} />)}
        </span>
        <b>{NIVEIS[level - 1].toUpperCase()}</b>
      </div>

      <div className="fa-check" aria-label={`Checklist da sessão: ${done} de ${CHECKLIST.length}`}>
        {CHECKLIST.map(([k, label]) => {
          const ok = Boolean(st.checklist?.[k]);
          return (
            <button key={k} type="button" className={`fa-chip${ok ? " is-ok" : ""}`} aria-pressed={ok}
              disabled={!onToggleCheck} onClick={() => onToggleCheck?.(k, !ok)}>
              {ok ? "✓ " : ""}{label}
            </button>
          );
        })}
      </div>
    </section>
  );
}

// V9.6.3: pós-sessão. Depois do "já assisti", a central mostra por 24 h a missão cumprida, a nota e o que achou.
export function ModoFaDone({ st }) {
  const now = new Date();
  if (!showDone(st, now)) return null;
  const nota = typeof st.nota === "number" ? st.nota : null;
  return (
    <section className="fa-card fa-done" aria-label="Modo Fã: missão cumprida">
      <header className="fa-head"><span className="fa-tag">◈ MISSÃO CUMPRIDA</span></header>
      <h3 className="fa-title">{st.titulo}</h3>
      <p className="fa-when">{whenLabel(st)}{st.cinema ? ` · ${st.cinema}` : ""}</p>
      {nota !== null ? (
        <div className="fa-nota" aria-label={`Nota ${nota} de 10`}>
          <b>{nota}</b><small>/10</small>
          <span className="fa-nota-bar" aria-hidden="true">
            {Array.from({ length: 10 }, (_, i) => <i key={i} className={i < nota ? "is-on" : ""} />)}
          </span>
        </div>
      ) : (
        <p className="fa-hint">Que nota o senhor dá? Diga “nota 9”.</p>
      )}
      {st.impressao ? <p className="fa-impressao">“{st.impressao}”</p> : null}
    </section>
  );
}
