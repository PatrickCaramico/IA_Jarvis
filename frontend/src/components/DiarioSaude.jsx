import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import useDiarioSaude from "../hooks/useDiarioSaude.js";
import useEscape from "../hooks/useEscape.js";
import { ABAS, DESDE, PERGUNTA, doisLados, nomes, podeDoisLados, resumoDor } from "../utils/diarioSaude.js";
import CorpoHolo, { EscalaDor } from "./CorpoHolo.jsx";
import AvisoPrazo from "./AvisoPrazo.jsx";
import RegistrosSaude from "./RegistrosSaude.jsx";
import ScreenHead from "./ui/ScreenHead.jsx";
import "../diario-saude.css";

// V9.6.3 (Atualização Baymax): check-in do dia, relato de dor no corpo em holograma, a semana e os registros.
// A voz só pergunta; tudo o que o senhor respondeu aparece aqui, e só é guardado depois do "É isso".
function Escreve({ rotulo, limite, onEnviar }) {
  const [texto, setTexto] = useState("");
  return (
    <form className="ds-linha" onSubmit={(e) => { e.preventDefault(); if (texto.trim()) onEnviar(texto.trim()); }}>
      <input value={texto} maxLength={limite} onChange={(e) => setTexto(e.target.value)} placeholder={rotulo} aria-label={rotulo} />
      <button type="submit" className="lgw-btn" disabled={!texto.trim()}>ANOTAR</button>
    </form>
  );
}

function Socorro({ texto }) {
  return <div className="ds-socorro" role="alert"><b>AJUDA AGORA</b><p>{texto}</p><a href="tel:192">LIGAR 192 · SAMU</a></div>;
}

