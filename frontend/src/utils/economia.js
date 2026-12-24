import { useEffect, useState } from "react";
import { TELA_REMOTA } from "./api.js";
import { porClasses } from "./lite.js";

// V9.6.3 (mobile): modo leve do celular. "auto" liga com a bateria fraca, com a economia de bateria do Android ou nos dados
// móveis; "sim" sempre; "nao" nunca. Quem sabe da bateria e da rede é o app (Economia.java): uma página http não tem essa
// informação. Num navegador comum, vale o que ele contar.
export const BATERIA_FRACA = 20;
export const ESCOLHAS = [["auto", "Automático"], ["sim", "Sempre"], ["nao", "Nunca"]];
const CHAVE = "jarvis.economia";
const MUDOU = "jarvis-economia-escolha";

export const bateriaFraca = (i) => Number.isFinite(i?.pct) && i.pct >= 0 && i.pct <= BATERIA_FRACA && !i.carregando;

export function devePoupar(i) {
  if (i?.escolha === "sim") return true;
  if (i?.escolha === "nao") return false;
  return Boolean(bateriaFraca(i) || i?.economia || i?.dados);
}

export function economiaTexto(i, agora = Date.now()) {
  const motivos = [bateriaFraca(i) && "bateria fraca", i?.economia && "economia de bateria do celular ligada", i?.dados && "dados móveis"].filter(Boolean);
  const estado = i?.escolha === "sim" ? "Ligado, porque o senhor pediu."
    : i?.escolha === "nao" ? "Desligado, porque o senhor pediu."
      : motivos.length ? `Ligado agora: ${motivos.join(" e ")}.` : "Desligado agora. Liga com bateria fraca ou dados móveis.";
  if (!i?.intervalo_min) return estado;
  const quando = `Avisos conferidos a cada ${i.intervalo_min >= 60 ? "hora" : `${i.intervalo_min} minutos`}; lembrete com hora marcada toca na hora.`;
  const min = i.conferido_em ? Math.max(0, Math.round((agora - i.conferido_em) / 60000)) : null;
  const fonte = { pc: ", pelo PC", nuvem: ", pela nuvem" }[i.fonte] || "";
  const ultima = min === null ? "Ainda não consegui conferir." : `Última conferência há ${min < 1 ? "menos de 1 minuto" : min < 60 ? `${min} min` : `${Math.floor(min / 60)} h`}${fonte}.`;
  const problemas = [
    i.ligados === false && "Os avisos estão desligados neste app.",
    i.permitido === false && "O Android está bloqueando as notificações: libere em Configurações › Apps › JARVIS.",
    i.na_hora === false && "Sem a permissão de alarme exato, um lembrete pode atrasar alguns minutos.",
    i.falhas > 0 && "A última tentativa não alcançou nem o PC nem a nuvem. Tento de novo sozinho.",
  ].filter(Boolean);
  return [estado, quando, ultima, ...problemas].join(" ");
}

export function lerEconomia(win = window) {
  try {
    const app = win.JarvisApp?.economia?.();
    if (app) return { escolha: "auto", ...JSON.parse(app) };
  } catch { /* app antigo: segue com o navegador */ }
  let escolha = "auto";
  try { escolha = win.localStorage.getItem(CHAVE) || "auto"; } catch { /* sem armazenamento */ }
  const rede = win.navigator?.connection;
  return { escolha, dados: rede?.type === "cellular" || Boolean(rede?.saveData) };
}

export function salvarEscolha(escolha) {
  try { localStorage.setItem(CHAVE, escolha); } catch { /* sem armazenamento */ }
  try { window.JarvisApp?.setEconomia?.(escolha); } catch { /* fora do app */ }
  window.dispatchEvent(new Event(MUDOU));
}

export function useEconomiaInfo() {
  const [info, setInfo] = useState(lerEconomia);
  useEffect(() => {
    if (!TELA_REMOTA) return undefined;
    const ler = () => setInfo(lerEconomia());
    const aoVoltar = () => { if (!document.hidden) ler(); };
    const rede = navigator.connection;
    window.addEventListener("jarvis-app-economia", ler);
    window.addEventListener(MUDOU, ler);
    document.addEventListener("visibilitychange", aoVoltar);
    rede?.addEventListener?.("change", ler);
    return () => {
      window.removeEventListener("jarvis-app-economia", ler);
      window.removeEventListener(MUDOU, ler);
      document.removeEventListener("visibilitychange", aoVoltar);
      rede?.removeEventListener?.("change", ler);
    };
  }, []);
  return info;
}

/** Liga as mesmas classes do modo leve do PC: animação sem fim para e a consulta periódica sai uma vez a cada três. */
export function useEconomia() {
  const poupar = devePoupar(useEconomiaInfo());
  useEffect(() => {
    if (!TELA_REMOTA) return undefined;
    const dono = {};
    porClasses(dono, { lite: poupar, parado: poupar });
    return () => porClasses(dono, null);
  }, [poupar]);
}
