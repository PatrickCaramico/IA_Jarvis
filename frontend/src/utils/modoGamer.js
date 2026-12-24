// V9.6.3: Modo Gamer — estado que a tela desenha (chave "modo_gamer" das preferências). As regras ficam no backend
// (modules/modo_gamer.py). Puro, testado em tests/modoGamer.test.js.
export const AVISOS = [
  ["timer", "Timers e alarmes"],
  ["lembrete", "Lembretes"],
  ["remedio", "Remédios"],
  ["compromisso", "Compromissos"],
  ["vigia", "Segurança"],
  ["mundo", "Temporal e alertas da região"],
  ["cpu_high", "PC sobrecarregado"],
  ["guardiao", "Backup e disco"],
];

const PADRAO = { ativo: false, avisar: ["timer", "lembrete", "remedio", "compromisso", "vigia"], resposta: "silencio",
  guias: ["https://www.youtube.com", "https://www.netflix.com"], apps: [], monitor: 0, spotify: "aberto" };

export const normalize = (raw) => ({ ...PADRAO, ...(raw || {}) });
export const lista = (txt) => String(txt || "").split("\n").map((l) => l.trim()).filter(Boolean);
export const texto = (itens) => (itens || []).join("\n");
export const trocar = (itens, id) => (itens.includes(id) ? itens.filter((x) => x !== id) : [...itens, id]);
