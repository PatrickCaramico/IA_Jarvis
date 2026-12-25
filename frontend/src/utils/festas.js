// V9.6.4: Modo Festas. A mesma regra de backend/modules/festas.py (casos em backend/tests/dados/festas_datas.json).
// O PC manda as preferências já conferidas; sem "festas" nelas (PC antigo ou nuvem sem a cópia), não há tema.
export const PADRAO = { ativo: true, natal: ["12-24", "12-26"], ano_novo: ["12-31", "01-01"], desligado: "" };
export const NOMES = { natal: "Natal", ano_novo: "Ano Novo" };
export const MAX_DIAS = 45;
/** Quantos dias o período tem (o começo e o fim contam). */
export function diasDe([de, ate]) {
  const dia = (md, ano) => Date.UTC(ano, Number(md.slice(0, 2)) - 1, Number(md.slice(3)));
  return Math.round((dia(ate, ate >= de ? 2024 : 2025) - dia(de, 2024)) / 86_400_000) + 1;
}
const dois = (n) => String(n).padStart(2, "0");

function chaveDe(festa, [de, ate], agora) {
  const ano = agora.getFullYear();
  const md = `${dois(agora.getMonth() + 1)}-${dois(agora.getDate())}`;
  if (de <= ate) return md >= de && md <= ate ? `${festa}-${ano}` : "";
  if (md >= de) return `${festa}-${ano}`;
  return md <= ate ? `${festa}-${ano - 1}` : ""; // 31/12 e 1/1 são a mesma festa
}

/** { festa: "natal" | "ano_novo" | "", chave }. Nos dias em comum, vale o Ano Novo. */
export function temaDe(cfg, agora = new Date()) {
  if (!cfg) return { festa: "", chave: "" };
  const c = { ...PADRAO, ...cfg };
  for (const festa of ["ano_novo", "natal"]) {
    const chave = chaveDe(festa, c[festa], agora);
    if (chave) return { festa: c.ativo && c.desligado !== chave ? festa : "", chave };
  }
  return { festa: "", chave: "" };
}

/** Outro modo no comando: o tema espera (as datas não mudam). `contexto` é o "modo" da tela Hoje. */
export function esperaOutroModo(prefs = {}, contexto = "") {
  const fa = prefs.modo_fa || {};
  return Boolean(prefs.fan_mode_enabled || prefs.modo_gamer?.ativo || (fa.ativo && !fa.assistido)
    || ["gamer", "estudio", "foco", "partida", "jogo"].includes(contexto));
}

/** Os flocos: posição, tamanho e tempo fixos (sem sorteio, a neve não salta quando a tela redesenha). */
export const FLOCOS = Array.from({ length: 14 }, (_, i) => ({
  x: (i * 37 + 11) % 100, tam: 3 + ((i * 5) % 4), dura: 16 + ((i * 7) % 11), atraso: -((i * 13) % 26), desvio: ((i * 17) % 60) - 30,
}));
