// V9.6.2: aparência da tela de bloqueio (Configurações › Bloqueio › APARÊNCIA). O usuário pediu para deixar o
// bloqueio "com a cara dele": cor de destaque, fundo, relógio, frase de boas-vindas e intensidade da animação, mais
// temas prontos. Partes puras, testadas em tests/lockAppearance962.test.js; o CSS fica em lock-look.css.

// rgb = a cor do destaque no fundo e no núcleo quando está BLOQUEADO (os outros estados têm cor própria).
// V9.6.3: a cor de um estado (erro, RECONHECIDO, leitura, PIN) não pode ser a do bloqueado; nesses destaques o núcleo usa o tom vizinho (`nucleo`).
export const ACCENTS = {
  ciano: { label: "Ciano", rgb: "79, 220, 255", nucleo: "103, 232, 249" },
  azul: { label: "Azul", rgb: "96, 140, 255", nucleo: "50, 110, 255" },
  roxo: { label: "Roxo", rgb: "176, 122, 255", nucleo: "139, 92, 246" },
  vermelho: { label: "Vermelho", rgb: "255, 86, 86", nucleo: "255, 140, 66" },
  dourado: { label: "Dourado", rgb: "255, 196, 70" },
  verde: { label: "Verde", rgb: "74, 222, 128", nucleo: "200, 235, 90" },
};

export const BACKGROUNDS = {
  padrao: "Ciano e roxo",
  grade: "Grade holográfica",
  estrelas: "Céu estrelado",
  liso: "Escuro liso",
};

export const CLOCK_STYLES = { grande: "Grande", compacto: "Compacto", escondido: "Escondido" };
// V9.6.8: vale para o núcleo e para os bytes do desbloqueio (utils/desbloqueio.js). As chaves são as de antes: nada salvo se perde.
export const MOTIONS = { forte: "Completo", normal: "Discreto", leve: "Desligado (gasta menos o PC)" };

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
  return {
    accent: pick(p.lock_accent, ACCENTS, "ciano"),
    background: pick(p.lock_background, BACKGROUNDS, "padrao"),
    clock: pick(p.lock_clock_style, CLOCK_STYLES, "grande"),
    motion: pick(p.lock_motion, MOTIONS, "normal"),
  };
}

/** Atributos e variáveis CSS da tela de bloqueio. V9.6.3: foto e frase não aparecem mais nela (a escolha fica guardada). */
export function lockLookProps(prefs) {
  const look = lockLook(prefs);
  const accent = ACCENTS[look.accent];
  return {
    className: "lock-look",
    "data-lk-accent": look.accent,
    "data-lk-bg": look.background,
    "data-lk-clock": look.clock,
    "data-lk-motion": look.motion,
    style: { "--lk-rgb": accent.rgb, "--lk-nucleo": accent.nucleo || accent.rgb },
  };
}

/** O tema pronto que bate com as escolhas atuais (para marcar o botão), ou null. */
export function matchingPreset(prefs) {
  const look = lockLook(prefs);
  const now = { lock_accent: look.accent, lock_background: look.background, lock_clock_style: look.clock, lock_motion: look.motion };
  return PRESETS.find((p) => Object.entries(p.look).every(([k, v]) => now[k] === v))?.id || null;
}
