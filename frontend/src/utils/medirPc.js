// V9.6.7: quem mede o PC: o aplicativo (EstadoPc.java) ou, no navegador, a própria página. Os textos ficam em estadoPc.js.
import { api } from "./api.js";
import { cloud } from "./cloudApi.js";
import { IS_JARVIS_APP } from "./device.js";
import { deSinal } from "./estadoPc.js";

const naNuvem = () => document.documentElement.dataset.cloud === "1";
export const appMede = () => IS_JARVIS_APP && typeof window.JarvisApp?.conferirPc === "function";

export function lerDoApp() {
  try { return appMede() ? JSON.parse(window.JarvisApp.estadoPc()) : null; } catch { return null; }
}

/** No navegador (ou no app antigo), quem mede é a página. */
export async function medirNaPagina() {
  const agora = Date.now();
  try {
    if (naNuvem()) return { ...deSinal(await cloud("/pc"), agora), fonte: "nuvem" };
    const r = await api("/api/health", { timeout: 6000 });
    return { estado: "ligado", motivo: "respondeu", visto_em: agora, medido_em: agora, pc_versao: r?.version || "", fonte: "pc" };
  } catch {
    return { estado: "nao_confirmado", medido_em: agora, fonte: naNuvem() ? "nuvem" : "pc" };
  }
}
