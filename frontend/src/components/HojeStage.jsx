// V9.6.3: tela Hoje. O reator continua no centro, o estado fica escrito logo abaixo e, embaixo, de 3 a 5 cartões com o que
// importa agora. Quem escolhe e filtra é o PC (modules/hoje.py): em visita, nada pessoal chega aqui.
import { useEffect, useState } from "react";
import { startPolling } from "../hooks/usePolling.js";
import { stateView } from "../utils/hudCenter.js";
import "../hoje.css";

export function EstadoPill({ jarvisState, listening, connected }) {
  const v = stateView({ state: jarvisState, listening, connected });
  return (
    <div className="hj-estado" data-estado={v.id} role="status">
      <span className="hj-barras" aria-hidden="true"><i /><i /><i /></span>
      <b>{v.label}</b>
    </div>
  );
}

export default function HojeStage({ api, onSay, onWrite, refresh }) {
  const [dados, setDados] = useState(null);
  const [falhou, setFalhou] = useState(false);
  const [aberto, setAberto] = useState("");
  useEffect(() => {
    let vivo = true;
    const ler = () => api("/api/hoje", { timeout: 10000 })
      .then((d) => { if (vivo) { setDados(d); setFalhou(false); } })
      .catch(() => { if (vivo) setFalhou(true); });
    const logo = setTimeout(ler, 4000); // na primeira vez, a agenda e o clima ainda estão chegando
    const parar = startPolling(ler, 60 * 1000);
    return () => { vivo = false; clearTimeout(logo); parar(); };
  }, [api, refresh]);

  const cartoes = dados?.cartoes || [];
  return (
    <section className="hj-root" aria-label="Hoje">
      {dados?.modo && <p className="hj-modo">{dados.modo.rotulo}</p>}
      <div className="hj-cartoes">
        {cartoes.map((c) => (
          <article key={c.id} className={`hj-cartao${c.urgente ? " is-urgente" : ""}${aberto === c.id ? " is-aberto" : ""}`}>
            <button type="button" onClick={() => setAberto(aberto === c.id ? "" : c.id)} aria-expanded={aberto === c.id}>
              <small><span aria-hidden="true">{c.icone}</span> {c.titulo}</small>
              <strong>{c.valor}</strong>
              {c.detalhe && <em>{c.detalhe}</em>}
            </button>
            {aberto === c.id && (
              <div className="hj-mais">
                {c.linhas.length > 0 && <ul>{c.linhas.map((l) => <li key={l}>{l}</li>)}</ul>}
                {c.pedir && <button type="button" className="hj-atalho" onClick={() => onSay(c.pedir)}>Ver tudo</button>}
              </div>
            )}
          </article>
        ))}
        {!cartoes.length && <p className="hj-vazio">{falhou ? "Não consegui ler o seu dia agora. Tento de novo em um minuto." : dados ? "Nada pendente agora." : "Lendo o seu dia…"}</p>}
      </div>
      <div className="hj-atalhos" role="group" aria-label="Atalhos">
        {(dados?.atalhos || []).map((a) => <button key={a.pedir} type="button" className="hj-atalho" onClick={() => onSay(a.pedir)}>{a.rotulo}</button>)}
        <button type="button" className="hj-atalho" onClick={onWrite}>Escrever</button>
      </div>
    </section>
  );
}
