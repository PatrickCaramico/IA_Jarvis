// V9.6.4: enfeites do Modo Festas. Só CSS (transform e opacity), por trás de tudo e sem receber clique. A neve não existe no modo
// leve, em jogo ou gravação (html.is-leve), nem com animação reduzida, e para quando ninguém mexe na tela.
import { useEffect, useState } from "react";
import { FLOCOS, FOGOS_MS, primeiraVez, virada } from "../utils/festas.js";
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

/** V9.6.5: o fundo da festa: a neve no chão, parada (o céu da tela Hoje está no festas.css). */
export function Cenario({ festa }) {
  if (festa !== "natal") return null;
  return (
    <div className="fs-cenario" aria-hidden="true">
      <svg className="fs-chao" viewBox="0 0 1200 120" preserveAspectRatio="none">
        <path d="M0 62C170 18 330 20 520 58S900 104 1200 40V120H0Z" />
        <path d="M0 96C240 60 420 74 640 92S1010 78 1200 92V120H0Z" />
      </svg>
    </div>
  );
}

/** As luzes em volta do núcleo: douradas e vermelhas, fixas. */
const LUZES = Array.from({ length: 24 }, (_, i) => ({ x: 50 + 48 * Math.sin((i * Math.PI) / 12), y: 50 - 48 * Math.cos((i * Math.PI) / 12) }));
const Luzes = () => <svg className="fs-luzes" viewBox="0 0 100 100" aria-hidden="true">{LUZES.map((l, i) => <circle key={i} cx={l.x.toFixed(2)} cy={l.y.toFixed(2)} r={i % 3 ? 0.75 : 1.25} />)}</svg>;

/** O brilho de estrela sobre o núcleo. Os fogos já ficam prontos ali, escondidos: só <html data-virada> os mostra. */
export function Estrela({ fogos = false }) {
  return (
    <>
      {fogos && [0, 1, 2].map((n) => <span key={n} className="fs-fogo" aria-hidden="true">{RAIOS.map((g) => <i key={g} style={{ transform: `rotate(${g}deg)` }} />)}</span>)}
      <Luzes />
      <UmaEstrela />
    </>
  );
}
const RAIOS = Array.from({ length: 12 }, (_, i) => i * 30);

function UmaEstrela() {
  return <span className="fs-estrela" aria-hidden="true"><svg viewBox="0 0 24 24"><path className="fs-raio" d="M12 5.5c.3 4.6 1.9 6.2 6.5 6.5-4.6.3-6.2 1.9-6.5 6.5-.3-4.6-1.9-6.2-6.5-6.5 4.6-.3 6.2-1.9 6.5-6.5z" transform="rotate(45 12 12)" /><path d="M12 1c.45 7.4 3.6 10.55 11 11-7.4.45-10.55 3.6-11 11-.45-7.4-3.6-10.55-11-11 7.4-.45 10.55-3.6 11-11z" /><circle className="fs-miolo" cx="12" cy="12" r="1.5" /></svg></span>;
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

/** Dia 31: quanto falta para a meia-noite. À meia-noite: fogos no núcleo e "Feliz Ano Novo", uma vez, sem som. */
function Virada() {
  const [v, setV] = useState(() => virada());
  const [festeja, setFesteja] = useState(false);
  useEffect(() => {
    let t;
    const anda = () => {
      clearTimeout(t);
      const agora = document.hidden ? null : virada();
      if (!document.hidden) setV(agora);
      t = setTimeout(anda, agora ? 1000 - (Date.now() % 1000) : 20_000); // certo com o relógio do aparelho
    };
    anda();
    document.addEventListener("visibilitychange", anda);
    return () => { clearTimeout(t); document.removeEventListener("visibilitychange", anda); };
  }, []);
  const ano = v?.fogos ? v.ano : 0;
  useEffect(() => {
    if (!ano || !primeiraVez(ano)) return undefined;
    setFesteja(true);
    document.documentElement.dataset.virada = "1";
    const fim = () => { setFesteja(false); delete document.documentElement.dataset.virada; };
    const t = setTimeout(fim, FOGOS_MS);
    return () => { clearTimeout(t); fim(); };
  }, [ano]);
  if (v?.falta) return <p className="fs-virada"><small>Faltam para {v.ano}</small><strong role="timer">{v.falta}</strong></p>;
  return festeja ? <p className="fs-virada" role="status"><strong>Feliz Ano Novo</strong></p> : null;
}

/** O que a tela Hoje ganha: neve (só no Natal), a virada (só no Ano Novo), o nome da festa e o botão de desligar na hora. */
export function FestaHoje({ festa, nome, onDesligar = null }) {
  const quieta = useQuieta();
  return (
    <>
      <Cenario festa={festa} />
      {festa === "natal" && <Neve parada={quieta} />}
      {festa === "ano_novo" && <Virada />}
      <p className="fs-linha">
        <span><b aria-hidden="true">✦</b> {nome}</span>
        {onDesligar && <button type="button" className="hj-atalho" onClick={onDesligar}>Desligar tema</button>}
      </p>
    </>
  );
}
