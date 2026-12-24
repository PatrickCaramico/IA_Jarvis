import { useEffect, useState, useSyncExternalStore } from "react";
import { BACKEND_ON_THIS_PC } from "./api.js";

// V8.4.0 (ideia 10): MODO LEVE. Ligado: menos animações, avatar parado quando não fala, ilha atualizando mais
// devagar. "auto" liga sozinho quando o PC é um notebook na bateria; "sim" sempre; "nao" nunca.

// V9.6.3 (Mega Otimização): quem decide no PC é o backend (modules/modo_leve.py), que também sabe do jogo, da gravação e do
// processador no limite. `pc` é o que ele contou: { leve, ativo, motivo }. No celular vale a bateria do próprio celular: o
// PC estar em jogo não é motivo para a tela dele parar.
let doPc = null;
const EVENTO = "jarvis-desempenho";

export function desempenhoDoPc(estado) {
  if (!estado || typeof estado.ativo !== "boolean") return;
  if (doPc && doPc.ativo === estado.ativo && doPc.leve === estado.leve) return;
  doPc = estado;
  window.dispatchEvent(new CustomEvent(EVENTO));
}

/** Sem notícia do PC (o JARVIS caiu ou está reiniciando): ninguém sabe se ele está leve, então a tela volta ao normal dela. */
export function esquecerPc() {
  if (!doPc) return;
  doPc = null;
  window.dispatchEvent(new CustomEvent(EVENTO));
}

// Quem está cuidando das classes da página (a central e o Desk podem estar juntos). Sem ninguém, elas saem.
const donos = new Map();

export function porClasses(dono, estado, raiz = document.documentElement) {
  if (estado) donos.set(dono, estado); else donos.delete(dono);
  const algum = (k) => [...donos.values()].some((d) => d[k]);
  raiz.classList.toggle("is-lite", algum("lite"));
  raiz.classList.toggle("is-leve", algum("parado"));
}

/** O modo leve está ligado? `battery`: { charging } do navegador, ou null (PC de mesa / sem informação). */
export function liteFrom(setting, battery, pc = null) {
  if (pc) return pc.ativo;
  if (setting === "sim") return true;
  if (setting === "nao") return false;
  return Boolean(battery && battery.charging === false);
}

/** Liga/desliga a classe "is-lite" na página conforme a escolha e a bateria. Devolve se está leve.
 *  `setting` null: só segue o PC (a central); sem notícia dele, não mexe na página, que o Desk pode estar cuidando. */
export function useLiteMode(setting = "auto") {
  const [battery, setBattery] = useState(null);
  const [pc, setPc] = useState(() => (BACKEND_ON_THIS_PC ? doPc : null));
  useEffect(() => {
    if (!BACKEND_ON_THIS_PC) return undefined;
    const ler = () => setPc(doPc);
    ler();
    window.addEventListener(EVENTO, ler);
    return () => window.removeEventListener(EVENTO, ler);
  }, []);
  useEffect(() => {
    if (setting !== "auto" || typeof navigator === "undefined" || !navigator.getBattery) return undefined;
    let bat = null;
    let alive = true;
    const update = () => alive && bat && setBattery({ charging: bat.charging });
    navigator.getBattery().then((b) => {
      bat = b;
      update();
      b.addEventListener("chargingchange", update);
    }).catch(() => {});
    return () => {
      alive = false;
      bat?.removeEventListener?.("chargingchange", update);
    };
  }, [setting]);
  const lite = liteFrom(setting, battery, pc);
  const parado = Boolean(pc?.ativo); // no PC, para tudo; no celular na bateria continua como era (só o Desk e a ilha)
  const cuida = setting !== null || Boolean(pc);
  useEffect(() => {
    if (!cuida) return undefined;
    const dono = {};
    porClasses(dono, { lite, parado });
    return () => porClasses(dono, null); // antes, ao fechar o Desk ou perder o PC, a página ficava parada para sempre
  }, [cuida, lite, parado]);
  return lite;
}

export const isLite = () => typeof document !== "undefined" && document.documentElement.classList.contains("is-lite");

/** Modo leve do PC ou janela do app fora da vista. Muda de verdade enquanto a tela está aberta: os desenhos em canvas não obedecem ao CSS e precisam parar sozinhos. */
export const assinar = (fn) => {
  const mo = new window.MutationObserver(fn);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  return () => mo.disconnect();
};
export const telaParada = (raiz = document.documentElement) => ["is-leve", "is-app-hidden"].some((c) => raiz.classList.contains(c));
export const useLeve = () => useSyncExternalStore(assinar, () => telaParada(), () => false);
