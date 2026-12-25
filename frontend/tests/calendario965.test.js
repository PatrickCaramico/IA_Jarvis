// V9.6.5: as contas do calendário.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { anda, daNuvem, diasDaVista, doDia, ehDia, festasDoAno, horaDo, leitura, notaDoDia, lembreteDo, paginaDoGoogle, rotuloDoDia, situacao, tituloDa } from "../src/utils/calendario.js";
import { menuItems } from "../src/utils/menu.js";

const EV = (m) => ({ id: m.titulo, titulo: "x", dia_todo: false, ate: m.de, inicio: "10:00", fim: "11:00", local: "", lembrete: null, ...m });

test("o mês vem em semanas inteiras, de domingo a sábado, na virada do ano e em fevereiro de quatro semanas", () => {
  const dez = diasDaVista("mes", "2026-12-25");
  assert.deepEqual([dez[0], dez.at(-1), dez.length], ["2026-11-29", "2027-01-02", 35]);
  const fev = diasDaVista("mes", "2026-02-10");
  assert.deepEqual([fev[0], fev.at(-1), fev.length], ["2026-02-01", "2026-02-28", 28]);
  assert.equal(diasDaVista("mes", "2026-08-01").length, 42);
  assert.deepEqual(diasDaVista("semana", "2026-12-31").slice(-2), ["2027-01-01", "2027-01-02"]);
});

test("andar um mês não pula o mês curto; semana e dia andam certo", () => {
  assert.equal(anda("mes", "2027-01-31", 1), "2027-02-28");
  assert.equal(anda("mes", "2027-01-15", -1), "2026-12-15");
  assert.equal(anda("semana", "2026-12-28", 1), "2027-01-04");
  assert.equal(anda("dia", "2026-12-31", 1), "2027-01-01");
});

test("títulos e datas inválidas", () => {
  assert.equal(tituloDa("mes", "2026-12-01"), "dezembro de 2026");
  assert.equal(tituloDa("dia", "2026-12-25"), "sexta, 25 de dezembro");
  assert.equal(tituloDa("semana", "2026-12-31"), "27 de dezembro a 2 de janeiro");
  assert.equal(ehDia("2026-02-30"), false);
  assert.equal(ehDia(""), false);
});

test("o que dura vários dias aparece em todos, com a hora certa em cada um", () => {
  const e = EV({ titulo: "Festa", de: "2026-12-24", ate: "2026-12-25", inicio: "22:00", fim: "02:00" });
  const dados = { eventos: [EV({ titulo: "Café", de: "2026-12-25", inicio: "08:00" }), e], datas: [] };
  assert.deepEqual(doDia(dados, "2026-12-25").eventos.map((x) => x.titulo), ["Festa", "Café"]);
  assert.equal(horaDo(e, "2026-12-24"), "22:00, até 25/12");
  assert.equal(horaDo(e, "2026-12-25"), "até 02:00");
  assert.equal(horaDo(EV({ de: "2026-12-24", ate: "2026-12-26", dia_todo: true }), "2026-12-25"), "de 24/12 a 26/12");
  assert.equal(doDia(dados, "2026-12-26").eventos.length, 0);
});

test("lembrete só quando a agenda informa", () => {
  assert.deepEqual([null, undefined, 0, 30, 120, 1440, 2880].map((lembrete) => lembreteDo({ lembrete })),
    ["", "", "lembrete na hora", "lembrete 30 min antes", "lembrete 2 h antes", "lembrete 1 dia antes", "lembrete 2 dias antes"]);
});

test("situação: hora da leitura, cópia antiga com erro e nada lido", () => {
  const agora = new Date("2026-12-25T12:00:00");
  const base = { conectado: true, fonte: "Google Agenda", erro: "", aviso: "", em: "2026-12-25T11:50" };
  assert.deepEqual(situacao(base, agora), { texto: "Google Agenda · atualizado hoje às 11:50", erro: false });
  assert.match(situacao({ ...base, em: "2026-12-24T09:00", erro: "Sem conexão." }, agora).texto, /são de 24\/12 às 09:00/);
  assert.match(situacao({ ...base, em: "", erro: "Sem conexão." }, agora).texto, /Não mostro compromissos/);
  // sem leitura, o leitor de tela também não ouve "sem compromissos"
  assert.equal(rotuloDoDia({ ...base, em: "", datas: [], eventos: [] }, "2026-12-25"), "sexta, 25 de dezembro");
});

