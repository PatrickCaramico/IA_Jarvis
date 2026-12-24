import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../utils/api.js";
import { abrirJanela, fecharJanela, horaCurta, janelaAoIniciar, resumoDosAvisos, tituloDoResumo } from "../utils/avisosCelular.js";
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
      {a.pedir?.frase && <div className="cst-acoes"><button type="button" onClick={() => onPedir(a)}>{a.pedir.rotulo}</button></div>}
    </li>
  );
}

const lerLidos = () => { try { return JSON.parse(ler(chave("lidos")) || "[]"); } catch { return []; } };
const janelas = () => ler(chave("vista")) || "";

export default function AvisosDoCelular({ pronto, onPedir }) {
  const [tocado, setTocado] = useState(null);
  const [resumo, setResumo] = useState([]);
  const [aberto, setAberto] = useState(false);
  const [dono, setDono] = useState(false); // o PC confirma: não é visita, modo família nem outro perfil
  const ultimo = useRef(null);
  const prontoRef = useRef(pronto);
  prontoRef.current = pronto;

  const buscar = useCallback(async () => {
    const id = ler(chave("id"));
    try {
      let r = await api(`/api/celular/avisos?desde=${id ?? -1}`);
      if (Number(r.ultimo) < Number(id)) r = await api("/api/celular/avisos?desde=0"); // a fila recomeçou do zero
      setDono(r.dono === true);
      if (r.dono !== true) { setResumo([]); setTocado(null); return; }
      ultimo.current = r.ultimo ?? -1;
      if (id === null) gravar(chave("id"), ultimo.current); // primeira vez: conta daqui em diante
      // o ponto de leitura só anda quando o senhor lê ou dispensa: antes andava ao abrir o app, e o resumo se perdia
      setResumo(resumoDosAvisos(r.itens, janelas(), lerLidos()));
    } catch { /* sem PC agora: o resumo vem na próxima vez */ }
  }, []);

  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    const onAviso = (e) => {
      setTocado({ importante: true, ...e.detail });
      if (prontoRef.current) buscar();
    };
    window.addEventListener("jarvis-app-aviso", onAviso);
    return () => window.removeEventListener("jarvis-app-aviso", onAviso);
  }, [buscar]);

  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    try { window.JarvisApp?.setCentral?.(Boolean(pronto)); } catch { /* app antigo */ }
    if (!pronto) return undefined;
    // o que chega com a central à vista já aparece nela: o resumo é só do que veio com o app fechado
    const abrir = () => { gravar(chave("vista"), abrirJanela(janelas(), Date.now())); buscar(); };
    const fechar = () => gravar(chave("vista"), fecharJanela(janelas(), Date.now()));
    gravar(chave("vista"), janelaAoIniciar(janelas()));
    if (!document.hidden) abrir();
    const onVisivel = () => (document.hidden ? fechar() : abrir());
    document.addEventListener("visibilitychange", onVisivel);
    return () => {
      document.removeEventListener("visibilitychange", onVisivel);
      fechar();
    };
  }, [pronto, buscar]);

  if (!pronto || !dono || (!tocado && !resumo.length)) return null;
  // o aviso tocado vem do app com a origem na frente ("pc-12")
  const doTocado = (a) => tocado?.id && String(tocado.id).split("-").pop() === a.id;
  const outros = resumo.filter((a) => !doTocado(a));
  const lerUm = (id) => {
    gravar(chave("lidos"), JSON.stringify([...lerLidos(), id].slice(-60)));
    setResumo((r) => r.filter((a) => a.id !== id));
  };
  const dispensar = () => {
    if (ultimo.current !== null) gravar(chave("id"), ultimo.current);
    gravar(chave("lidos"), "[]");
    setTocado(null);
    setAberto(false);
    setResumo([]);
  };
  const fechar = () => {
    if (!tocado) { dispensar(); return; }
    resumo.filter(doTocado).forEach((a) => lerUm(a.id));
    setTocado(null); // o resto do resumo continua esperando
  };
  const pedir = (a) => {
    if (tocado) fechar();
    else { lerUm(a.id); setAberto(false); }
    onPedir(a.pedir.frase);
  };
  if (!tocado && !aberto) {
    return createPortal(
      <div className="avc-pill" role="status">
        <button type="button" onClick={() => setAberto(true)}>{tituloDoResumo(outros.length)}</button>
        <button type="button" aria-label="Dispensar os avisos" onClick={dispensar}>✕</button>
      </div>, document.body);
  }
  return createPortal(
    <div className="cst-fundo" onClick={fechar}>
      <section className="cst" role="dialog" aria-modal="true" aria-label="Avisos" onClick={(e) => e.stopPropagation()}>
        <div className="cst-topo"><h2>{tocado ? "Aviso" : "Avisos"}</h2><button type="button" onClick={fechar}>Fechar</button></div>
        {tocado?.expirou ? <p>Esse aviso já expirou neste celular. Os avisos ficam aqui por 3 dias; os mais antigos estão no resumo do PC.</p>
          : <ul>{(tocado ? [tocado] : outros).map((a) => <Aviso key={a.id} a={a} onPedir={pedir} />)}</ul>}
        {tocado && outros.length > 0 && <button type="button" className="avc-mais" onClick={() => { fechar(); setAberto(true); }}>Ver mais {outros.length}</button>}
      </section>
    </div>, document.body);
}
