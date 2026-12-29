import { useLayoutEffect, useRef, useState } from "react";
import TelaoCena from "../TelaoCena.jsx";

// cartões de exemplo: nada aqui vem da agenda ou das notícias de verdade
const CLIMA = { kind: "weather", label: "PANORAMA · CLIMA", title: "Exemplo", temperature: 24, minimum: 18, maximum: 27 };
const PESSOAL = { kind: "metrics", badge: "◈", label: "AVISO PESSOAL", title: "Aviso pessoal", items: [], footer: "O detalhe está na central" }; // igual a telao._PESSOAL
const ST = { tipo: "briefing", lado: "direita", animado: false, briefing: { phase: "running", mode: "morning", index: 1, total: 2, activeTab: "pessoal1",
  tabs: [{ id: "clima", label: "Clima" }, { id: "pessoal1", label: "Pessoal" }], opening: "BOM DIA", progress: "Assunto pessoal", speech: "Assunto pessoal: o detalhe está na central.",
  plan: [CLIMA, PESSOAL], cards: [CLIMA, PESSOAL], current: PESSOAL } };
const TELA = [1536, 826]; // um monitor de 1920 x 1080 com o app a 125%, sem a barra de tarefas
const nada = () => {};

/** V9.6.8: a segunda tela em miniatura: o mesmo componente e o mesmo fundo da janela, com cartões de exemplo. */
export default function TelaoPrevia({ forma = "cheia", texto = 100 }) {
  const ref = useRef(null);
  const [escala, setEscala] = useState(0.4);
  useLayoutEffect(() => {
    const mede = () => ref.current && setEscala(ref.current.clientWidth / TELA[0]);
    mede();
    const obs = new ResizeObserver(mede);
    obs.observe(ref.current);
    return () => obs.disconnect();
  }, []);
  // no canto, as mesmas medidas da janela de verdade (lugar_do_telao, no app)
  const [w, h] = forma === "canto" ? [Math.min(480 * texto / 100, TELA[0] / 2 - 24), Math.min(500 * texto / 100, TELA[1])] : TELA;
  const estilo = { width: w, height: h, transform: `scale(${escala})`, ...(forma === "canto" ? { left: (TELA[0] - w - 24) * escala, top: 48 * escala } : {}) };
  return (
    <div ref={ref} className="tl-previa" role="img" aria-label="Prévia da segunda tela, com o papel de parede de agora e cartões de exemplo">
      {forma === "canto" && <span className="tl-previa-janela" aria-hidden="true">O que estiver aberto lá</span>}
      <div className="tl-previa-tela" style={estilo} aria-hidden="true" inert="">
        <TelaoCena st={{ ...ST, forma }} festa={document.documentElement.dataset.festa || ""} onPedir={nada} onSkip={nada} />
      </div>
    </div>
  );
}
