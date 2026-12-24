import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../utils/api.js";
import { horaCurta, resumoDosAvisos, tituloDoResumo } from "../utils/avisosCelular.js";
import { IS_JARVIS_APP } from "../utils/device.js";

// V9.6.3 (mobile): tocar numa notificação abre o próprio aviso (antes, a tela inicial), e ao abrir o app aparece um resumo do
// que chegou e não tocou. Só com a central liberada: na tela de bloqueio nada disso aparece.
const naNuvem = () => document.documentElement.dataset.cloud === "1";
const chave = (oque) => `jarvis.avisos.${naNuvem() ? "nuvem" : "pc"}.${oque}`;
const ler = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
const gravar = (k, v) => { try { localStorage.setItem(k, String(v)); } catch { /* sem armazenamento */ } };

function Aviso({ a, onPedir }) {
  return (
    <li>
      <p className={a.importante ? "cst-estado is-pendente" : "cst-estado"}>{a.titulo} <small>{horaCurta(a.quando)}</small></p>
      {a.corpo && <p>{a.corpo}</p>}
      {a.pedir?.frase && <div className="cst-acoes"><button type="button" onClick={() => onPedir(a.pedir.frase)}>{a.pedir.rotulo}</button></div>}
    </li>
  );
}

export default function AvisosDoCelular({ pronto, onPedir }) {
  const [tocado, setTocado] = useState(null);
  const [resumo, setResumo] = useState([]);
  const [aberto, setAberto] = useState(false);
  const prontoRef = useRef(pronto);
  prontoRef.current = pronto;

  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    const onAviso = (e) => setTocado({ ...e.detail, importante: true });
    window.addEventListener("jarvis-app-aviso", onAviso);
    return () => window.removeEventListener("jarvis-app-aviso", onAviso);
  }, []);

  const buscar = useCallback(async () => {
    const [id, visto] = [ler(chave("id")), Number(ler(chave("visto"))) || 0];
    try {
      const r = await api(`/api/celular/avisos?desde=${id ?? -1}`);
      // a fila do PC recomeçou do zero: conta dali em diante, sem repetir tudo
      gravar(chave("id"), r.ultimo ?? -1);
      const novos = resumoDosAvisos(r.itens, visto);
      if (novos.length) setResumo((antes) => [...novos, ...antes.filter((a) => !novos.some((n) => n.id === a.id))].slice(0, 30));
    } catch { /* sem PC agora: o resumo vem na próxima vez */ }
  }, []);

  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    try { window.JarvisApp?.setCentral?.(Boolean(pronto)); } catch { /* app antigo */ }
    if (!pronto) return undefined;
    buscar();
    // o que chega com a central à vista já aparece nela: o resumo é só do que veio com o app fechado
    const onVisivel = () => {
      if (document.hidden) gravar(chave("visto"), Date.now());
      else if (prontoRef.current) buscar();
    };
    document.addEventListener("visibilitychange", onVisivel);
    return () => document.removeEventListener("visibilitychange", onVisivel);
  }, [pronto, buscar]);

  if (!pronto || (!tocado && !resumo.length)) return null;
  const outros = resumo.filter((a) => !tocado || a.titulo !== tocado.titulo || a.corpo !== tocado.corpo);
  const fechar = () => { setTocado(null); setAberto(false); setResumo([]); };
  const pedir = (frase) => { fechar(); onPedir(frase); };
  if (!tocado && !aberto) {
    return createPortal(
      <div className="avc-pill" role="status">
        <button type="button" onClick={() => setAberto(true)}>{tituloDoResumo(outros.length)}</button>
        <button type="button" aria-label="Dispensar os avisos" onClick={fechar}>✕</button>
      </div>, document.body);
  }
  return createPortal(
    <div className="cst-fundo" onClick={fechar}>
      <section className="cst" role="dialog" aria-modal="true" aria-label="Avisos" onClick={(e) => e.stopPropagation()}>
        <div className="cst-topo"><h2>{tocado ? "Aviso" : "Avisos"}</h2><button type="button" onClick={fechar}>Fechar</button></div>
        <ul>{(tocado ? [tocado] : outros).map((a) => <Aviso key={a.id} a={a} onPedir={pedir} />)}</ul>
        {tocado && outros.length > 0 && <button type="button" className="avc-mais" onClick={() => { setTocado(null); setAberto(true); }}>Ver mais {outros.length}</button>}
      </section>
    </div>, document.body);
}
