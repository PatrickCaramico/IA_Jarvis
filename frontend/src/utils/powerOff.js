// V9.6.2: o ⏻ da ilha e do Modo Desk desliga o JARVIS inteiro (backend, guardião, ouvido), não só o app.
// Antes ele só fechava a janela: o ouvido seguia ligado e bipava confundindo conversa e TV com "Jarvis".
// App antigo (sem shutdown_all): fecha só o app, como antes.
export function powerOff(api) {
  if (!api) return "none";
  if (typeof api.shutdown_all === "function") {
    api.shutdown_all();
    return "all";
  }
  if (typeof api.quit === "function") {
    api.quit();
    return "app";
  }
  return "none";
}

// V9.6.2: botão ⏻ DESLIGAR (GERENCIAR do bloqueio e CONTROLES da central). No app da ilha, o próprio app desliga tudo
// (funciona até com o backend travado); no navegador do PC, o backend roda o Parar-JARVIS.bat.
// callApi: a função api() de utils/api.js (recebida por parâmetro para o teste não precisar do navegador).
export async function powerOffEverything(callApi, app = globalThis.window?.pywebview?.api) {
  if (app && typeof app.shutdown_all === "function") {
    app.shutdown_all();
    return "app";
  }
  await callApi("/api/system/power-off", { method: "POST", body: JSON.stringify({ confirm: true }), timeout: 8000 });
  return "backend";
}

// Segundo clique em até ARM_MS confirma (um clique solto não desliga o JARVIS por engano).
export const ARM_MS = 4000;
