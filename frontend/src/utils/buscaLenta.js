// V9.6.3 (mobile): busca do que muda devagar (clima, contas) para a tela Hoje fora de casa. Vale 15 minutos. Se falhar, espera
// 1, 2, 4... até 15 minutos antes de tentar de novo: antes a tela batia na fonte fora do ar a cada atualização.
export const VALE_MS = 15 * 60_000;
const ESPERA_MS = 60_000;
const PRAZO_MS = 10_000; // a fonte que não responde não segura a tela Hoje inteira

/** Vencido o prazo, a busca é cancelada de verdade: antes ela continuava por trás até 25 s, gastando dados à toa. */
function comPrazo(buscar, ms) {
  let relogio;
  const corte = new AbortController();
  const prazo = new Promise((_, falha) => { relogio = setTimeout(() => { falha(new Error("demorou demais")); corte.abort(); }, ms); });
  return Promise.race([buscar(corte.signal), prazo]).finally(() => clearTimeout(relogio));
}

export function criarBuscaLenta(agora = Date.now, prazo = PRAZO_MS) {
  const guardados = {};
  /** Devolve { valor, em, velho }: em = quando a fonte respondeu; velho = de quando é o valor, se a fonte parou de responder (0 = está em dia). */
  return async function lento(nome, buscar) {
    const g = (guardados[nome] ||= { valor: null, em: 0, falhas: 0, proxima: 0, indo: null });
    if (!g.indo && agora() >= g.proxima) {
      g.indo = (async () => {
        try {
          g.valor = await comPrazo(buscar, prazo);
          g.em = agora();
          g.falhas = 0;
          g.proxima = g.em + VALE_MS;
        } catch {
          g.falhas += 1;
          g.proxima = agora() + Math.min(ESPERA_MS * 2 ** (g.falhas - 1), VALE_MS);
        }
        g.indo = null;
      })();
    }
    if (g.indo) await g.indo;
    return { valor: g.valor, em: g.em, velho: g.falhas && g.valor ? g.em : 0 };
  };
}