test("pela nuvem: só o que o PC mandou, com a hora, e só leitura", () => {
  const st = { sincronizado_em: "2026-12-25 08:00:10", agora: "2026-12-25 12:00:00", agenda: [{ titulo: "Dentista", inicio: "2026-12-28T15:00:00", local: "Centro" }, { titulo: "Longe", inicio: "2027-02-01" }] };
  const d = daNuvem(st, "2026-12-01", "2026-12-31");
  assert.deepEqual(d.eventos.map((e) => [e.titulo, e.inicio, e.lembrete]), [["Dentista", "15:00", null]]);
  assert.equal(d.so_leitura, true);
  assert.equal(d.em, "2026-12-25T08:00");
  assert.equal(daNuvem({}, "2026-12-01", "2026-12-31").conectado, false);
});

test("menu no PC e no celular; a página do Google abre no dia", () => {
  for (const remoto of [false, true]) assert.ok(menuItems({ remoto }).some((i) => i.key === "nav:calendario"));
  assert.equal(paginaDoGoogle("2026-12-05"), "https://calendar.google.com/calendar/r/day/2026/12/5");
});

// ------------------------------------------------------------------ revisão do #267
test("nuvem: só afirma dia livre dentro do que o PC leu, na tela e no leitor de tela", () => {
  const st = { sincronizado_em: "2026-12-25 12:00:10", agora: "2026-12-26 12:00:00", agenda_cobre: { em: "2026-12-25T08:00", ate: "2026-12-31" }, agenda: [{ titulo: "Dentista", inicio: "2026-12-28T15:00:00", ate: "2026-12-28", fim: "16:00" }] };
  const d = daNuvem(st, "2026-11-29", "2027-01-31");
  assert.equal(d.em, "2026-12-25T08:00"); // a hora em que a agenda foi lida, não a do último envio
  assert.deepEqual(["2026-12-24", "2026-12-25", "2026-12-26", "2026-12-31", "2027-01-01"].map((x) => leitura(d, x)), ["nao", "parte", "sim", "sim", "nao"]);
  assert.equal(notaDoDia(d, "2026-12-26"), "Nenhum compromisso neste dia.");
  assert.match(rotuloDoDia(d, "2026-12-26"), /sem compromissos/);
  assert.match(notaDoDia(d, "2026-12-25"), /depois das 08:00\. Do começo do dia, eu não sei/);
  assert.equal(notaDoDia(d, "2026-12-28"), "");
  for (const fora of ["2026-12-10", "2027-01-05"]) {
    assert.match(notaDoDia(d, fora), /Não sei deste dia: o PC mandou de 25\/12 a 31\/12/);
    assert.match(rotuloDoDia(d, fora), /agenda não conferida/);
    assert.doesNotMatch(notaDoDia(d, fora) + rotuloDoDia(d, fora), /Nenhum|sem compromissos/);
  }
  const semSaber = daNuvem({ ...st, agenda_cobre: null, agenda: [] }, "2026-12-01", "2026-12-31"); // agenda desconectada no PC, ou nuvem antiga
  assert.match(notaDoDia(semSaber, "2026-12-26"), /não disse até quando/);
  assert.doesNotMatch(rotuloDoDia(semSaber, "2026-12-26"), /sem compromissos/);
});

test("nuvem: as festas continuam e a falta de aniversários é dita", () => {
  const d = daNuvem({ sincronizado_em: "2026-12-25 08:00:10" }, "2026-12-20", "2027-01-05");
  assert.deepEqual(d.datas.map((x) => x.nome), ["véspera de Natal", "Natal", "véspera de Ano Novo", "Ano Novo"]);
  assert.match(situacao(d).texto, /Aniversários e datas marcadas, só em casa/);
  const casos = JSON.parse(readFileSync(new URL("../../backend/tests/dados/festas_do_ano.json", import.meta.url), "utf8"));
  for (const [ano, festas] of Object.entries(casos)) assert.deepEqual(festasDoAno(Number(ano)), festas);
});

test("agenda grande demais: diz até onde leu e não afirma dia livre depois", () => {
  const d = { conectado: true, fonte: "Google Agenda", nota: "Só a agenda principal do Google.", em: "2026-12-25T11:50", erro: "", datas: [], eventos: [], cobre: { de: "2026-12-01", hora: "", ate: "2026-12-09" } };
  assert.match(situacao(d).texto, /Só a agenda principal do Google\. Há compromissos demais neste período: li até 09\/12/);
  assert.equal(leitura(d, "2026-12-05"), "sim");
  assert.match(notaDoDia(d, "2026-12-15"), /compromissos demais/);
  assert.doesNotMatch(rotuloDoDia({ ...d, erro: "Sem conexão." }, "2026-12-05"), /sem compromissos/);
});

test("editar usa o link do próprio compromisso; sem link, abre o dia", () => {
  const tela = readFileSync(new URL("../src/components/Calendario.jsx", import.meta.url), "utf8");
  assert.match(tela, /e\.link && <button[^>]*onClick=\{\(\) => onAbrir\(e\.link\)\}/);
  assert.match(tela, /ABRIR O DIA NO GOOGLE/);
});

