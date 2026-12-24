// V9.6.3 (mobile): o microfone do navegador, uma tentativa por vez. Cada toque é uma tentativa própria: a cancelada não abre
// depois, não mostra erro e não segura a seguinte. Antes havia um só "cancelado" para todas: quem soltava o botão durante o
// pedido de permissão e apertava de novo ficava sem microfone, ou via o erro da tentativa que já tinha desistido.
export const ERROR_TEXT = {
  "not-allowed": "O navegador bloqueou o microfone. Clique no cadeado ao lado do endereço e permita o microfone.",
  "service-not-allowed": "O navegador bloqueou o reconhecimento de voz nesta página.",
  "audio-capture": "Não encontrei um microfone. Verifique se ele está conectado.",
  network: "Falha no reconhecimento de voz. Ele precisa de internet.",
};

const SILENCE_TIMEOUT_MS = 2200; // Tempo de silêncio após falar para enviar automaticamente
// V7.2: quando o reconhecimento já FECHOU a frase (sem pedaço em andamento), basta ~1 s de silêncio:
// antes eram sempre 2,2 s, o que deixava o JARVIS com cara de lento logo depois de você parar de falar
const FINAL_SILENCE_MS = 1000;
const MAX_WAIT_TIMEOUT_MS = 15000; // Tempo máximo de espera se você não disser nada

export function microphoneError(error) {
  if (error?.name === "NotAllowedError" || error?.name === "SecurityError") return ERROR_TEXT["not-allowed"];
  if (error?.name === "NotFoundError" || error?.name === "DevicesNotFoundError") return ERROR_TEXT["audio-capture"];
  return "Não foi possível acessar o microfone. Verifique as permissões do navegador e tente novamente.";
}

// V6.5.17: depois que o microfone foi liberado uma vez, não confere de novo a cada toque
// (a conferência atrasava o início e as primeiras palavras, como "abre o", se perdiam).
const permissao = { ok: false };

/** `pedirMic()` pede a permissão; `avisar(tipo, texto)`: "abrindo", "ouvindo" (abriu de fato), "parcial", "erro" e "fim" (com o
 *  texto, ou "" se não ouviu nada ou foi cancelado). */
export function criarFalaWeb({ SR, pedirMic, avisar, liberado = permissao }) {
  let atual = null; // a tentativa em andamento; quem não é a atual não faz mais nada
  const vale = (t) => atual === t;
  const limpa = (t) => { clearTimeout(t.silencio); clearTimeout(t.espera); };
  const fecha = (t, texto = "") => { limpa(t); atual = null; avisar("fim", texto); };

  function abrir(t) {
    const rec = new SR();
    rec.lang = t.lang; // V9.6.3: "en-US" só na resposta do desafio de inglês
    rec.interimResults = true;
    rec.continuous = true; // Permite ficar ouvindo por mais tempo sem desligar no primeiro silêncio
    rec.maxAlternatives = 1;
    t.texto = "";
    t.espera = setTimeout(() => vale(t) && rec.stop(), MAX_WAIT_TIMEOUT_MS);

    rec.onresult = (event) => {
      if (!vale(t)) return;
      let finalChunk = "";
      let partial = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) finalChunk += result[0].transcript;
        else partial += result[0].transcript;
      }
      if (finalChunk) t.texto = `${t.texto} ${finalChunk}`.trim();
      const tudo = `${t.texto} ${partial}`.trim();
      avisar("parcial", tudo);
      clearTimeout(t.silencio);
      if (tudo) {
        clearTimeout(t.espera); // começou a falar
        t.silencio = setTimeout(() => vale(t) && rec.stop(), partial.trim() ? SILENCE_TIMEOUT_MS : FINAL_SILENCE_MS);
      }
    };
    // V6.5.17: só agora o microfone ouve de fato (aí já pode falar)
    rec.onaudiostart = () => { if (vale(t)) avisar("ouvindo"); };
    rec.onerror = (event) => {
      if (event.error === "not-allowed") liberado.ok = false;
      if (!vale(t) || event.error === "no-speech" || event.error === "aborted") return;
      if (event.error === "network" && !t.repetiu && !t.texto) {
        t.repetiu = t.repetir = true; // V6.6.1: falha de rede passageira do Chrome: reabre sozinho no onend, sem mostrar erro
        return;
      }
      avisar("erro", ERROR_TEXT[event.error] ?? `Erro no microfone: ${event.error}`);
    };
    rec.onend = () => {
      if (!vale(t)) return;
      limpa(t);
      if (!t.repetir) { fecha(t, t.texto); return; }
      t.repetir = false;
      tentaAbrir(t);
    };
    rec.start();
    t.rec = rec;
  }

  function tentaAbrir(t) {
    try {
      abrir(t);
    } catch (error) {
      fecha(t);
      avisar("erro", microphoneError(error));
    }
  }

  function cancel() {
    const t = atual;
    if (!t) return;
    fecha(t);
    t.rec?.abort?.();
  }

  return {
    async start(lang = "pt-BR") {
      if (atual) return;
      const t = { lang, rec: null, texto: "", repetiu: false, repetir: false };
      atual = t;
      avisar("abrindo");
      if (!liberado.ok) {
        try {
          await pedirMic();
          liberado.ok = true;
        } catch (error) {
          if (!vale(t)) return; // já tinha desistido: o erro não interessa mais
          fecha(t);
          avisar("erro", microphoneError(error));
          return;
        }
      }
      if (vale(t)) tentaAbrir(t); // soltou o botão durante a permissão: não abre depois
    },
    stop() { if (atual?.rec) atual.rec.stop(); else cancel(); },
    cancel,
  };
}
