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
