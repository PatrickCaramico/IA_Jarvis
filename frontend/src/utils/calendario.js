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

/** De quando é o que está na tela: { texto, erro }. */
export function situacao(dados, agora = new Date()) {
  if (!dados) return { texto: "Lendo a agenda…", erro: false };
  if (dados.aviso) return { texto: dados.aviso, erro: false };
  const em = dados.em ? `${dados.em.slice(0, 10) === hojeAqui(agora) ? "hoje" : `${dados.em.slice(8, 10)}/${dados.em.slice(5, 7)}`} às ${dados.em.slice(11, 16)}` : "";
  if (dados.erro) return { texto: `${dados.erro} ${em ? `Estes compromissos são de ${em}.` : "Não mostro compromissos até conseguir ler."}`, erro: true };
  return { texto: em ? `${dados.fonte} · atualizado ${em}` : dados.fonte, erro: false };
}

/** O resumo do dia para quem usa leitor de tela. */
export function rotuloDoDia(dados, iso) {
  const { datas, eventos } = doDia(dados, iso);
  const partes = [tituloDa("dia", iso), ...datas.map((d) => d.nome)];
  if (dados?.conectado && (eventos.length || dados.em)) partes.push(eventos.length ? `${eventos.length} compromisso${eventos.length > 1 ? "s" : ""}` : "sem compromissos");
  return partes.join(", ");
}

export const paginaDoGoogle = (iso) => `https://calendar.google.com/calendar/r/day/${iso.split("-").map(Number).join("/")}`;

/** V9.6.5: fora de casa, pela nuvem: só os 7 dias que o PC mandou, com a hora em que mandou. Nada é completado. */
export function daNuvem(st, de, ate) {
  const eventos = (st?.agenda || []).map((e, i) => {
    const dia = String(e.inicio || "").slice(0, 10);
    const hora = String(e.inicio || "").slice(11, 16);
    return { id: `nuvem-${i}`, titulo: e.titulo, dia_todo: !hora, de: dia, ate: dia, inicio: hora, fim: "", local: e.local || "", lembrete: null, link: "" };
  }).filter((e) => ehDia(e.de) && e.de >= de && e.de <= ate);
  const em = String(st?.sincronizado_em || "").replace(" ", "T").slice(0, 16);
  return { de, ate, hoje: String(st?.agora || "").slice(0, 10), datas: [], eventos, conectado: Boolean(em), reservado: false, so_leitura: true, fonte: "Próximos 7 dias, enviados pelo PC", em, erro: "",
    aviso: em ? "" : "O PC ainda não mandou a agenda para a nuvem." };
}
