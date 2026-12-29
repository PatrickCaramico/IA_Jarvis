import { useLayoutEffect, useRef, useState } from "react";
import TelaoCena from "../TelaoCena.jsx";

// cartões de exemplo: nada aqui vem da agenda ou das notícias de verdade
const CLIMA = { kind: "weather", label: "PANORAMA · CLIMA", title: "Exemplo", temperature: 24, minimum: 18, maximum: 27 };
const AGENDA = { kind: "agenda", label: "AGENDA · HOJE", title: "1 compromisso", items: [{ time: "10:00", title: "Compromisso de exemplo" }], more: 0 };
const ST = { tipo: "briefing", lado: "direita", animado: false, briefing: { phase: "running", mode: "morning", index: 1, total: 2, activeTab: "agenda",
  tabs: [{ id: "clima", label: "Clima" }, { id: "agenda", label: "Agenda" }], opening: "BOM DIA", progress: "Agenda", speech: "O senhor tem um compromisso às dez.",
  plan: [CLIMA, AGENDA], cards: [CLIMA, AGENDA], current: AGENDA } };
const LARGURA = 1106; // a janela de verdade num monitor de 1920 com o app a 125%
const nada = () => {};

/** V9.6.8: a segunda tela em miniatura: o mesmo componente e o mesmo fundo da janela, com cartões de exemplo. */
export default function TelaoPrevia() {
  const ref = useRef(null);
  const [escala, setEscala] = useState(0.4);
  useLayoutEffect(() => {
    const mede = () => ref.current && setEscala(ref.current.clientWidth / LARGURA);
    mede();
    const obs = new ResizeObserver(mede);
    obs.observe(ref.current);
    return () => obs.disconnect();
  }, []);
  return (
    <div ref={ref} className="tl-previa" role="img" aria-label="Prévia da segunda tela, com o papel de parede de agora e cartões de exemplo">
      <div className="tl-previa-tela" style={{ transform: `scale(${escala})` }} aria-hidden="true" inert="">
        <TelaoCena st={ST} festa={document.documentElement.dataset.festa || ""} onPedir={nada} onSkip={nada} />
      </div>
    </div>
  );
}
