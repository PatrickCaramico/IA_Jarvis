import { useEffect, useState } from "react";
import { api } from "../utils/api.js";
import { applyAccessibility } from "../utils/theme.js";
import BriefingStage from "./BriefingStage.jsx";
import "../telao.css";

// V9.6.8: os cartões na segunda tela. A janela é do app do Windows (?telao=1): nasce sem poder receber o teclado e morre no
// fim. O que mostrar vem pronto de /api/telao (backend/modules/telao.py); sem resposta, a tela se esvazia.
const PASSO_MS = 500;
const N = Number(new URLSearchParams(window.location.search).get("telao")) || 0; // o pedido desta janela

export default function TelaoApp() {
  const [st, setSt] = useState(null);

  useEffect(() => {
    document.documentElement.classList.add("is-telao");
    api("/api/prefs").then((p) => applyAccessibility(p)).catch(() => {});
  }, []);
  useEffect(() => {
    let vivo = true;
    let t;
    const ler = async () => {
      const d = await api(`/api/telao?olhando=${N}`, { timeout: 3000 }).catch(() => ({ aberto: false }));
      if (!vivo) return;
      setSt(d);
      if (!d.aberto) window.pywebview?.api?.telao_fim?.(N); // acabou: a janela some já, sem esperar a página da ilha
      t = setTimeout(ler, PASSO_MS);
    };
    ler();
    return () => { vivo = false; clearTimeout(t); };
  }, []);

  if (!st?.aberto) return <div className="tl" />;
  const pedir = (acao) => {
    setSt({ aberto: false });
    api(`/api/telao/${acao}`, { method: "POST" }).catch(() => {});
  };
  // clicar em qualquer lugar que não seja botão ou link dispensa
  const dispensar = (e) => { if (!e.target.closest("a, button")) pedir("fechar"); };
  const classe = `tl is-${st.tipo} is-${st.lado}${st.animado ? " is-animado" : ""}`;

  if (st.tipo === "novidade") {
    return (
      <main className={`${classe}${st.critica ? " is-critica" : ""}`} onClick={dispensar}>
        <article className="tl-novidade" role="status">
          <span className="bf-label">{st.titulo}</span>
          <p>{st.texto}</p>
          <button type="button" className="tl-x" onClick={() => pedir("fechar")} aria-label="Fechar">✕</button>
        </article>
      </main>
    );
  }
  return (
    <main className={classe} onClick={dispensar}>
      {st.briefing
        ? <BriefingStage briefing={st.briefing} onSkip={() => api("/api/briefing/skip", { method: "POST" }).catch(() => {})} atalho={false} />
        : <p className="tl-espera">Preparando o briefing…</p>}
      <nav className="tl-acoes">
        <button type="button" className="bf-pill" onClick={() => pedir("trazer")}>Trazer para a central</button>
        <button type="button" className="bf-pill" onClick={() => pedir("fechar")}>Fechar</button>
      </nav>
    </main>
  );
}
