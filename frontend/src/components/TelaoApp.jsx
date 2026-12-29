import { useEffect, useState } from "react";
import { api } from "../utils/api.js";
import useTema from "../hooks/useTema.js";
import TelaoCena from "./TelaoCena.jsx";

// V9.6.8: os cartões na segunda tela. A janela é do app do Windows (?telao=1): nasce sem poder receber o teclado e morre no
// fim. O que mostrar vem pronto de /api/telao (backend/modules/telao.py); sem resposta, a tela se esvazia.
const PASSO_MS = 500;
const JUNTO_MS = 250; // V9.6.8: lendo, o cartão troca junto com a voz (antes, até meio segundo depois)
const N = Number(new URLSearchParams(window.location.search).get("telao")) || 0; // o pedido desta janela

export default function TelaoApp() {
  const [st, setSt] = useState(null);

  const festa = useTema(st?.tema); // V9.6.8: o mesmo papel de parede da central, seguindo o tema que estiver valendo
  useEffect(() => { document.documentElement.classList.add("is-telao"); }, []);
  useEffect(() => {
    let vivo = true;
    let t;
    const ler = async () => {
      const d = await api(`/api/telao?olhando=${N}`, { timeout: 3000 }).catch(() => ({ aberto: false }));
      if (!vivo) return;
      setSt(d);
      if (!d.aberto) window.pywebview?.api?.telao_fim?.(N); // acabou: a janela some já, sem esperar a página da ilha
      t = setTimeout(ler, d.briefing ? JUNTO_MS : PASSO_MS);
    };
    ler();
    return () => { vivo = false; clearTimeout(t); };
  }, []);

  if (!st?.aberto) return <div className="tl" />;
  const pedir = (acao) => {
    setSt({ aberto: false });
    api(`/api/telao/${acao}`, { method: "POST" }).catch(() => {});
  };
  return <TelaoCena st={st} festa={festa} onPedir={pedir} onSkip={() => api("/api/briefing/skip", { method: "POST" }).catch(() => {})} />;
}
