// V9.6.2: aparência da tela de bloqueio (Configurações › Bloqueio › APARÊNCIA). O usuário pediu para deixar o
// bloqueio "com a cara dele": cor de destaque, fundo, relógio, frase de boas-vindas e intensidade da animação, mais
// temas prontos. Partes puras, testadas em tests/lockAppearance962.test.js; o CSS fica em lock-look.css.

// hue = quanto girar o ciano original (≈190°) para chegar na cor; rgb = a cor para brilho, cantos e fundo.
export const ACCENTS = {
  ciano: { label: "Ciano", rgb: "79, 220, 255", hue: 0 },
  azul: { label: "Azul", rgb: "96, 140, 255", hue: 35 },
  roxo: { label: "Roxo", rgb: "176, 122, 255", hue: 80 },
  vermelho: { label: "Vermelho", rgb: "255, 86, 86", hue: 165 },
  dourado: { label: "Dourado", rgb: "255, 196, 70", hue: -150 },
  verde: { label: "Verde", rgb: "74, 222, 128", hue: -55 },
};

export const BACKGROUNDS = {
  padrao: "Igual à central",
  grade: "Grade holográfica",
  estrelas: "Céu estrelado",
  liso: "Escuro liso",
  foto: "Uma foto sua",
};

export const CLOCK_STYLES = { grande: "Grande", compacto: "Compacto", escondido: "Escondido" };
export const MOTIONS = { forte: "Forte", normal: "Normal", leve: "Leve (gasta menos o PC)" };
export const PHRASE_MAX = 60;

// Temas prontos: um clique ajusta tudo de uma vez (depois dá para mexer item por item).
export const PRESETS = [
  { id: "classico", label: "Clássico", hint: "O visual de sempre",
    look: { lock_accent: "ciano", lock_background: "padrao", lock_clock_style: "grande", lock_motion: "normal" } },
  { id: "armadura", label: "Armadura", hint: "Vermelho, grade e brilho forte",
    look: { lock_accent: "vermelho", lock_background: "grade", lock_clock_style: "grande", lock_motion: "forte" } },
  { id: "ouro", label: "Ouro", hint: "Dourado sobre escuro liso",
    look: { lock_accent: "dourado", lock_background: "liso", lock_clock_style: "grande", lock_motion: "normal" } },
  { id: "noite", label: "Noite", hint: "Azul, estrelas e animação leve",
    look: { lock_accent: "azul", lock_background: "estrelas", lock_clock_style: "compacto", lock_motion: "leve" } },
  { id: "minimo", label: "Mínimo", hint: "Escuro liso, relógio compacto, quase parado",
    look: { lock_accent: "ciano", lock_background: "liso", lock_clock_style: "compacto", lock_motion: "leve" } },
];

const pick = (value, table, fallback) => (Object.prototype.hasOwnProperty.call(table, value) ? value : fallback);

/** As escolhas do usuário, com valor inválido ou ausente voltando ao padrão. */
export function lockLook(prefs = {}) {
  const p = prefs || {};
  const phrase = typeof p.lock_phrase === "string" ? p.lock_phrase.replace(/\s+/g, " ").trim().slice(0, PHRASE_MAX) : "";
  return {
    accent: pick(p.lock_accent, ACCENTS, "ciano"),
    background: pick(p.lock_background, BACKGROUNDS, "padrao"),
    clock: pick(p.lock_clock_style, CLOCK_STYLES, "grande"),
    motion: pick(p.lock_motion, MOTIONS, "normal"),
    phrase,
  };
}

/** Atributos e variáveis CSS do invólucro da tela de bloqueio. photoUrl só vale com o fundo "foto". */
export function lockLookProps(prefs, photoUrl = "") {
  const look = lockLook(prefs);
  const accent = ACCENTS[look.accent];
  const style = { "--lk-rgb": accent.rgb, "--lk-hue": `${accent.hue}deg` };
  const bg = look.background === "foto" && !photoUrl ? "padrao" : look.background;
  if (bg === "foto") style["--lk-photo"] = `url("${photoUrl}")`;
  return {
    className: "lock-look",
    "data-lk-accent": look.accent,
    "data-lk-bg": bg,
    "data-lk-clock": look.clock,
    "data-lk-motion": look.motion,
    style,
  };
}

/** O tema pronto que bate com as escolhas atuais (para marcar o botão), ou null. */
export function matchingPreset(prefs) {
  const look = lockLook(prefs);
  const now = { lock_accent: look.accent, lock_background: look.background, lock_clock_style: look.clock, lock_motion: look.motion };
  return PRESETS.find((p) => Object.entries(p.look).every(([k, v]) => now[k] === v))?.id || null;
}

/** Lê o arquivo escolhido como data URL (para enviar a foto de fundo). */
export function readAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("Não consegui ler o arquivo."));
    reader.readAsDataURL(file);
  });
}
