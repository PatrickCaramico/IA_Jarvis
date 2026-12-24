// V9.6.3 (mobile): busca do que muda devagar (clima, contas) para a tela Hoje fora de casa. Vale 15 minutos. Se falhar, espera
// 1, 2, 4... até 15 minutos antes de tentar de novo: antes a tela batia na fonte fora do ar a cada atualização.
export const VALE_MS = 15 * 60_000;
const ESPERA_MS = 60_000;

export function criarBuscaLenta(agora = Date.now) {
  const guardados = {};
  /** Devolve { valor, velho }: velho = de quando é o valor, se a fonte parou de responder (0 = está em dia). */
  return async function lento(nome, buscar) {
    const g = (guardados[nome] ||= { valor: null, em: 0, falhas: 0, proxima: 0, indo: null });
    if (!g.indo && agora() >= g.proxima) {
      g.indo = (async () => {
        try {
          g.valor = await buscar();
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
    return { valor: g.valor, velho: g.falhas && g.valor ? g.em : 0 };
  };
}
