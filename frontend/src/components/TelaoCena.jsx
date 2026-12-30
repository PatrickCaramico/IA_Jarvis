import { publicUrl } from "../utils/api.js";
import BriefingStage from "./BriefingStage.jsx";
import { Cenario } from "./Festa.jsx";
import "../telao.css";

/** V9.6.8: o que se vê na segunda tela. A mesma peça serve à janela de verdade (TelaoApp) e à prévia das Configurações.
 *  O fundo é o da central: as regras de .hl-root valem também para .tl-papel. */
export default function TelaoCena({ st, festa = "", onPedir, onSkip, onContinuar, onEncerrar }) {
  // clicar no fundo dispensa. V9.6.8: no cartão, não: quem achava que era para escolher um fechava o briefing sem querer
  const dispensar = (e) => { if (!e.target.closest("a, button, .bf-card, .bf-opening, .bf-head, .bf-bottom, .bf-dock, .bf-ordem")) onPedir("fechar"); };
  return (
    <main className={`tl is-${st.tipo} is-${st.lado} is-${st.forma || "cheia"}${st.animado ? " is-animado" : ""}${st.critica ? " is-critica" : ""}${st.saindo ? " is-saindo" : ""}`} onClick={dispensar}>
      <div className="tl-papel" aria-hidden="true">
        <img className="tl-escudo" src={publicUrl("/fan/palmeiras/palmeiras_shield.png")} alt="" loading="lazy" />
        <Cenario festa={festa} />
      </div>
      {st.tipo === "novidade" ? (
        <article className="tl-novidade" role="status">
          <span className="bf-label">
            <b className="tl-grau">{st.critica ? <><i aria-hidden="true">⚠</i> URGENTE</> : <><i aria-hidden="true">●</i> IMPORTANTE</>}</b> {st.titulo}
          </span>
          <p>{st.texto}</p>
          <button type="button" className="tl-x" onClick={() => onPedir("fechar")} aria-label="Fechar">✕</button>
        </article>
      ) : (
        <>
          {st.briefing ? <BriefingStage briefing={st.briefing} onSkip={onSkip} onContinuar={onContinuar} onEncerrar={onEncerrar} atalho={false} troca={st.forma === "canto" && Boolean(st.animado)} /> : <p className="tl-espera">Preparando o briefing… já começo a ler.</p>}
          <nav className="tl-acoes">
            <button type="button" className="bf-pill" onClick={() => onPedir("trazer")}>Trazer para a central</button>
            <button type="button" className="bf-pill" onClick={() => onPedir("fechar")}>Fechar</button>
          </nav>
        </>
      )}
    </main>
  );
}
