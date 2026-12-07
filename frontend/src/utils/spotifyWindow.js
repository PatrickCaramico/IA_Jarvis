// V9.6.2: janela do Spotify CONFIGURÁVEL e com a playlist que está tocando. Parte pura (testada em
// frontend/tests/spotifyWindow.test.js): tamanhos prontos, posição dentro da tela, preferências salvas, a busca
// dentro da lista e as frases de erro.
//
// Onde a preferência fica: NO NAVEGADOR (localStorage), por tela. A posição e o tamanho só fazem sentido na tela
// em que foram escolhidos (o monitor do PC não é o celular), e o que aparece na janela segue junto, para o celular
// poder ter uma janela enxuta e o PC uma completa. Nada disso é dado pessoal, então não precisa ir ao backend.

export const STORAGE_KEY = "jarvis.spotifyWindow.v1";
export const SHEET_MAX_W = 760; // o mesmo corte do mobile.css: abaixo disso a janela vira uma folha que sobe de baixo
export const MARGIN = 8;

// mini = uma linha (capa pequena, nome e controles); normal = o player; expanded = player + lista ao lado
export const SIZES = {
  mini: { width: 340, height: 132, minW: 280, minH: 120 },
  normal: { width: 400, height: 560, minW: 320, minH: 420 },
  expanded: { width: 860, height: 620, minW: 640, minH: 460 },
};
export const SIZE_LABELS = { mini: "Mini", normal: "Normal", expanded: "Expandida" };

// O que aparece (o usuário liga e desliga na engrenagem da janela)
export const PARTS = [
  { id: "cover", label: "Capa grande" },
  { id: "progress", label: "Barra de progresso" },
  { id: "volume", label: "Volume" },
  { id: "queue", label: "Fila (a seguir)" },
  { id: "moods", label: "Atalhos de clima e busca" },
];

export const DEFAULT_PREFS = Object.freeze({
  size: "normal",
  left: 32,
  top: 96,
  width: SIZES.normal.width,
  height: SIZES.normal.height,
  pinned: false,
  hidden: false,
  show: Object.freeze({ cover: true, progress: true, volume: true, queue: true, moods: true }),
});

const num = (v, fallback) => (Number.isFinite(Number(v)) ? Math.round(Number(v)) : fallback);

/** Viewport atual (ou um padrão, fora do navegador). */
export function viewportOf(win = typeof window !== "undefined" ? window : null) {
  return { width: win?.innerWidth || 1280, height: win?.innerHeight || 800 };
}

/** A tela é de celular? Lá a janela vira folha (sem arrastar). */
export function isSheet(viewport) {
  return (viewport?.width || 0) <= SHEET_MAX_W;
}

/** Mantém a janela inteira dentro da tela e respeita o tamanho mínimo do modo. */
export function clampRect(rect, viewport, size = "normal") {
  const spec = SIZES[size] || SIZES.normal;
  const maxW = Math.max(spec.minW, viewport.width - MARGIN * 2);
  const maxH = Math.max(spec.minH, viewport.height - MARGIN * 2);
  const width = Math.min(maxW, Math.max(spec.minW, num(rect.width, spec.width)));
  const height = Math.min(maxH, Math.max(spec.minH, num(rect.height, spec.height)));
  const left = Math.min(Math.max(MARGIN, viewport.width - width - MARGIN), Math.max(MARGIN, num(rect.left, MARGIN)));
  const top = Math.min(Math.max(MARGIN, viewport.height - height - MARGIN), Math.max(MARGIN, num(rect.top, MARGIN)));
  return { left, top, width, height };
}

/** Preferência salva (ou vinda de outra versão) sempre válida. */
export function sanitizePrefs(raw, viewport = viewportOf()) {
  const p = raw && typeof raw === "object" ? raw : {};
  const size = SIZES[p.size] ? p.size : DEFAULT_PREFS.size;
  const show = { ...DEFAULT_PREFS.show };
  if (p.show && typeof p.show === "object") {
    for (const part of PARTS) if (typeof p.show[part.id] === "boolean") show[part.id] = p.show[part.id];
  }
  const rect = clampRect(
    { left: p.left ?? DEFAULT_PREFS.left, top: p.top ?? DEFAULT_PREFS.top, width: p.width ?? SIZES[size].width, height: p.height ?? SIZES[size].height },
    viewport,
    size,
  );
  return { size, ...rect, pinned: Boolean(p.pinned), hidden: Boolean(p.hidden), show };
}

export function loadPrefs(storage = globalThis.localStorage, viewport = viewportOf()) {
  try {
    const raw = storage?.getItem(STORAGE_KEY);
    return sanitizePrefs(raw ? JSON.parse(raw) : null, viewport);
  } catch {
    return sanitizePrefs(null, viewport);
  }
}

export function savePrefs(prefs, storage = globalThis.localStorage) {
  try {
    storage?.setItem(STORAGE_KEY, JSON.stringify(prefs));
    return true;
  } catch {
    return false; // navegador sem espaço ou em modo privado: a janela funciona, só não lembra
  }
}

