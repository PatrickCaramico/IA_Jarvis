import { useEffect, useRef, useState } from "react";
import { api } from "../utils/api.js";
import useTema from "../hooks/useTema.js";
import TelaoCena from "./TelaoCena.jsx";

// V9.6.8: os cartões na segunda tela. A janela é do app do Windows (?telao=1): nasce sem poder receber o teclado e morre no
// fim. O que mostrar vem pronto de /api/telao (backend/modules/telao.py); sem resposta, a tela se esvazia.
const PASSO_MS = 500;
const JUNTO_MS = 250; // V9.6.8: lendo, o cartão troca junto com a voz (antes, até meio segundo depois)
const SAIDA_MS = 280; // tl-sai em telao.css
const SEM_PC_MS = 8000;
/** O app confirma que a janela saiu de fora da área visível. O app de antes não sabe responder: vale como sim. */
async function estaNaTela() {
  const app = window.pywebview?.api;
  if (!app?.telao_fim) return false;
  return app.telao_visivel ? Boolean(await app.telao_visivel().catch(() => false)) : true;
}
const N = Number(new URLSearchParams(window.location.search).get("telao")) || 0; // o pedido desta janela

export default function TelaoApp() {
  const [st, setSt] = useState(null);
  const saindo = useRef(false); // clicou em fechar: o que chegar durante a saída não traz os cartões de volta

  const festa = useTema(st?.tema); // V9.6.8: o mesmo papel de parede da central, seguindo o tema que estiver valendo
  useEffect(() => { document.documentElement.classList.add("is-telao"); }, []);
  useEffect(() => {
    let vivo = true;
    let t;
    let naTela = false;
    let desde = 0; // a primeira de uma série de consultas sem resposta
    // V9.6.8: um engasgo da rede não derruba os cartões. Recusa (bloqueou, visita) fecha na hora; silêncio, só se durar
    const falhou = (e) => {
      desde = desde || Date.now();
      return e?.status || Date.now() - desde > SEM_PC_MS ? { aberto: false } : null;
    };
    const ler = async () => {
      if (!naTela) naTela = await estaNaTela();
      const d = await api(`/api/telao?olhando=${N}${naTela ? "&na_tela=true" : ""}`, { timeout: 3000 }).catch((e) => falhou(e));
      if (!vivo) return;
      if (!d) { t = setTimeout(ler, PASSO_MS); return; }
      desde = 0;
      if (saindo.current && d.aberto) { t = setTimeout(ler, PASSO_MS); return; }
      setSt(d);
      if (!d.aberto) window.pywebview?.api?.telao_fim?.(N); // acabou: a janela some já, sem esperar a página da ilha
      t = setTimeout(ler, d.briefing ? JUNTO_MS : PASSO_MS);
    };
    ler();
    return () => { vivo = false; clearTimeout(t); };
  }, []);

  if (!st?.aberto) return <div className="tl" />;
  const pedir = (acao) => {
    if (saindo.current) return;
    saindo.current = true;
    setSt((s) => ({ ...s, saindo: true })); // V9.6.8: some aos poucos, e não de um quadro para o outro
    setTimeout(() => api(`/api/telao/${acao}`, { method: "POST" }).catch(() => {}).finally(() => { setSt({ aberto: false }); saindo.current = false; }), st.animado ? SAIDA_MS : 0);
  };
  const mandar = (rota) => () => { api(rota, { method: "POST" }).catch(() => {}); };
  return <TelaoCena st={st} festa={festa} onPedir={pedir} onSkip={mandar("/api/briefing/skip")}
    onContinuar={mandar("/api/briefing/continuar")} onEncerrar={mandar("/api/briefing/encerrar")} />;
}