function Dor({ dados, pedir }) {
  const [varios, setVarios] = useState(false);
  const [fala, setFala] = useState("");
  const dor = dados.dor || { regioes: [], nivel: null, desde: null, tomou: null, passo: "nivel", vazio: true };
  const mudar = (campos) => { setFala(""); return pedir("/dor", campos); };
  const salvar = async () => { const r = await pedir("/dor/salvar", {}); if (r) setFala("Anotado. Fica cifrado, só neste PC."); };
  const linhas = resumoDor(dor, dados.regioes);
  return (
    <div className="ds-dor">
      <CorpoHolo marcadas={dor.regioes} nivel={dor.nivel} regioes={dados.regioes} varios={varios} onMudar={(regioes) => mudar({ regioes })} />
      <div className="ds-lado">
        {dados.emergencia && <Socorro texto={dados.emergencia} />}
        {fala && <p className="ds-ok" role="status">{fala}</p>}
        {dados.sugestao && (
          <div className="ds-sugestao">
            <p>Notei que {dados.sugestao.motivo}. Vale conversar com um profissional de saúde. Quer que eu anote para a consulta?</p>
            <div className="ds-linha">
              <button type="button" className="lgw-btn is-sim" onClick={() => pedir("/consulta", { sim: true, id: dados.sugestao.id })}>ANOTAR</button>
              <button type="button" className="lgw-btn" onClick={() => pedir("/consulta", { sim: false, id: dados.sugestao.id })}>NÃO, OBRIGADO</button>
            </div>
          </div>
        )}
        <h3 aria-live="polite">{PERGUNTA[dor.passo]}</h3>
        <EscalaDor valor={dor.nivel} onEscolher={(nivel) => mudar({ nivel })} />
        <div className="ds-linha">
          <b className="ds-onde">{nomes(dor.regioes, dados.regioes) || "Nenhum lugar marcado"}</b>
          {podeDoisLados(dor.regioes) && <button type="button" className="lgw-btn" onClick={() => mudar({ regioes: doisLados(dor.regioes) })}>DOS DOIS LADOS</button>}
          <button type="button" className="lgw-btn" aria-pressed={varios} onClick={() => setVarios(!varios)}>{varios ? "✓ " : ""}MAIS DE UM LUGAR</button>
          <button type="button" className="lgw-btn" onClick={() => mudar({ regioes: ["corpo"] })}>CORPO TODO</button>
        </div>
        {dor.passo === "desde" && (
          <>
            <div className="ds-linha">{DESDE.map((d) => <button key={d} type="button" className="lgw-btn" onClick={() => mudar({ desde: d })}>{d.toUpperCase()}</button>)}
              <button type="button" className="lgw-btn" onClick={() => mudar({ desde: "" })}>PULAR</button></div>
            <Escreve rotulo="Ou escreva desde quando" limite={80} onEnviar={(desde) => mudar({ desde })} />
          </>
        )}
        {dor.passo === "tomou" && (
          <>
            <div className="ds-linha"><button type="button" className="lgw-btn" onClick={() => mudar({ tomou: "não" })}>NÃO</button>
              <button type="button" className="lgw-btn" onClick={() => mudar({ tomou: "" })}>PULAR</button></div>
            <Escreve rotulo="O que tomou" limite={80} onEnviar={(tomou) => mudar({ tomou })} />
          </>
        )}
        {linhas.length > 0 && <dl className="ds-resumo">{linhas.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
        {!dor.vazio && (
          <div className="ds-linha">
            <button type="button" className="lgw-btn is-sim" disabled={dor.passo !== "confirmar"} onClick={salvar}>É ISSO, ANOTAR</button>
            <button type="button" className="lgw-btn" onClick={() => pedir("/dor/cancelar", {})}>NÃO ANOTAR</button>
          </div>
        )}
        <p className="ds-nota">Por voz: “Jarvis, seis”, “Jarvis, mais para baixo”, “Jarvis, dos dois lados”. Eu anoto o que o senhor conta; não digo a causa nem indico remédio.</p>
      </div>
    </div>
  );
}

function Checkin({ dados, pedir, irParaDor }) {
  const [fala, setFala] = useState("");
  const [socorro, setSocorro] = useState("");
  const responder = async (corpo) => {
    const r = await pedir("/checkin", corpo);
    if (!r) return;
    setSocorro(r.socorro ? r.fala : "");
    setFala(r.socorro ? "" : r.fala);
    if (corpo.estado === "com_dor") irParaDor();
  };
  if (socorro) return <Socorro texto={socorro} />;
  if (dados.checkin === "dia") {
    return (
      <div className="ds-checkin">
        <h3>Como foi seu dia?</h3>
        <Escreve rotulo="Uma frase basta" limite={200} onEnviar={(dia) => responder({ dia })} />
        <button type="button" className="lgw-btn" onClick={() => responder({ nao: true })}>PULAR</button>
      </div>
    );
  }
  const feito = ["respondido", "recusado"].includes(dados.checkin);
  return (
    <div className="ds-checkin">
      {fala && <p className="ds-ok" role="status">{fala}</p>}
      <h3>{feito ? "Por hoje é isso. Se quiser mudar a resposta, toque." : "Como você está se sentindo hoje, senhor?"}</h3>
      <div className="ds-estados">
        {dados.estados.map((e) => <button key={e.id} type="button" onClick={() => responder({ estado: e.id })}>{e.nome}</button>)}
        {!feito && <button type="button" className="is-nao" onClick={() => responder({ nao: true })}>prefiro não falar</button>}
      </div>
    </div>
  );
}

export function DiarioFechado({ pedir }) {
  const [certeza, setCerteza] = useState(false);
  return (
    <div className="ds-previa">
      <b>Este Windows não abre o diário.</b>
      <p>Ele foi cifrado em outro usuário ou em outro PC. Não mexi em nada. O senhor pode começar um novo; o arquivo antigo fica guardado ao lado.</p>
      <div className="ds-linha">{certeza
        ? <><button type="button" className="lgw-btn is-perigo" onClick={() => pedir("/recomecar", {})}>SIM, COMEÇAR UM NOVO</button><button type="button" className="lgw-btn" onClick={() => setCerteza(false)}>NÃO</button></>
        : <button type="button" className="lgw-btn" onClick={() => setCerteza(true)}>COMEÇAR UM DIÁRIO NOVO</button>}</div>
    </div>
  );
}

export default function DiarioSaude({ api, aba: pedida = "checkin", onClose }) {
  useEscape(onClose);
  const [aba, setAba] = useState(pedida);
  const { dados, erro, pedir } = useDiarioSaude(api);
  useEffect(() => { setAba(pedida); }, [pedida]);
  return createPortal(
    <div className="lgw-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section className="lgw ds" role="dialog" aria-modal="true" aria-label="Diário de saúde">
        <ScreenHead icon="♡" title="Diário de saúde" sub="Só o que o senhor conta. Cifrado neste PC, sem IA." onClose={onClose}>
          <div className="lgw-tabs">{ABAS.map(([id, nome]) => <button key={id} type="button" className={aba === id ? "is-on" : ""} aria-pressed={aba === id} onClick={() => setAba(id)}>{nome}</button>)}</div>
        </ScreenHead>
        {erro && <p className="ds-erro" role="alert">{erro}</p>}
        <div className="ds-corpo">
          {!dados && !erro && <p className="ds-nota">Carregando…</p>}
          {dados?.fechado && <DiarioFechado pedir={pedir} />}
          {dados && !dados.fechado && (
            <>
              <AvisoPrazo dados={dados} pedir={pedir} />
              {aba === "checkin" && <Checkin dados={dados} pedir={pedir} irParaDor={() => setAba("dor")} />}
              {aba === "checkin" && dados.resumo_semanal && <p className="ds-semana">{dados.semana}</p>}
              {aba === "dor" && <Dor dados={dados} pedir={pedir} />}
              {aba === "semana" && <><p className="ds-semana">{dados.semana}</p><p className="ds-nota">Só o que foi contado nos últimos 7 dias. Não é avaliação de saúde.</p></>}
              {aba === "registros" && <RegistrosSaude dados={dados} pedir={pedir} />}
            </>
          )}
        </div>
      </section>
    </div>,
    document.body,
  );
}
