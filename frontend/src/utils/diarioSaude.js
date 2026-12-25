// V9.6.3 (Atualização Baymax): regras da tela do diário de saúde, separadas para testar com node --test.
// Os dados vêm só de /api/diario-saude (cifrados no PC). Nada daqui é guardado no navegador.

export const ABAS = [["checkin", "Check-in"], ["dor", "Sintoma"], ["semana", "Semana"], ["registros", "Registros"]];

/** Cor da região conforme o nível que o senhor informou. O número aparece junto: a cor nunca é a única pista. */
export function corDoNivel(nivel) {
  if (nivel === null || nivel === undefined) return "#b48cff";
  if (nivel === 0) return "#4fdcff";
  if (nivel <= 3) return "#5ff0c0";
  if (nivel <= 6) return "#ffd25f";
  return nivel <= 8 ? "#ff9a4d" : "#ff5d78";
}

export const PERGUNTA = {
  qual: "O que é?",
  nivel: "De 0 a 10, qual é o nível?",
  onde: "Onde dói? Toque no corpo.",
  lado: "De que lado?",
  desde: "Desde quando?",
  confirmar: "É isso, senhor?",
};
export const DESDE = ["Agora há pouco", "Hoje", "Ontem", "Há alguns dias", "Há semanas"];

// O corpo, desenho próprio, em duas vistas. x menor que 100 é a esquerda de quem olha: de frente, é o lado DIREITO da
// pessoa; de costas, o esquerdo. As regiões com lado são desenhadas uma vez e espelhadas.
const BRACO = [["ombro", "M86 79C70 81 57 85 53 101L66 107C69 99 76 92 85 89Z"], ["braco", "M52 104L65 109L60 139L45 136ZM43 159L58 160L51 196L39 194Z"],
  ["cotovelo", "M44 139L60 142L58 157L42 156Z"], ["mao", "M38 197L51 199C54 210 50 223 44 225C36 223 34 210 38 197Z"]];
const PERNA = [["coxa", "M64 206L84 210L98 203L96 266L71 266Z"], ["joelho", "M71 269L96 269L95 288L73 288Z"], ["perna", "M73 291L95 291L92 352L78 352Z"],
  ["pe", "M78 355L92 355L93 369C89 375 70 376 66 371C66 364 76 363 78 355Z"]];
const TOPO = "M78 28C76 2 124 2 122 28Z";
const PESCOCO = "M90 64L110 64L112 77L88 77Z";
export const CORPO = {
  frente: {
    centro: [["cabeca", TOPO], ["olhos", "M78 30L122 30L121 40L79 40Z"], ["rosto", "M79 42L121 42C120 54 110 63 100 63C90 63 80 54 79 42Z"],
      ["garganta", PESCOCO], ["peito", "M87 90L113 90C126 93 133 102 133 114L131 134L69 134L67 114C67 102 74 93 87 90Z"],
      ["barriga", "M69 137L131 137L128 170L72 170Z"], ["ventre", "M75 173L125 173C125 185 116 196 100 200C84 196 75 185 75 173Z"]],
    lados: [["ouvido", "M75 30C69 30 69 46 75 46Z"], ...BRACO, ["quadril", "M72 173C67 183 64 192 64 203L84 207C85 203 86 200 88 197C79 191 73 183 72 173Z"], ...PERNA],
  },
  costas: {
    centro: [["cabeca", TOPO], ["nuca", "M78 30L122 30C122 48 113 62 100 62C87 62 78 48 78 30Z"], ["pescoco", PESCOCO],
      ["costas", "M87 90L113 90C126 93 133 102 133 114L130 142L70 142L67 114C67 102 74 93 87 90Z"], ["lombar", "M70 145L130 145L127 172L73 172Z"]],
    lados: [...BRACO, ["quadril", "M73 175L99 175L99 200L84 207L64 203C64 192 68 184 73 175Z"], ...PERNA],
  },
};

/** As áreas tocáveis de uma vista: [{ id, d, espelho }]. */
export function areas(vista) {
  const { centro, lados } = CORPO[vista];
  const [aqui, la] = vista === "frente" ? ["d", "e"] : ["e", "d"];
  return [...centro.map(([id, d]) => ({ id, d, espelho: false })),
    ...lados.flatMap(([id, d]) => [{ id: `${id}_${aqui}`, d, espelho: false }, { id: `${id}_${la}`, d, espelho: true }])];
}

const temLado = (id) => /_[ed]$/.test(id);

/** O toque: muda o ponto; com "mais de um lugar", soma. Tocar de novo no que está marcado tira. */
export function tocar(atuais, id, varios) {
  if (atuais.includes(id)) return atuais.filter((r) => r !== id);
  return varios ? [...atuais, id] : [id];
}

