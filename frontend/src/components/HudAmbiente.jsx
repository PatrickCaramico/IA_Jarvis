import { useEffect, useState } from "react";
import { api } from "../utils/api.js";
import { startPolling } from "../utils/polling.js";
import { OFFLINE_MS, POLL_MS, clock, elapsed, eventWhen, heldText, left, matchLine, split } from "../utils/hudAmbiente.js";
import MicStatus from "./MicStatus.jsx";
import "../hud-ambiente.css";

// V9.6.3: HUD do segundo monitor. Tela ambiente: relógio grande, um assunto por vez e nada piscando.
// O contexto (livre, foco, gravação, jogo, noite) e o que pode aparecer vêm prontos do backend (/api/hud).

function Placar({ b, now }) {
  return (
    <>
      <div className="hudx-teams">
        <span>{b.casa}</span>
        <b>{b.gols ? `${b.gols[0]} × ${b.gols[1]}` : "×"}</b>
        <span>{b.fora}</span>
      </div>
      <small>{matchLine(b, now)}</small>
    </>
  );
}

function Principal({ b, at, now }) {
  if (b.tipo === "foco") {
    return (
      <section className="hudx-main">
        <small>{b.pausa ? "PAUSA" : "FOCO"}</small>
        {b.tarefa && <h2>{b.tarefa}</h2>}
        <div className="hudx-count">{clock(left(b.resta, at, now))}</div>
      </section>
    );
  }
  if (b.tipo === "timer") {
    return (
      <section className="hudx-main">
        <small>TIMER</small>
        {b.rotulo && <h2>{b.rotulo}</h2>}
        <div className="hudx-count">{clock(left(b.resta, at, now))}</div>
      </section>
    );
  }
  if (b.tipo === "estudio") {
    return (
      <section className="hudx-main">
        <small>{b.etapa}</small>
        <div className="hudx-count">{clock(elapsed(b.segundos, at, now))}</div>
        {b.checklist.length > 0 && <ul className="hudx-list">{b.checklist.map((x) => <li key={x}>{x}</li>)}</ul>}
        {b.clipes > 0 && (
          <ul className="hudx-list">
            <li className="hudx-dim">{b.clipes === 1 ? "1 clipe" : `${b.clipes} clipes`}</li>
            {b.marcas.map((m, i) => <li key={`${m.em}-${i}`}><b>{clock(m.em)}</b>{m.nota && ` ${m.nota}`}</li>)}
          </ul>
        )}
      </section>
    );
  }
  return <section className="hudx-main"><Placar b={b} now={now} /></section>;
}

function Pequeno({ b, now }) {
  if (b.tipo === "compromisso") return <div className="hudx-item"><small>PRÓXIMO</small><b>{b.titulo}</b><span>{eventWhen(b.em, now)}</span></div>;
  if (b.tipo === "clima") return <div className="hudx-item"><small>CLIMA</small><b>{b.temp}°</b><span>{b.texto} · {b.min}° a {b.max}°</span></div>;
  if (b.tipo === "musica") return <div className="hudx-item"><small>TOCANDO</small><b>{b.titulo}</b><span>{b.artista}</span></div>;
  if (b.tipo === "casa") return <div className="hudx-item"><small>DA CASA</small>{b.n > 0 && <b>{b.n === 1 ? "1 item na lista" : `${b.n} itens na lista`}</b>}{b.plano && <span>{b.plano}</span>}</div>;
  if (b.tipo === "avisos") return <div className="hudx-item hudx-held"><small>AVISOS</small><b>{heldText(b.n)}</b>{b.titulo && <span>{b.titulo}</span>}</div>;
  if (b.tipo === "placar") return <div className="hudx-item"><small>JOGO</small><Placar b={b} now={now} /></div>;
  return null;
}

export default function HudAmbiente({ onAbrirAbas, saindo = false }) {
  const [now, setNow] = useState(() => Date.now());
  const [hud, setHud] = useState({ at: 0, data: null });

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => startPolling(() => api("/api/hud").then((data) => setHud({ at: Date.now(), data })), POLL_MS), []);

  const { data, at } = hud;
  if (data && !data.ligado) return <div className="hudx hudx-off" aria-label="HUD apagado" />;
  const vivo = data && now - at < OFFLINE_MS;
  // sem resposta ainda, começa quase apagado: ligar a tela à noite não pode dar um clarão
  const { main, rest } = split(vivo ? data.blocos : []);
  const d = new Date(now);
  return (
    <div className={`hudx${saindo ? " hudx-out" : ""}`} data-ctx={vivo ? data.contexto : ""} data-brilho={data?.brilho || "minimo"}>
      <div className={main ? "hudx-clock hudx-clock-top" : "hudx-clock"}>
        <time>{d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</time>
        <span>{d.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" })}</span>
      </div>
      {main && <Principal b={main} at={at} now={now} />}
      {rest.length > 0 && <footer className="hudx-row">{rest.map((b) => <Pequeno key={b.tipo} b={b} now={now} />)}</footer>}
      {data && <MicStatus className="hudx-mic" mic={data.microfone} connected={Boolean(vivo)} /> /* V9.6.3: sempre à vista, com palavra e cor */}
      <nav className="hudx-nav">
        <button type="button" onClick={onAbrirAbas}>ABAS</button>
        <button
          type="button"
          onClick={() => (document.fullscreenElement ? document.exitFullscreen?.() : document.documentElement.requestFullscreen?.())}
        >
          TELA CHEIA
        </button>
      </nav>
    </div>
  );
}