/** Troca para um tamanho pronto: usa as medidas do modo e mantém o canto de cima à esquerda (dentro da tela). */
export function applySize(prefs, size, viewport = viewportOf()) {
  if (!SIZES[size]) return prefs;
  const spec = SIZES[size];
  return { ...prefs, size, ...clampRect({ left: prefs.left, top: prefs.top, width: spec.width, height: spec.height }, viewport, size) };
}

/** Arrastar: a posição nova a partir do ponto de partida e do quanto o mouse andou. */
export function moveTo(start, dx, dy, viewport = viewportOf(), size = "normal") {
  return clampRect({ ...start, left: start.left + dx, top: start.top + dy }, viewport, size);
}

/** Redimensionar pelo canto: largura e altura novas, sem passar do mínimo do modo nem sair da tela. */
export function resizeTo(start, dw, dh, viewport = viewportOf(), size = "normal") {
  const spec = SIZES[size] || SIZES.normal;
  const width = Math.min(viewport.width - start.left - MARGIN, Math.max(spec.minW, start.width + dw));
  const height = Math.min(viewport.height - start.top - MARGIN, Math.max(spec.minH, start.height + dh));
  return clampRect({ ...start, width, height }, viewport, size);
}

export function togglePart(prefs, id) {
  return { ...prefs, show: { ...prefs.show, [id]: !prefs.show?.[id] } };
}

// ---------------------------------------------------------------- lista de faixas

export function normText(text) {
  return String(text || "")
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Busca dentro da lista: nome, artista ou álbum, sem acento e sem maiúscula (mesma regra do backend). */
export function filterTracks(tracks, query) {
  const q = normText(query);
  const list = Array.isArray(tracks) ? tracks : [];
  if (!q) return list;
  return list.filter((t) => normText(`${t.title} ${t.artist} ${t.album || ""}`).includes(q));
}

/** Posição da faixa atual na lista (-1 se ela não está nesta lista). */
export function currentIndex(tracks, uri) {
  if (!uri || !Array.isArray(tracks)) return -1;
  return tracks.findIndex((t) => t.uri === uri);
}

/** O botão repetir anda em ciclo, como no app: desligado → playlist → esta faixa → desligado. */
export function nextRepeat(mode) {
  return { off: "context", context: "track", track: "off" }[mode] || "context";
}

export const REPEAT_LABELS = { off: "Repetir: desligado", context: "Repetir a playlist", track: "Repetir esta faixa" };

/** Barra de progresso clicável: o ponto (ms) do clique dentro da barra. */
export function seekFromClick(clientX, rect, durationMs) {
  if (!rect || !rect.width || !durationMs) return 0;
  const ratio = Math.min(1, Math.max(0, (clientX - rect.left) / rect.width));
  return Math.round(ratio * durationMs);
}

/** Duração total da lista, falada como no app ("1 h 12 min", "38 min"). */
export function totalDuration(tracks) {
  const ms = (Array.isArray(tracks) ? tracks : []).reduce((sum, t) => sum + (Number(t.duration_ms) || 0), 0);
  const min = Math.round(ms / 60000);
  if (min < 60) return `${min} min`;
  return `${Math.floor(min / 60)} h ${String(min % 60).padStart(2, "0")} min`;
}

// ---------------------------------------------------------------- frases de erro (calmas, com o próximo passo)

export const RECONNECT_TEXT = "Para ver as playlists aqui, conecte o Spotify de novo: ele vai pedir uma permissão nova.";

/** O que mostrar quando o backend recusa: { text, action } com action "reconnect" | "open" | "connect" | null. */
export function errorView(error) {
  const code = error?.code || "";
  if (code === "scope") return { text: RECONNECT_TEXT, action: "reconnect" };
  // V9.6.2: o Spotify recusou renovar a autorização (acesso revogado): só conectando de novo
  if (code === "reconnect") return { text: error?.message || "A conexão com o Spotify foi desfeita. Conecte de novo.", action: "reconnect" };
  if (code === "premium") return { text: "Tocar uma faixa escolhida exige Spotify Premium. Os controles do aparelho continuam valendo.", action: null };
  if (code === "no_device") return { text: "Abra o Spotify no PC ou no celular e toque de novo: ele precisa de um aparelho ativo.", action: "open" };
  if (code === "not_connected") return { text: "Conecte o Spotify para ver as playlists aqui.", action: "connect" };
  return { text: error?.message || "O Spotify não respondeu agora. Tente de novo em instantes.", action: null };
}

// V9.6.2: depois de conectar, a janela confirma ("Spotify conectado") em vez de ficar calada. Antes, ao voltar da
// janelinha do Spotify, nada mudava na tela e o aviso "CONECTAR DE NOVO" podia continuar ali.
export const CONNECTED_TEXT = "Spotify conectado. Pode continuar.";
export const CONNECTED_NOTE_MS = 5000;

/** true quando o status passou de "sem conexão" (ou faltando permissão) para "tudo certo". */
export function justConnected(prev, next) {
  if (!prev || !next) return false;
  const wasMissing = !prev.connected || Boolean(prev.needs_reconnect);
  return wasMissing && Boolean(next.connected) && !next.needs_reconnect;
}

/** A página da janelinha do Spotify avisa a central (postMessage) quando a conta foi conectada. */
export function isConnectedMessage(data) {
  return Boolean(data && data.type === "jarvis-spotify" && data.connected);
}
