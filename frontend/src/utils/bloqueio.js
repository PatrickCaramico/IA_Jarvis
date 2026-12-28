// V9.6.3: a tela de bloqueio nova, partes puras (testadas em tests/bloqueio963.test.js).
import { rearmDelay } from "./security.js";

/** Cada estado do núcleo: a palavra e a cor (r, g, b). Sempre os dois, para ninguém depender só da cor. */
export const ESTADOS = {
  bloqueado: { palavra: "BLOQUEADO", cor: "103, 232, 249" },
  reconhecendo: { palavra: "RECONHECENDO", cor: "96, 165, 250" },
  reconhecido: { palavra: "RECONHECIDO", cor: "74, 222, 128" },
  pin: { palavra: "DIGITE O PIN", cor: "192, 132, 252" }, // roxo, como no Branding Book
  erro: { palavra: "NÃO RECONHECIDO", cor: "253, 164, 175" }, // V9.6.8: rosa claro, só na palavra; o núcleo volta ao bloqueado
};

const PIN_ERRO = { incorreto: "PIN INCORRETO", bloqueado: "PIN BLOQUEADO", rede: "SEM RESPOSTA", falhou: "NÃO DEU CERTO", digital: "DIGITAL RECUSADA", aberta: "NÃO BLOQUEOU" };
const FALHA = { semrosto: "NÃO VI SEU ROSTO", camera: "SEM CÂMERA", rosto: ESTADOS.erro.palavra, rede: "SEM RESPOSTA", digital: "DIGITAL RECUSADA", aberta: "NÃO BLOQUEOU" };

/** O estado do núcleo. `motivo`: "rosto" (não bateu), "semrosto", "camera", "rede", "digital" ou "" (outro erro). */
export function estadoDoNucleo({ phase = "ready", motivo = "", pinErro = "" } = {}) {
  if (phase === "scanning") return { id: "reconhecendo", ...ESTADOS.reconhecendo };
  if (phase === "verified") return { id: "reconhecido", ...ESTADOS.reconhecido };
  if (phase === "pin") return PIN_ERRO[pinErro] ? { id: "erro", ...ESTADOS.erro, palavra: PIN_ERRO[pinErro] } : { id: "pin", ...ESTADOS.pin };
  if (phase === "failed") return { id: "erro", ...ESTADOS.erro, palavra: FALHA[motivo] || "NÃO DEU CERTO" };
  return { id: "bloqueado", ...ESTADOS.bloqueado };
}

/** A linha embaixo da palavra: o próximo passo. O recado do momento vence. */
export function dicaDoEstado({ phase = "ready", message = "", hasPin = false, phone = false, digital = false, keyGate = false } = {}) {
  if (phase === "verified") return "Abrindo a central."; // V9.6.8: sem o nome: quem está atrás também lê
  if (phase === "scanning") return "Olhe para a câmera.";
  if (phase === "pin") return "";
  if (message) return message;
  if (phone) {
    if (!hasPin) return "Para entrar pelo celular, crie um PIN no PC, em Configurações, Bloqueio.";
    return digital ? "Encoste o dedo ou use o PIN." : "Entre com o PIN.";
  }
  if (keyGate) return "Aperte a tecla de acesso e olhe para a câmera.";
  return hasPin ? "Olhe para a câmera ou digite o PIN." : "Olhe para a câmera para entrar.";
}

/** O que o Jarvis está fazendo agora, em uma palavra curta (nada do que foi dito). */
export function estadoDoJarvis({ connected = true, jarvisState = "idle", listening = false } = {}) {
  if (!connected) return { id: "fora", texto: "Jarvis sem conexão" };
  if (jarvisState === "speaking") return { id: "falando", texto: "Jarvis falando" };
  if (listening) return { id: "ouvindo", texto: "Jarvis ouvindo" };
  if (jarvisState === "processing") return { id: "pensando", texto: "Jarvis pensando" };
  return { id: "ativo", texto: "Jarvis ativo" };
}

export const TENTATIVAS_SOZINHO = 2; // sem rosto nenhum: depois disso, ele só volta a olhar sozinho bem mais tarde
export const DESCANSO_MS = 5 * 60_000;

/**
 * O que a tela faz com a resposta do rosto. `sozinho` = ninguém pediu (a página abriu ou mexeram no PC):
 * sem rosto na câmera, ele volta quieto para BLOQUEADO; e a falha nunca toca som.
 * `semRosto` é quantas tentativas sozinhas já terminaram sem ver ninguém. Devolve { phase, message, motivo, rearmar, semRosto }.
 */
export function depoisDoRosto(data, { trigger = "button", hasPin = false, semRosto = 0 } = {}) {
  const sozinho = trigger === "auto";
  const rearmar = rearmDelay(data, trigger);
  if (data?.skipped) return { phase: "ready", message: data.message || "", motivo: "", rearmar, semRosto };
  if (data?.verified) return { phase: "verified", message: data.message || "", motivo: "", rearmar: -1, semRosto: 0 };
  if (data?.saw_face === false) {
    if (sozinho) {
      const n = semRosto + 1;
      return { phase: "ready", message: "", motivo: "", rearmar: n >= TENTATIVAS_SOZINHO ? Math.max(rearmar, DESCANSO_MS) : rearmar, semRosto: n };
    }
    if (hasPin) return { phase: "pin", message: "Não vi o seu rosto. Pode ser a luz. Digite o PIN.", motivo: "semrosto", rearmar: -1, semRosto };
    return { phase: "failed", message: data.message || "Chegue mais perto da câmera e tente de novo.", motivo: "semrosto", rearmar, semRosto };
  }
  return { phase: "failed", message: hasPin ? "Tente de novo ou digite o PIN." : data?.message || "Tente de novo.", motivo: "rosto", rearmar, semRosto: 0 };
}

