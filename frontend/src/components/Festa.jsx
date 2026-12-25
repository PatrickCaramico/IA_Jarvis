// V9.6.4: enfeites do Modo Festas. Só CSS (transform e opacity), por trás de tudo e sem receber clique. A neve não existe no modo
// leve, em jogo ou gravação (html.is-leve), nem com animação reduzida, e para quando ninguém mexe na tela.
import { useEffect, useState } from "react";
import { FLOCOS } from "../utils/festas.js";
import "../festas.css";

export function Neve({ parada = false }) {
  return (
    <div className={`fs-neve${parada ? " is-parada" : ""}`} aria-hidden="true">
      {FLOCOS.map((f, i) => (
        <i key={i} style={{ left: `${f.x}%`, width: f.tam, height: f.tam, "--desvio": `${f.desvio}px`, animationDuration: `${f.dura}s`, animationDelay: `${f.atraso}s` }} />
      ))}
    </div>
  );
}

/** O brilho de estrela sobre o núcleo. */
export function Estrela() {
  return <span className="fs-estrela" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 2c.6 6.6 3.4 9.4 10 10-6.6.6-9.4 3.4-10 10-.6-6.6-3.4-9.4-10-10 6.6-.6 9.4-3.4 10-10z" /></svg></span>;
}

/** Ninguém mexeu por `ms`: true. Mexer volta na hora. */
export function useQuieta(ms = 30_000) {
  const [quieta, setQuieta] = useState(false);
  useEffect(() => {
    let t = setTimeout(() => setQuieta(true), ms);
    let ultima = Date.now();
    const mexeu = () => {
      if (Date.now() - ultima < 1000) return; // o mouse andando não rearma o relógio centenas de vezes
      ultima = Date.now();
      clearTimeout(t);
      setQuieta(false);
      t = setTimeout(() => setQuieta(true), ms);
    };
    const eventos = ["pointermove", "pointerdown", "keydown", "touchstart"];
    eventos.forEach((ev) => window.addEventListener(ev, mexeu, { passive: true }));
    return () => {
      clearTimeout(t);
      eventos.forEach((ev) => window.removeEventListener(ev, mexeu));
    };
  }, [ms]);
  return quieta;
}

/** O que a tela Hoje ganha: neve (só no Natal), o nome da festa e o botão de desligar na hora. */
export function FestaHoje({ festa, nome, onDesligar = null }) {
  const quieta = useQuieta();
  return (
    <>
      {festa === "natal" && <Neve parada={quieta} />}
      <p className="fs-linha">
        <span><b aria-hidden="true">✦</b> {nome}</span>
        {onDesligar && <button type="button" className="hj-atalho" onClick={onDesligar}>Desligar tema</button>}
      </p>
    </>
  );
}
