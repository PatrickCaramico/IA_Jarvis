// V9.6.2 (09/12): o app abre no Modo Desk (ao ligar o PC, pelo JARVIS.exe) e, passados alguns minutos, troca sozinho
// para a central completa. Antes ficava no Desk até o senhor trocar na mão. Só vale para o Desk da ABERTURA: se o senhor
// voltar para o Desk depois, ele fica lá. E não troca no meio do uso: espera uns segundos sem mexer no Desk.

export const DESK_TO_CENTRAL_MS = 3 * 60_000; // tempo no Desk depois de abrir o app
export const DESK_IDLE_MS = 30_000; // mexeu no Desk há menos que isso: espera

/** Já é hora de trocar o Desk da abertura pela central? */
export function shouldLeaveDesk({ startedInDesk, deskMode, openedAt, lastInputAt = 0, now }) {
  if (!startedInDesk || !deskMode) return false;
  if (now - openedAt < DESK_TO_CENTRAL_MS) return false;
  return now - lastInputAt >= DESK_IDLE_MS;
}

/** Quanto esperar até a próxima conferência (ms). */
export function nextCheckIn({ openedAt, lastInputAt = 0, now }) {
  const byOpen = openedAt + DESK_TO_CENTRAL_MS - now;
  const byIdle = lastInputAt + DESK_IDLE_MS - now;
  return Math.max(1_000, byOpen, byIdle);
}

// V9.6.3 (18/12): o senhor pediu que o JARVIS abra SEMPRE na central. Antes o app do Windows abria com ?desk=1 e o
// navegador lembrava o último Desk (localStorage "jarvis.desk"); a central só chegava depois de 3 minutos. Agora a
// abertura é sempre na central; o Desk continua a um toque (menu, Ctrl+K ou a tecla de atalho).
export function opensInDesk() {
  return false;
}