/** A verificação nem chegou a responder. Falha da câmera (5xx) oferece o PIN na hora e nunca tenta de novo sozinha. */
export function depoisDoErro(err, { trigger = "button", hasPin = false } = {}) {
  const status = semResposta(err) ? 0 : Number(err.status);
  if (status >= 500) {
    if (trigger === "auto") return { phase: "ready", message: hasPin ? "A câmera não abriu. Entre com o PIN." : "A câmera não abriu.", motivo: "" };
    return hasPin
      ? { phase: "pin", message: "A câmera não abriu. Digite o PIN.", motivo: "camera" }
      : { phase: "failed", message: "A câmera não abriu. Veja se outro programa está com ela.", motivo: "camera" };
  }
  if (!status) return { phase: "failed", message: SEM_RESPOSTA, motivo: "rede" };
  return { phase: "failed", message: semTecnico(err.message), motivo: "" };
}

/** Nem chegou ao PC: sem rede, prazo vencido, ou quem respondeu foi o caminho até ele (408, 502 a 504, 520 a 530 do túnel). */
const semResposta = (err) => {
  const s = Number(err?.status) || 0;
  return !s || s === 408 || (s >= 502 && s <= 504) || (s >= 520 && s <= 530);
};
const semTecnico = (texto) => (texto && !/^Erro \d|https?:|[<>{}]|backend|error|fetch/i.test(texto) ? texto : "Tente de novo.");
const SEM_RESPOSTA = "O PC não respondeu. Tente de novo.";
/** O PIN ou a digital não chegaram a uma resposta: a palavra de erro e o próximo passo (antes ficava "DIGITE O PIN" e um texto técnico). */
export function erroDaEntrada(err) {
  return semResposta(err) || err.status >= 500 ? { erro: "rede", message: SEM_RESPOSTA } : { erro: "falhou", message: semTecnico(err.message) };
}

/** Teclado físico com o PIN aberto: o que a tecla faz. "" = não é do PIN (há uma janela por cima, ou a pessoa está num campo). */
export function teclaDoPin(e, janelaPorCima = false) {
  const tag = e.target?.tagName;
  if (janelaPorCima || e.ctrlKey || e.altKey || e.metaKey || ["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return "";
  if (/^\d$/.test(e.key)) return e.repeat ? "nada" : "digito";
  if (e.key === "Backspace") return "apagar";
  if (e.key === "Escape") return "voltar";
  if (e.key === "Enter" || e.code === "Space") {
    if (tag === "BUTTON") return "botao"; // chegou nele com o Tab: a tecla aperta o botão
    return e.key === "Enter" && !e.repeat ? "entrar" : "nada";
  }
  return "";
}

/** PIN aberto e ninguém mexe: avisa aos 45 s e fecha aos 60 s (antes fechava calado e os números sumiam). */
export const PIN_AVISO_MS = 45_000;
export const PIN_FECHA_MS = 60_000;

/** Número digitado na tela parada abre o PIN já com ele. Com a tecla de acesso ligada, não (o número pode ser a tecla). */
export function digitoAbrePin(e, { phase, hasPin, keyGate }) {
  if (!hasPin || keyGate || !["ready", "failed", "scanning"].includes(phase)) return "";
  if (e.repeat || e.ctrlKey || e.altKey || e.metaKey || ["INPUT", "TEXTAREA", "SELECT"].includes(e.target?.tagName)) return "";
  return /^\d$/.test(e.key) ? e.key : "";
}

/** Mexer no PC chama o rosto sozinho, menos a tecla que já tem dono: número é do PIN, Espaço é do próprio rosto.
 *  Sem isto, o primeiro número ligava a câmera, a tela trocava e o PIN perdia um dígito. */
export function mexeuChamaRosto(e, estado) {
  if (!["ready", "failed"].includes(estado.phase)) return false;
  if (e.type !== "keydown") return true;
  return e.code !== "Space" && !digitoAbrePin(e, estado);
}

/** Depois de quanto tempo sem ninguém mexer o núcleo para de se mover (0 = nunca se move). */
export const PARADA_MS = { forte: 30_000, normal: 10_000, leve: 0 };
export function paradaEm(motion) {
  return PARADA_MS[motion] ?? PARADA_MS.normal;
}

/** Milissegundos até a virada do minuto: o relógio só redesenha aí, não a cada segundo. */
export function ateOProximoMinuto(agora = Date.now()) {
  return 60_000 - (agora % 60_000) + 20;
}

/** Quanto tempo a legenda da resposta fica: a de socorro (192, 188) fica um minuto, para dar tempo de ler e ligar. */
export function tempoDaLegenda(texto) {
  return /\b(?:192|188)\b/.test(texto || "") ? 60_000 : 8000;
}

/** O clima geral, sem o nome da cidade (a cidade diz onde a pessoa mora). "" = nada a mostrar. */
export function climaGeral(w) {
  const t = Number(w?.temperature);
  if (w?.temperature == null || !Number.isFinite(t)) return "";
  const desc = String(w.description || "").trim();
  return `${Math.round(t)}°${desc ? ` · ${desc}` : ""}`;
}
