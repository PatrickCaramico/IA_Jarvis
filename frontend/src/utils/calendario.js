// V9.6.5: as contas do calendário. Datas são sempre "AAAA-MM-DD": sem fuso, nenhum dia escorrega.
export const VISTAS = [["mes", "Mês"], ["semana", "Semana"], ["dia", "Dia"]];
export const SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const SEMANA_INTEIRA = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];
const MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"];

const doIso = (iso) => new Date(`${iso}T00:00:00Z`);
const paraIso = (d) => d.toISOString().slice(0, 10);
const dois = (n) => String(n).padStart(2, "0");
export const diaDaSemana = (iso) => doIso(iso).getUTCDay();
export const hojeAqui = (agora = new Date()) => `${agora.getFullYear()}-${dois(agora.getMonth() + 1)}-${dois(agora.getDate())}`;
export const ehDia = (iso) => /^\d{4}-\d{2}-\d{2}$/.test(iso || "") && !Number.isNaN(doIso(iso).getTime()) && paraIso(doIso(iso)) === iso;

export function mais(iso, dias) {
  const d = doIso(iso);
  d.setUTCDate(d.getUTCDate() + dias);
  return paraIso(d);
}

/** Um passo para o lado. De 31/01, o mês seguinte é 28/02 (e não 3 de março). */
export function anda(vista, iso, n) {
  if (vista !== "mes") return mais(iso, vista === "semana" ? 7 * n : n);
  const d = doIso(iso);
  const alvo = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1));
  const ultimo = new Date(Date.UTC(alvo.getUTCFullYear(), alvo.getUTCMonth() + 1, 0)).getUTCDate();
  alvo.setUTCDate(Math.min(d.getUTCDate(), ultimo));
  return paraIso(alvo);
}

/** Os dias que a visão mostra. O mês vem em semanas inteiras, de domingo a sábado. */
export function diasDaVista(vista, iso) {
  if (vista === "dia") return [iso];
  const de = vista === "semana" ? iso : `${iso.slice(0, 7)}-01`;
  const inicio = mais(de, -diaDaSemana(de));
  const fim = vista === "semana" ? inicio : mais(anda("mes", de, 1), -1);
  const total = vista === "semana" ? 7 : Math.ceil((Math.round((doIso(fim) - doIso(inicio)) / 86_400_000) + 1) / 7) * 7;
  return Array.from({ length: total }, (_, i) => mais(inicio, i));
}

export function tituloDa(vista, iso) {
  const [ano, mes, dia] = iso.split("-").map(Number);
  if (vista === "mes") return `${MESES[mes - 1]} de ${ano}`;
  if (vista === "dia") return `${SEMANA_INTEIRA[diaDaSemana(iso)]}, ${dia} de ${MESES[mes - 1]}`;
  const dias = diasDaVista("semana", iso);
  const [de, ate] = [dias[0], dias[6]].map((d) => d.split("-").map(Number));
  return de[1] === ate[1] ? `${de[2]} a ${ate[2]} de ${MESES[de[1] - 1]}` : `${de[2]} de ${MESES[de[1] - 1]} a ${ate[2]} de ${MESES[ate[1] - 1]}`;
}

/** O que há num dia: datas especiais e compromissos (o que dura vários dias aparece em cada um). */
export function doDia(dados, iso) {
  return {
    datas: (dados?.datas || []).filter((d) => d.dia === iso),
    eventos: (dados?.eventos || []).filter((e) => e.de <= iso && e.ate >= iso)
      .sort((a, b) => Number(b.dia_todo) - Number(a.dia_todo) || (a.de < iso ? "" : a.inicio).localeCompare(b.de < iso ? "" : b.inicio)),
  };
}

/** "15:00 às 16:00", "o dia todo"; no que atravessa a noite, "desde 24/12, 22:00" e "até 02:00". */
export function horaDo(e, iso) {
  const curto = (d) => `${d.slice(8)}/${d.slice(5, 7)}`;
  if (e.dia_todo) return e.de === e.ate ? "o dia todo" : `de ${curto(e.de)} a ${curto(e.ate)}`;
  if (e.de === e.ate && e.inicio === "00:00" && e.fim === "00:00" && !e.instante) return "00:00 às 24:00"; // acaba na meia-noite seguinte
  if (e.de === e.ate) return e.fim && e.fim !== e.inicio ? `${e.inicio} às ${e.fim}` : e.inicio;
  if (iso === e.de) return `${e.inicio}, até ${curto(e.ate)}`;
  return iso === e.ate && e.fim ? `até ${e.fim}` : `desde ${curto(e.de)}, ${e.inicio}`;
}

