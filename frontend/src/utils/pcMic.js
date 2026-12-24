// V9.6.3: falar pelo 🎙 (ou espaço, P e a tecla do app) neste PC. Quem abre o microfone e transcreve é o ouvido do PC
// (scripts/voice_listener.py); a tela só pede e recebe o texto. Antes o navegador mandava o áudio para o Google, e o app
// do Windows, para a Groq. Se o ouvido não estiver rodando, a tela diz isso: nunca troca para um serviço de fora.

const VAZIO = { texto: "", conf: null };

/**
 * Um pedido. `avisar(tipo, texto)` recebe "ouvindo", "parcial" e "erro". `controle` = { id, cancelado }: a tela usa para
 * parar. Devolve { texto, conf } (texto vazio = ninguém falou, cancelou ou deu erro).
 */
export async function ouvirNoPc({ api, avisar, controle }) {
  try {
    const { id } = await api("/api/voice/mic/falar", { method: "POST", timeout: 8000 });
    controle.id = id;
    if (controle.cancelado) {
      await pararNoPc(api, controle, true);
      return VAZIO;
    }
    let saida = VAZIO;
    for (;;) {
      const r = await api(`/api/voice/mic/eventos?id=${encodeURIComponent(id)}`, { timeout: 30000 });
      if (controle.cancelado) return VAZIO;
      for (const e of r.eventos || []) {
        if (e.tipo === "texto") saida = { texto: String(e.texto || "").trim(), conf: e.conf ?? null };
        else if (e.tipo !== "fim") avisar(e.tipo, e.texto || "");
      }
      if (r.fim) return saida;
    }
  } catch (err) {
    if (!controle.cancelado) {
      avisar("erro", err?.status === 404 ? "O JARVIS do PC está numa versão antiga: atualize para usar o microfone." : err?.message || "Não consegui falar com o PC.");
      if (controle.id) pararNoPc(api, controle, true); // a tela desistiu: o microfone não fica aberto
    }
    return VAZIO;
  }
}

/** Fecha o microfone: descartar = joga fora; senão, manda o que já foi dito. */
export function pararNoPc(api, controle, descartar = false) {
  if (descartar) controle.cancelado = true;
  if (!controle.id) return Promise.resolve();
  return api("/api/voice/mic/parar", { method: "POST", body: JSON.stringify({ id: controle.id, descartar }), timeout: 5000 }).catch(() => {});
}
