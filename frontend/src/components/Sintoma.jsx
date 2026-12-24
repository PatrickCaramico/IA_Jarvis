import { useState } from "react";
import { DESDE, HORAS_REVER, PERGUNTA, doisLados, lados, nomes, podeDoisLados, resumoDor, temHolograma } from "../utils/diarioSaude.js";
import CorpoHolo, { EscalaDor } from "./CorpoHolo.jsx";
import Escreve from "./ui/Escreve.jsx";

// V9.6.3 (Modo Sintoma): uma pergunta por vez, tudo pode ser pulado. O corpo em holograma só aparece quando o sintoma tem lugar.
export function Socorro({ texto }) {
  return <div className="ds-socorro" role="alert"><b>AJUDA AGORA</b><p>{texto}</p><a href="tel:192">LIGAR 192 · SAMU</a></div>;
}

function Comparacao({ c }) {
  return c ? <div className="ds-compara"><b>{c.texto}</b><small>{c.fonte}</small></div> : null;
}

function Fecho({ dados, pedir }) {
  return (
    <div className="ds-sugestao">
      <p className="ds-ok" role="status">Anotado. Fica cifrado, só neste PC.</p>
      <Comparacao c={dados.comparacao} />
      <p>Se quiser, posso lembrar de rever. Pergunto só com o senhor livre, sem dizer o assunto.{dados.rever && ` Já combinamos às ${dados.rever}: escolher outro horário troca esse por este.`}</p>
      <div className="ds-linha">{HORAS_REVER.map((h) => <button key={h} type="button" className="lgw-btn" onClick={() => pedir("/rever", { horas: h })}>EM {h} HORAS</button>)}</div>
      <div className="ds-linha">
        {dados.fecho.consulta ? <b>✓ Anotado para a consulta</b> : <button type="button" className="lgw-btn" onClick={() => pedir("/fecho/consulta", {})}>ANOTAR PARA A CONSULTA</button>}
        <button type="button" className="lgw-btn is-sim" onClick={() => pedir("/fecho/pronto", {})}>PRONTO</button>
      </div>
    </div>
  );
}

function Escolha({ dados, mudar, cancelar, doCheckin }) {
  return (
    <>
      <h3>O que o senhor está sentindo?</h3>
      <div className="ds-estados">
        {dados.tipos.map((t) => <button key={t.id} type="button" onClick={() => mudar({ tipo: t.id })}>{t.nome}</button>)}
        {doCheckin && <button type="button" className="is-nao" onClick={cancelar}>nenhum sintoma</button>}
      </div>
    </>
  );
}

function Pergunta({ s, tipo, dados, mudar, varios, setVarios }) {
  const pular = (campos) => <button type="button" className="lgw-btn" onClick={() => mudar(campos)}>PULAR</button>;
  const titulo = s.passo === "tomou" ? tipo.pergunta : PERGUNTA[s.passo];
  return (
    <>
      <h3 aria-live="polite">{titulo}</h3>
      {s.passo === "qual" && <><Escreve rotulo="Em poucas palavras" limite={60} onEnviar={(qual) => mudar({ qual })} /><div className="ds-linha">{pular({ qual: "" })}</div></>}
      {tipo.nivel && ["nivel", "confirmar"].includes(s.passo) && <EscalaDor valor={s.nivel} onEscolher={(nivel) => mudar({ nivel })} />}
      {s.passo === "nivel" && <div className="ds-linha">{pular({ pulou: "nivel" })}</div>}
      {s.passo === "lado" && (
        <div className="ds-linha">
          {lados(s).map(([nome, regioes]) => <button key={nome} type="button" className="lgw-btn" onClick={() => mudar({ regioes })}>{nome}</button>)}
          {pular({ pulou: "lado" })}
        </div>
      )}
      {temHolograma(s) && s.passo !== "lado" && (
        <div className="ds-linha">
          {s.passo !== "confirmar" && <b className="ds-onde">{nomes(s.regioes, dados.regioes) || "Nenhum lugar marcado"}</b>}
          {podeDoisLados(s.regioes) && <button type="button" className="lgw-btn" onClick={() => mudar({ regioes: doisLados(s.regioes) })}>DOS DOIS LADOS</button>}
          <button type="button" className="lgw-btn" aria-pressed={varios} onClick={() => setVarios(!varios)}>{varios ? "✓ " : ""}MAIS DE UM LUGAR</button>
          <button type="button" className="lgw-btn" onClick={() => mudar({ regioes: ["corpo"] })}>CORPO TODO</button>
          {s.passo === "onde" && pular({ pulou: "onde" })}
        </div>
      )}
      {s.passo === "desde" && (
        <>
          <div className="ds-linha">{DESDE.map((d) => <button key={d} type="button" className="lgw-btn" onClick={() => mudar({ desde: d })}>{d.toUpperCase()}</button>)}{pular({ desde: "" })}</div>
          <Escreve rotulo="Ou escreva desde quando" limite={80} onEnviar={(desde) => mudar({ desde })} />
        </>
      )}
      {s.passo === "tomou" && (
        <>
          <div className="ds-linha">{tipo.id === "dor" && <button type="button" className="lgw-btn" onClick={() => mudar({ tomou: "não" })}>NÃO</button>}{pular({ tomou: "" })}</div>
          <Escreve key="contexto" rotulo="Uma frase basta" limite={80} onEnviar={(tomou) => mudar({ tomou })} />
        </>
      )}
    </>
  );
}