/** O lembrete só é dito quando a agenda informa: o endereço iCal do Google não costuma trazer. */
export function lembreteDo(e) {
  const m = e.lembrete;
  if (m === null || m === undefined) return "";
  if (m === 0) return "lembrete na hora";
  if (m % 1440 === 0) return `lembrete ${m / 1440} dia${m === 1440 ? "" : "s"} antes`;
  return m % 60 === 0 ? `lembrete ${m / 60} h antes` : `lembrete ${m} min antes`;
}

const DOIS = (d) => `${d.slice(8, 10)}/${d.slice(5, 7)}`;
/** A leitura parou antes do fim do primeiro dia: não há "de… a…" para dizer (sairia ao contrário: "de 25/12 a 24/12"). */
const nenhumInteiro = (dados) => Boolean(dados.cobre?.ate && dados.cobre.ate < dados.cobre.de);
/** V9.6.5 (revisão do #267): li este dia? "sim", "parte" (o primeiro dia que o PC mandou vale a partir da hora em que mandou) ou "nao". */
export function leitura(dados, iso) {
  if (!dados?.conectado || !dados.em || dados.erro) return "nao";
  const c = dados.cobre;
  if (!c) return "sim";
  if (!c.ate || iso < c.de || iso > c.ate) return "nao";
  return c.hora && iso === c.de ? "parte" : "sim";
}

/** O que dizer do dia além dos compromissos. Só diz que não há nada quando a agenda daquele dia foi mesmo lida. */
export function notaDoDia(dados, iso) {
  if (!dados?.conectado || !dados.em || dados.erro) return "";
  const vazio = !doDia(dados, iso).eventos.length;
  const li = leitura(dados, iso);
  if (li === "sim") return vazio ? "Nenhum compromisso neste dia." : "";
  if (li === "parte") return `${vazio ? `Nenhum compromisso depois das ${dados.cobre.hora}. ` : ""}Do começo do dia, eu não sei.`;
  if (!dados.so_leitura) return "Há compromissos demais neste período e não li este dia inteiro. Abra por semana ou por dia.";
  if (nenhumInteiro(dados)) return "Não sei deste dia: há compromissos demais, e nenhum dia foi lido inteiro.";
  return dados.cobre.ate ? `Não sei deste dia: o PC mandou de ${DOIS(dados.cobre.de)} a ${DOIS(dados.cobre.ate)}.` : "Não sei deste dia: o PC não disse até quando leu a agenda.";
}

/** De quando é o que está na tela: { texto, erro }. */
export function situacao(dados, agora = new Date()) {
  if (!dados) return { texto: "Lendo a agenda…", erro: false };
  if (dados.aviso) return { texto: dados.aviso, erro: false };
  const em = dados.em ? `${dados.em.slice(0, 10) === hojeAqui(agora) ? "hoje" : `${dados.em.slice(8, 10)}/${dados.em.slice(5, 7)}`} às ${dados.em.slice(11, 16)}` : "";
  if (dados.erro) return { texto: `${dados.erro} ${em ? `Estes compromissos são de ${em}.` : "Não mostro compromissos até conseguir ler."}`, erro: true };
  const cortou = nenhumInteiro(dados) ? " Há compromissos demais: nenhum dia foi lido inteiro."
    : !dados.so_leitura && dados.cobre?.ate ? ` Há compromissos demais neste período: li até ${DOIS(dados.cobre.ate)}.` : "";
  return { texto: `${em ? `${dados.fonte} · atualizado ${em}` : dados.fonte}${dados.nota ? ` · ${dados.nota}` : ""}${cortou}`, erro: false };
}

/** O resumo do dia para quem usa leitor de tela. */
export function rotuloDoDia(dados, iso) {
  const { datas, eventos } = doDia(dados, iso);
  const partes = [tituloDa("dia", iso), ...datas.map((d) => d.nome)];
  if (eventos.length) partes.push(`${eventos.length} compromisso${eventos.length > 1 ? "s" : ""}`);
  const li = leitura(dados, iso);
  if (li === "sim" && !eventos.length) partes.push("sem compromissos");
  if (li === "parte") partes.push("começo do dia não conferido");
  if (li === "nao" && dados?.conectado && dados.em) partes.push(dados.erro ? "não conferido agora" : "agenda não conferida neste dia");
  return partes.join(", ");
}