export function doisLados(atuais) {
  return [...new Set(atuais.flatMap((r) => (temLado(r) ? [r.replace(/_[ed]$/, "_d"), r.replace(/_[ed]$/, "_e")] : [r])))];
}
export const podeDoisLados = (atuais) => doisLados(atuais).length > atuais.length;

export function nomes(ids, regioes) {
  const n = ids.map((id) => regioes.find((r) => r.id === id)?.nome).filter(Boolean);
  return n.length > 1 ? `${n.slice(0, -1).join(", ")} e ${n.at(-1)}` : n[0] || "";
}

/** V9.6.3 (Modo Sintoma): o corpo só aparece quando o sintoma tem lugar: dor, ou "outro" que citou uma parte do corpo. */
export const temHolograma = (s) => Boolean(s?.tipo) && (s.tipo === "dor" || s.regioes.length > 0 || Boolean(s.sem_lado));
/** "De que lado?": os três toques, cada um já com o que estava marcado antes. */
export function lados(s) {
  const [d, e] = [`${s.sem_lado}_d`, `${s.sem_lado}_e`];
  return [["DIREITO", [d]], ["ESQUERDO", [e]], ["DOS DOIS LADOS", [d, e]]].map(([nome, r]) => [nome, [...s.regioes, ...r]]);
}
/** No check-in, estas respostas abrem o Modo Sintoma sem repetir o que já foi respondido. */
export const abreSintoma = (estado) => ["com_dor", "mal"].includes(estado);
/** No fechamento, com um rever já marcado: diz que o novo horário troca o anterior. `rever` já vem pronto da rota. */
export const avisoTroca = (rever) => (rever ? ` Já combinamos às ${rever}: escolher outro horário troca esse por este.` : "");
export const HORAS_REVER = [2, 4, 8];

/** O que o senhor vai confirmar, em linhas. */
export function resumoDor(dor, regioes, tipo) {
  const rotulo = tipo?.rotulo || "tomou";
  return [["O que", dor.tipo === "outro" ? dor.qual || "" : tipo?.nome || ""], ["Onde", nomes(dor.regioes, regioes)], ["Nível", dor.nivel === null || dor.nivel === undefined ? "" : `${dor.nivel} de 10`], ["Desde", dor.desde || ""], [rotulo[0].toUpperCase() + rotulo.slice(1), dor.tomou || ""]]
    .filter(([, v]) => v);
}

/** Abre a janela aqui? Só no aparelho que pediu (sem dono, no PC onde o JARVIS roda). */
export function abreAqui(msg, meuId, noPc) {
  if (!ABAS.some(([id]) => id === msg?.aba)) return false;
  return msg.client_id ? msg.client_id === meuId : noPc;
}

/** O que a prévia mostrou, com a versão de cada registro: se algum mudou depois, o backend recusa e nada muda. */
export const versoesDe = (registros) => Object.fromEntries(registros.map((r) => [r.id, r.versao]));

/** Anotações da consulta que somem se estes registros forem apagados: ela é feita das dores. As já escolhidas não contam. */
export function consultasJunto(registros, ids) {
  return registros.filter((r) => r.tipo === "consulta" && !ids.includes(r.id) && r.dores.every((d) => ids.includes(d)));
}

/** A última escolha feita no aviso, só com os registros que ainda estão como ela deixou. null: não há mais o que desfazer. */
export function escolhaViva(feito, registros) {
  if (!feito) return null;
  const campo = feito.acao === "guardar" ? "guardado" : "pode_sair";
  const ids = feito.ids.filter((id) => registros.some((r) => r.id === id && r[campo]));
  if (ids.length === feito.ids.length) return feito;
  return ids.length ? { ...feito, ids } : null;
}

/** O botão de prazo de um registro: [ação, texto], ou null (a anotação da consulta segue as dores dela). */
export function botaoPrazo(r) {
  if (r.tipo === "consulta") return null;
  if (r.guardado) return ["desfazer", "VOLTAR AO PRAZO"];
  return r.pode_sair ? ["desfazer", "DESFAZER “PODE SAIR”"] : ["guardar", "GUARDAR SEM PRAZO"];
}

/** V9.6.5: a pergunta da manhã; a de ontem lembra a data especial, se foi uma. */
export const perguntaDaManha = ({ passo, data }) => (passo === "sono" ? "Como foi a noite de sono?" : data ? `E ontem, ${data}, como foi?` : "E ontem, como foi?");
/** O que o senhor vai confirmar: só as respostas que deu. */
export const resumoManha = (m) => [["Sono", m.sono ? `dormiu ${m.sono}` : ""], ["Energia", m.energia ? `${m.energia} de 5` : ""], ["Ontem", m.ontem || ""]].filter(([, v]) => v);
/** De onde veio o registro, com a data. */
export const fonteDo = (r) => (r.tipo === "consulta" ? `anotado a seu pedido em ${quando(r.em)}` : r.fonte ? `${r.fonte}` : `o senhor contou em ${quando(r.em)}`);

export const quando = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");
