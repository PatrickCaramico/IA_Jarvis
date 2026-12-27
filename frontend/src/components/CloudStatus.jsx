import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { cloud, setCloudToken } from "../utils/cloudApi.js";
import { commandRow, pcState, pillText, sessionLine } from "../utils/cloudStatus.js";
import EstadoDoPc from "./EstadoDoPc.jsx";
import { startPolling } from "../utils/polling.js";

// V9.6.3 (mobile): o cartão da nuvem. Antes era um texto no topo que dizia "notebook desligado" mesmo quando só faltava
// internet, e não havia como saber se o que foi pedido fora de casa chegou ao PC.
const naNuvem = () => document.documentElement.dataset.cloud === "1";

export default function CloudStatus() {
  const [on, setOn] = useState(naNuvem);
  const [info, setInfo] = useState(null);
  const [aberto, setAberto] = useState(false);
  const [erro, setErro] = useState("");

  const limite = useRef(50);
  const load = useCallback(() => cloud(`/ops?limite=${limite.current}`).then((r) => {
    setInfo(r);
    setErro("");
  }).catch((err) => {
    if (err.status === 401) window.location.reload(); // saiu de todos: volta para o PIN
    else setErro(err.message);
  }), []);

  useEffect(() => {
    const ligar = () => setOn(true);
    window.addEventListener("jarvis-cloud-on", ligar);
    return () => window.removeEventListener("jarvis-cloud-on", ligar);
  }, []);

  useEffect(() => {
    if (!on) return undefined;
    window.addEventListener("jarvis-cloud-changed", load);
    const parar = startPolling(load, 60_000);
    return () => {
      window.removeEventListener("jarvis-cloud-changed", load);
      parar();
    };
  }, [on, load]);

  if (!on) return null;
  const sair = async (todos) => {
    if (!window.confirm(todos ? "Sair de TODOS os aparelhos que entraram pela nuvem? Cada um vai pedir o PIN de novo." : "Sair deste aparelho? O PIN da nuvem será pedido de novo.")) return;
    try {
      if (todos) await cloud("/logout-all", { method: "POST" });
    } catch (err) {
      setErro(`Ninguém foi desconectado: ${err.message}`);
      return;
    }
    setCloudToken("");
    window.location.reload();
  };
  const pill = info ? pillText(info) : { tom: "espera", texto: erro ? "NUVEM · sem internet agora" : "NUVEM · conferindo o PC" };
  const linhas = (info?.itens || []).map((c) => commandRow(c, info.agora));
  return createPortal(
    <>
      <button type="button" className={`cloud-pill is-${pill.tom}`} aria-haspopup="dialog" onClick={() => { setAberto(true); load(); }}>☁ {pill.texto}</button>
      {aberto && (
        <div className="cst-fundo" onClick={(e) => e.target === e.currentTarget && setAberto(false)}>
          <section className="cst" role="dialog" aria-modal="true" aria-label="Acesso pela nuvem">
            <div className="cst-topo"><h2>ACESSO PELA NUVEM</h2><button type="button" onClick={() => setAberto(false)}>Fechar</button></div>
            {erro && <p role="alert">{erro} O que aparece abaixo pode estar antigo.</p>}
            <EstadoDoPc />
            {info && pcState(info).estado !== "ligado" && <p>Agenda, finanças e o que mudou no PC depois da última sincronização estão desatualizados aqui.</p>}
            <p>Pela nuvem eu cuido das listas e da conversa. Para mandar no PC, abra pelo Wi-Fi de casa ou pelo Tailscale.</p>
            <h3>O QUE VOCÊ PEDIU FORA DE CASA</h3>
            {linhas.length === 0 ? <p>Nada pedido por aqui ainda. O que você mudar nas listas aparece aqui até o PC confirmar.</p> : (
              <ul>
                {linhas.map((l, i) => (
                  <li key={`${l.texto}-${i}`}>
                    <span>{l.texto}</span><span className={`cst-estado is-${l.estado}`}>{l.rotulo}</span>
                    {l.detalhe && <small>{l.detalhe}</small>}
                  </li>
                ))}
              </ul>
            )}
            {info?.total > info?.itens?.length && (
              <div className="cst-acoes"><button type="button" onClick={() => { limite.current += 50; load(); }}>Ver mais {Math.min(50, info.total - info.itens.length)}</button></div>
            )}
            {info?.falhas > 0 && (
              <div className="cst-acoes"><button type="button" onClick={() => cloud("/ops/seen", { method: "POST", body: { vistas: info.itens.filter((c) => c.estado === "falhou").map((c) => `${c.id}|${c.at}`) } }).then(load).catch((err) => setErro(err.message))}>Entendi as falhas</button></div>
            )}
            <h3>SESSÃO</h3>
            <p>{sessionLine(info?.vence)}</p>
            <div className="cst-acoes">
              <button type="button" onClick={() => sair(false)}>Sair deste aparelho</button>
              <button type="button" className="is-sair" onClick={() => sair(true)}>Sair de todos pela nuvem</button>
            </div>
          </section>
        </div>
      )}
    </>,
    document.body,
  );
}