export default function Sintoma({ dados, pedir, onSemSintoma }) {
  const [varios, setVarios] = useState(false);
  const s = dados.dor;
  const mudar = (campos) => pedir("/dor", campos);
  const cancelar = async () => { const doCheckin = s?.checkin; if (await pedir("/dor/cancelar", {}) && doCheckin) onSemSintoma?.(); };
  const tipo = dados.tipos.find((t) => t.id === s?.tipo);
  const corpo = temHolograma(s);
  const fechando = !s && dados.fecho && !dados.sugestao; // acabou de guardar: uma decisão por vez
  return (
    <div className={`ds-dor${corpo ? "" : " is-simples"}`}>
      {corpo && <CorpoHolo marcadas={s.regioes} nivel={s.nivel} regioes={dados.regioes} varios={varios} onMudar={(regioes) => mudar({ regioes })} />}
      <div className="ds-lado">
        {dados.emergencia && <Socorro texto={dados.emergencia} />}
        {dados.sugestao && (
          <div className="ds-sugestao">
            <p>Notei que {dados.sugestao.motivo}. Vale conversar com um profissional de saúde. Quer que eu anote para a consulta?</p>
            <div className="ds-linha">
              <button type="button" className="lgw-btn is-sim" onClick={() => pedir("/consulta", { sim: true, id: dados.sugestao.id })}>ANOTAR</button>
              <button type="button" className="lgw-btn" onClick={() => pedir("/consulta", { sim: false, id: dados.sugestao.id })}>NÃO, OBRIGADO</button>
            </div>
          </div>
        )}
        {fechando && <Fecho dados={dados} pedir={pedir} />}
        {dados.rever && (
          <div className="ds-linha"><span className="ds-nota">Combinado: pergunto de novo às {dados.rever}.</span>
            <button type="button" className="lgw-btn" onClick={() => pedir("/rever", null, "DELETE")}>NÃO PRECISA MAIS</button></div>
        )}
        {!tipo && !fechando && <Escolha dados={dados} mudar={mudar} cancelar={cancelar} doCheckin={s?.checkin} />}
        {tipo && <Pergunta key={s.passo} s={s} tipo={tipo} dados={dados} mudar={mudar} varios={varios} setVarios={setVarios} />}
        {tipo && <dl className="ds-resumo">{resumoDor(s, dados.regioes, tipo).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
        {s?.passo === "confirmar" && <Comparacao c={dados.comparacao} />}
        {tipo && (
          <div className="ds-linha">
            {s.passo === "confirmar" && <button type="button" className="lgw-btn is-sim" onClick={() => pedir("/dor/salvar", {})}>É ISSO, ANOTAR</button>}
            <button type="button" className="lgw-btn" onClick={() => mudar({ tipo: s.tipo === "dor" ? "outro" : "dor" })}>{s.tipo === "dor" ? "NÃO É DOR" : "É DOR"}</button>
            <button type="button" className="lgw-btn" onClick={cancelar}>NÃO ANOTAR</button>
          </div>
        )}
        <p className="ds-nota">Por voz: “Jarvis, sintoma”, “Jarvis, seis”, “Jarvis, pular”. Eu anoto o que o senhor conta; não digo a causa nem indico remédio.</p>
      </div>
    </div>
  );
}
