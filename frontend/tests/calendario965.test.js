// V9.6.5: as contas do calendário.
import assert from "node:assert/strict";
import test from "node:test";
import { anda, daNuvem, diasDaVista, doDia, ehDia, horaDo, lembreteDo, paginaDoGoogle, rotuloDoDia, situacao, tituloDa } from "../src/utils/calendario.js";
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