// ------------------------------------------------------------------ revisão do #269
const COBRE = { em: "2026-12-25T08:00", ate: "2026-12-31", so: "google" };
test("nuvem: viagem e evento que atravessa a noite aparecem em todos os dias deles", () => {
  const d = daNuvem({ agora: "2026-12-25 12:00:00", agenda_cobre: COBRE, agenda: [
    { titulo: "Viagem", inicio: "2026-12-28", ate: "2026-12-30", fim: "" }, { titulo: "Festa", inicio: "2026-12-26T22:00:00", ate: "2026-12-27", fim: "02:00" }] }, "2026-12-01", "2026-12-31");
  for (const [dia, titulo] of [["2026-12-26", "Festa"], ["2026-12-27", "Festa"], ["2026-12-28", "Viagem"], ["2026-12-29", "Viagem"], ["2026-12-30", "Viagem"]]) {
    assert.deepEqual(doDia(d, dia).eventos.map((e) => e.titulo), [titulo]);
    assert.equal(notaDoDia(d, dia), "");
    assert.match(rotuloDoDia(d, dia), /1 compromisso/);
  }
  assert.equal(horaDo(d.eventos[1], "2026-12-27"), "até 02:00");
  assert.equal(notaDoDia(d, "2026-12-31"), "Nenhum compromisso neste dia.");
  // aberto no meio da viagem: o que começou antes do período também entra
  assert.equal(daNuvem({ agenda_cobre: COBRE, agenda: [{ titulo: "Viagem", inicio: "2026-12-28", ate: "2026-12-30" }] }, "2026-12-30", "2026-12-30").eventos.length, 1);
});

test("nuvem: sem saber até que dia o compromisso vai, nenhum dia é dito livre", () => {
  const d = daNuvem({ agenda_cobre: COBRE, agenda: [{ titulo: "Viagem", inicio: "2026-12-28" }] }, "2026-12-01", "2026-12-31");
  assert.doesNotMatch(notaDoDia(d, "2026-12-29") + rotuloDoDia(d, "2026-12-29"), /Nenhum|sem compromissos/);
});

test("nuvem: diz qual agenda foi lida, junto do que só há em casa", () => {
  const nota = (so) => daNuvem({ agenda_cobre: { ...COBRE, so }, agenda: [] }, "2026-12-01", "2026-12-31").nota;
  assert.match(nota("google"), /^Só a agenda principal do Google\. Aniversários e datas marcadas, só em casa\.$/);
  assert.match(nota("ical"), /^Só a agenda do endereço iCal\./);
  // PC ou nuvem de antes não dizem qual foi: a tela também não diz
  for (const n of [nota(""), nota(undefined), daNuvem({}, "2026-12-01", "2026-12-31").nota]) assert.equal(n, "Aniversários e datas marcadas, só em casa.");
});

test("nenhum dia lido inteiro: diz isso, e nunca um período ao contrário", () => {
  const nuvem = daNuvem({ agenda_cobre: { ...COBRE, ate: "2026-12-24" }, agenda: [] }, "2026-12-01", "2026-12-31");
  const casa = { conectado: true, fonte: "Google Agenda", nota: "", em: "2026-12-25T11:50", erro: "", datas: [], eventos: [], cobre: { de: "2026-12-01", hora: "", ate: "2026-11-30" } };
  for (const d of [nuvem, casa]) {
    assert.match(situacao(d).texto, /nenhum dia foi lido inteiro/);
    assert.doesNotMatch(situacao(d).texto + notaDoDia(d, "2026-12-25"), /24\/12|30\/11|Nenhum compromisso/);
  }
  assert.match(notaDoDia(nuvem, "2026-12-25"), /nenhum dia foi lido inteiro/);
});

// ------------------------------------------------------------------ revisão do #271
test("nuvem: fim antes do começo não vale como fim, e nenhum dia é dito livre", () => {
  const d = daNuvem({ agenda_cobre: COBRE, agenda: [{ titulo: "Viagem", inicio: "2026-12-28", ate: "2026-12-01" }] }, "2026-12-01", "2026-12-31");
  assert.deepEqual(doDia(d, "2026-12-28").eventos.map((e) => e.titulo), ["Viagem"]);
  assert.doesNotMatch(notaDoDia(d, "2026-12-29") + rotuloDoDia(d, "2026-12-29"), /Nenhum|sem compromissos/);
});

test("das 00:00 às 00:00: 24 horas ou só um instante", () => {
  const e = { dia_todo: false, de: "2026-12-28", ate: "2026-12-28", inicio: "00:00", fim: "00:00" };
  assert.equal(horaDo(e, "2026-12-28"), "00:00 às 24:00");
  assert.equal(horaDo({ ...e, instante: true }, "2026-12-28"), "00:00");
});
