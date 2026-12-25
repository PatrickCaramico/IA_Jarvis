// V9.6.3: tela Hoje. O reator continua no centro, o estado fica escrito logo abaixo e, embaixo, de 3 a 5 cartões com o que
// importa agora. Quem escolhe e filtra é o PC (modules/hoje.py): em visita, nada pessoal chega aqui.
import { useEffect, useRef, useState } from "react";
import { startPolling } from "../hooks/usePolling.js";
import { horaCurta } from "../utils/avisosCelular.js";
import { stateView } from "../utils/hudCenter.js";
import { umaPorVez } from "../utils/polling.js";
import { NOMES } from "../utils/festas.js";
import { FestaHoje } from "./Festa.jsx"; // V9.6.4
import "../hoje.css";

export function EstadoPill({ jarvisState, ...resto }) {
  const v = stateView({ state: jarvisState, ...resto });
  return (
    <div className="hj-estado" data-estado={v.id} role="status">
      <span className="hj-barras" aria-hidden="true"><i /><i /><i /></span>
      <b>{v.label}</b>
    </div>
  );
}

export default function HojeStage({ api, onSay, onWrite, refresh, remoto = false, temResposta = false, festa = "", onFestaOff = null, onModo = null }) {
  const [dados, setDados] = useState(null);
  const [falhou, setFalhou] = useState(false);
  const [aberto, setAberto] = useState("");
  const [lido, setLido] = useState(0);
  const lerRef = useRef(() => {});
  useEffect(() => {
    let vivo = true;
    // V9.6.3: uma leitura por vez (cada resposta do JARVIS recomeçava tudo e lia duas ou três vezes seguidas)
    const ler = umaPorVez(() => api("/api/hoje", { timeout: 10000 })
      .then((d) => { if (vivo) { setDados(d); setFalhou(false); setLido(Date.now()); } })
      .catch(() => { if (vivo) setFalhou(true); }));
    lerRef.current = ler;
    const logo = setTimeout(ler, 4000); // na primeira vez, a agenda e o clima ainda estão chegando
    const parar = startPolling(ler, 60 * 1000);
    return () => { vivo = false; clearTimeout(logo); parar(); };
  }, [api]);
  const primeira = useRef(true);
  useEffect(() => {
    if (primeira.current) { primeira.current = false; return undefined; }
    const t = setTimeout(() => lerRef.current(), 600); // a resposta muda o que está em andamento
    return () => clearTimeout(t);
  }, [refresh]);

  const modoId = dados?.modo?.id || "";
  useEffect(() => { onModo?.(modoId); }, [modoId, onModo]); // V9.6.4: com Foco, Estúdio ou partida, o tema de festas espera
  const cartoes = dados?.cartoes || [];
  return (
    <section className="hj-root" aria-label="Hoje">
      {festa && <FestaHoje festa={festa} nome={NOMES[festa]} onDesligar={dados?.acesso === "aberto" ? onFestaOff : null} />}
      {/* no Modo Gamer, o estado logo acima já diz */}
      {dados?.modo && dados.modo.id !== "gamer" && <p className="hj-modo">{dados.modo.rotulo}</p>}
      {falhou && cartoes.length > 0 && <p className="hj-velho" role="status">Não consegui atualizar agora. Isto é de {horaCurta(lido)}.</p>}
      <div className="hj-cartoes">
        {cartoes.map((c) => (
          <article key={c.id} className={`hj-cartao${c.urgente ? " is-urgente" : ""}${aberto === c.id ? " is-aberto" : ""}`}>
            <button type="button" onClick={() => setAberto(aberto === c.id ? "" : c.id)} aria-expanded={aberto === c.id}>
              <small><span aria-hidden="true">{c.icone}</span> {c.titulo}</small>
              <strong>{c.valor}</strong>
              {c.detalhe && <em>{c.detalhe}</em>}
              {c.velho && <span className="hj-velho">{c.velho}</span>}
            </button>
            {aberto === c.id && (
              <div className="hj-mais">
                {c.linhas.length > 0 && <ul>{c.linhas.map((l) => <li key={l}>{l}</li>)}</ul>}
                {c.pedir && <button type="button" className="hj-atalho" onClick={() => onSay(c.pedir)}>Ver tudo</button>}
              </div>
            )}
          </article>
        ))}
        {!cartoes.length && <p className="hj-vazio">{falhou ? "Não consegui ler o seu dia agora. Tento de novo em um minuto." : dados ? remoto ? "Nada pendente agora. Segure o microfone para falar ou toque num atalho." : "Nada pendente agora." : "Lendo o seu dia…"}</p>}
      </div>
      {/* V9.6.3 (mobile): de quando é o que está na tela. Sem resposta, diz desde quando, sem afirmar que o PC está desligado */}
      {remoto && (dados?.pc || falhou) && (
        <p className="hj-pc" role="status" data-estado={falhou ? "sem_sinal" : dados.pc.estado}>
          {falhou ? `Sem resposta do PC${lido ? ` desde ${horaCurta(lido)}` : ""}` : dados.pc.texto}
        </p>
      )}
      <div className="hj-atalhos" role="group" aria-label="Atalhos">
        {remoto && temResposta && <button type="button" className="hj-atalho" onClick={() => onSay("pode detalhar")}>Mais detalhes</button>}
        {(dados?.atalhos || []).map((a) => <button key={a.pedir} type="button" className="hj-atalho" onClick={() => onSay(a.pedir)}>{a.rotulo}</button>)}
        <button type="button" className="hj-atalho" onClick={onWrite}>Escrever</button>
      </div>
    </section>
  );
}
