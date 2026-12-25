import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import useDiarioSaude from "../hooks/useDiarioSaude.js";
import useEscape from "../hooks/useEscape.js";
import { ABAS, abreSintoma, perguntaDaManha, resumoManha } from "../utils/diarioSaude.js";
import AvisoPrazo from "./AvisoPrazo.jsx";
import RegistrosSaude from "./RegistrosSaude.jsx";
import Sintoma, { Socorro } from "./Sintoma.jsx";
import Escreve from "./ui/Escreve.jsx";
import ScreenHead from "./ui/ScreenHead.jsx";
import "../diario-saude.css";

// V9.6.3 (Atualização Baymax): check-in do dia, o Modo Sintoma (Sintoma.jsx), a semana e os registros.
// A voz só pergunta; tudo o que o senhor respondeu aparece aqui, e só é guardado depois do "É isso".
function Checkin({ dados, pedir, irParaDor }) {
  const [fala, setFala] = useState("");
  const [socorro, setSocorro] = useState("");
  const responder = async (corpo) => {
    const r = await pedir("/checkin", corpo);
    if (!r) return;
    setSocorro(r.socorro ? r.fala : "");
    setFala(r.socorro ? "" : r.fala);
    if (abreSintoma(corpo.estado)) irParaDor();
  };
  if (socorro) return <Socorro texto={socorro} />;
  if (dados.manha?.passo) return <Manha dados={dados} pedir={pedir} responder={responder} />;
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

// V9.6.5: a pergunta da manhã. Nada é guardado antes do "Guardar"; "hoje não" encerra em qualquer passo.
function Manha({ dados, pedir, responder }) {
  const { manha } = dados;
  const [corrige, setCorrige] = useState(false);
  const naoQuero = <button type="button" className="lgw-btn" onClick={() => responder({ nao: true })}>HOJE NÃO</button>;
  if (manha.passo === "confirmar" && corrige) {
    const muda = async (corpo) => { await responder(corpo); setCorrige(false); };
    return (
      <div className="ds-checkin">
        <h3>O que eu corrijo, senhor?</h3>
        <div className="ds-estados" role="group" aria-label="Como dormiu">{dados.sonos.map((q) => <button key={q} type="button" aria-pressed={manha.sono === q} onClick={() => muda({ sono: q })}>dormi {q}</button>)}</div>
        <Escreve rotulo="Ontem, em uma frase" inicial={manha.ontem} limite={200} onEnviar={(ontem) => muda({ ontem })} />
        <div className="ds-linha"><button type="button" className="lgw-btn" onClick={() => setCorrige(false)}>VOLTAR</button></div>
      </div>
    );
  }
  if (manha.passo === "confirmar") {
    return (
      <div className="ds-checkin">
        <h3>É isso, senhor?</h3>
        <dl className="ds-resumo">{resumoManha(manha).map(([rotulo, valor]) => <div key={rotulo}><dt>{rotulo}</dt><dd>{valor}</dd></div>)}</dl>
        <div className="ds-linha">
          <button type="button" className="lgw-btn is-sim" onClick={() => pedir("/manha/guardar", {})}>GUARDAR</button>
          <button type="button" className="lgw-btn" onClick={() => setCorrige(true)}>CORRIGIR</button>
          <button type="button" className="lgw-btn" onClick={() => responder({ nao: true })}>NÃO GUARDAR</button>
        </div>
      </div>
    );
  }
  return (
    <div className="ds-checkin">
      <h3>{perguntaDaManha(manha)}</h3>
      {manha.passo === "sono"
        ? <div className="ds-estados">{dados.sonos.map((q) => <button key={q} type="button" onClick={() => responder({ sono: q })}>{q}</button>)}</div>
        : <Escreve rotulo="Uma frase basta" limite={200} onEnviar={(ontem) => responder({ ontem })} />}
      <div className="ds-linha"><button type="button" className="lgw-btn" onClick={() => responder({ pular: true })}>PULAR</button>{naoQuero}</div>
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
              {aba === "dor" && <Sintoma dados={dados} pedir={pedir} onSemSintoma={() => setAba("checkin")} />}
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