export const paginaDoGoogle = (iso) => `https://calendar.google.com/calendar/r/day/${iso.split("-").map(Number).join("/")}`;

// As mesmas festas de backend/modules/datas_especiais.py (casos em backend/tests/dados/festas_do_ano.json): a nuvem não as recebe do PC
const FIXAS = { "01-01": "Ano Novo", "04-21": "Tiradentes", "05-01": "Dia do Trabalho", "06-12": "Dia dos Namorados", "09-07": "Independência", "10-12": "Dia das Crianças", "11-02": "Finados",
  "11-15": "Proclamação da República", "11-20": "Consciência Negra", "12-24": "véspera de Natal", "12-25": "Natal", "12-31": "véspera de Ano Novo" };

function pascoa(ano) {
  const a = ano % 19, b = Math.floor(ano / 100), c = ano % 100;
  const h = (19 * a + b - Math.floor(b / 4) - Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3) + 15) % 30;
  const l = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - h - (c % 4)) % 7;
  const m = h + l - 7 * Math.floor((a + 11 * h + 22 * l) / 451) + 114;
  return `${ano}-${dois(Math.floor(m / 31))}-${dois((m % 31) + 1)}`;
}

export function festasDoAno(ano) {
  const p = pascoa(ano);
  const segundoDomingo = (mes) => mais(`${ano}-${mes}-01`, ((7 - diaDaSemana(`${ano}-${mes}-01`)) % 7) + 7);
  return { ...Object.fromEntries(Object.entries(FIXAS).map(([md, nome]) => [`${ano}-${md}`, nome])), [p]: "Páscoa", [mais(p, -47)]: "Carnaval", [mais(p, -2)]: "Sexta-feira Santa",
    [mais(p, 60)]: "Corpus Christi", [segundoDomingo("05")]: "Dia das Mães", [segundoDomingo("08")]: "Dia dos Pais" };
}

const festasEntre = (de, ate) => [...new Set([de.slice(0, 4), ate.slice(0, 4)])].flatMap((ano) => Object.entries(festasDoAno(Number(ano))))
  .filter(([dia]) => dia >= de && dia <= ate).sort().map(([dia, nome]) => ({ dia, tipo: "festa", nome }));

const SO = { google: "Só a agenda principal do Google.", ical: "Só a agenda do endereço iCal." };
/** V9.6.5: fora de casa, pela nuvem: só os 7 dias que o PC mandou, com a hora em que mandou. Nada é completado. */
export function daNuvem(st, de, ate) {
  const eventos = (st?.agenda || []).map((e, i) => {
    const dia = String(e.inicio || "").slice(0, 10);
    const hora = String(e.inicio || "").slice(11, 16);
    const ultimo = ehDia(e.ate) && e.ate >= dia ? e.ate : dia;
    return { id: `nuvem-${i}`, titulo: e.titulo, dia_todo: !hora, de: dia, ate: ultimo, inicio: hora, fim: hora ? e.fim || "" : "", local: e.local || "", lembrete: null, link: "" };
  }).filter((e) => ehDia(e.de) && e.ate >= de && e.de <= ate);
  // PC ou nuvem de antes não dizem até que dia o compromisso vai: aí nenhum dia pode ser dito livre
  const sabeOFim = (st?.agenda || []).every((e) => ehDia(e.ate) && e.ate >= String(e.inicio || "").slice(0, 10));
  const c = sabeOFim ? st?.agenda_cobre : null;
  const em = st?.agenda_cobre?.em || String(st?.sincronizado_em || "").replace(" ", "T").slice(0, 16);
  return { de, ate, hoje: String(st?.agora || "").slice(0, 10), datas: ehDia(de) && ehDia(ate) ? festasEntre(de, ate) : [], eventos, conectado: Boolean(em), reservado: false, so_leitura: true, fonte: "Próximos 7 dias, enviados pelo PC", em, erro: "",
    cobre: c ? { de: c.em.slice(0, 10), hora: c.em.slice(11, 16), ate: c.ate } : { de: "", hora: "", ate: "" }, nota: `${SO[st?.agenda_cobre?.so] || ""} Aniversários e datas marcadas, só em casa.`.trim(),
    aviso: em ? "" : "O PC ainda não mandou a agenda para a nuvem." };
}
