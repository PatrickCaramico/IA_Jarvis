import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { criarBuscaLenta } from "../src/utils/buscaLenta.js";
import { montaHoje } from "../src/utils/cloudHoje.js";
import { falarSegurando } from "../src/utils/falarSegurando.js";

const base = { agora: "2026-12-24 15:00", sincronizado_em: "2026-12-24 14:58" };
const evento = (x = {}) => ({ button: 0, detail: 1, pointerId: 1, ...x });
const ler = (p) => readFileSync(new URL(p, import.meta.url), "utf8").replaceAll("\r\n", "\n");

test("Hoje pela nuvem: agenda, conta, lembretes e clima, com o vencido antes de tudo", () => {
  const d = montaHoje({
    st: { ...base, agenda: [{ inicio: "2026-12-25T10:00:00", titulo: "Dentista" }, { inicio: "2026-12-24T09:00:00", titulo: "Já passou" }], lembretes: [{ data_hora: "2026-12-24 18:00", texto: "Pão" }], alarmes: [] },
    fin: { proximos: [{ nome: "luz", data: "2026-12-23" }, { nome: "seguro", data: "2027-01-20" }] },
    clima: { temperature: 24, week: [{ min: 18, max: 28, desc: "sol" }] },
  });
  assert.deepEqual(d.cartoes.map((c) => c.id), ["pendencia", "compromisso", "lembretes", "clima"]);
  assert.equal(d.cartoes[0].detalhe, "venceu ontem");
  assert.equal(d.cartoes[1].detalhe, "amanhã, às 10:00");
  assert.ok(d.cartoes.every((c) => !c.velho));
  assert.equal(d.pc.estado, "ligado");
});

test("Hoje pela nuvem: PC sem sinal marca o que veio dele, e nada pendente fica vazio", () => {
  const st = { ...base, sincronizado_em: "2026-12-23 20:00", agenda: [{ inicio: "2026-12-24T18:00:00", titulo: "Jantar" }], lembretes: [{ data_hora: "2026-12-24 18:00", texto: "Pão" }] };
  const d = montaHoje({ st });
  assert.match(d.cartoes[0].velho, /Do PC, 23\/12 20:00/);
  assert.equal(d.cartoes[1].velho, ""); // o lembrete mora na nuvem também: vale daqui
  assert.match(d.pc.texto, /sem sinal desde/);
  assert.deepEqual(montaHoje({ st: base }).cartoes, []);
});

function botao() {
  const v = { aberto: false, t: 1000, alternou: 0, cancelou: 0, vibrou: 0 };
  v.h = falarSegurando({
    aberto: () => v.aberto, alternar: () => { v.aberto = !v.aberto; v.alternou += 1; }, cancelar: () => { v.aberto = false; v.cancelou += 1; },
    ficouAberto: () => { v.vibrou += 1; }, agora: () => v.t,
  });
  return v;
}

test("segurar para falar: soltar envia; toque rápido liga e avisa; soltar depois do silêncio não reabre", () => {
  const v = botao(); const { h } = v;
  h.onPointerDown(evento()); v.t += 1500; h.onPointerUp(evento()); h.onClick(evento());
  assert.deepEqual([v.aberto, v.alternou, v.cancelou], [false, 2, 0]);
  h.onPointerDown(evento()); v.t += 100; h.onPointerUp(evento()); h.onClick(evento());
  assert.deepEqual([v.aberto, v.vibrou], [true, 1]); // toque rápido: continua ouvindo, e o celular vibra
  h.onPointerDown(evento()); v.t += 100; h.onPointerUp(evento());
  assert.deepEqual([v.aberto, v.vibrou], [false, 1]); // segundo toque fecha
  h.onPointerDown(evento()); v.aberto = false; v.t += 3000; h.onPointerUp(evento());
  assert.equal(v.aberto, false);
  h.onClick(evento({ detail: 0 }));
  assert.equal(v.aberto, true); // teclado
});

test("segurar para falar: toque interrompido descarta, mesmo rápido, e não envia", () => {
  for (const ms of [50, 2000]) {
    const v = botao();
    v.h.onPointerDown(evento()); v.t += ms; v.h.onPointerCancel(evento());
    assert.deepEqual([v.aberto, v.alternou, v.cancelou], [false, 1, 1]);
    v.h.onPointerUp(evento());
    assert.equal(v.alternou, 1);
  }
});

test("segurar para falar: o segundo dedo não solta nem cancela a fala do primeiro", () => {
  const v = botao(); const outro = evento({ pointerId: 2 });
  v.h.onPointerDown(evento()); v.t += 1000;
  v.h.onPointerDown(outro); v.h.onPointerUp(outro); v.h.onPointerCancel(outro);
  assert.deepEqual([v.aberto, v.alternou, v.cancelou], [true, 1, 0]);
  v.h.onPointerUp(evento());
  assert.equal(v.aberto, false);
});

test("segurar para falar: soltou antes de o microfone abrir, ele não abre depois", () => {
  const v = botao();
  v.h.onPointerDown(evento()); v.aberto = false; // o navegador ainda pede a permissão
  v.t += 900; v.h.onPointerUp(evento());
  assert.deepEqual([v.alternou, v.cancelou], [1, 1]);
  const src = ler("../src/hooks/useSpeechRecognition.js");
  const abrir = src.slice(src.indexOf("await navigator.mediaDevices.getUserMedia"), src.indexOf("const rec = new SR()"));
  assert.match(abrir, /if \(canceledRef\.current\)/);
  assert.doesNotMatch(abrir, /canceledRef\.current = false/); // zerar aqui apagaria o cancelamento
});

test("celular: microfone protegido também de 761 a 900 px, e alvos de 44 px", () => {
  const css = ler("../src/mobile.css");
  const bloco = css.slice(css.indexOf("@media (max-width: 900px), (pointer: coarse)"));
  assert.match(bloco, /\.hl-mic \{ touch-action: none/);
  assert.match(bloco, /\.hl-view \{ min-width: 44px; min-height: 44px/);
  assert.match(bloco, /\.hl-btn-power \{ min-width: 44px; min-height: 44px/);
  assert.doesNotMatch(css, /\.hl-(view|btn-power) \{[^}]*40px/);
});

test("Hoje pela nuvem: avisos guardados e lembrete vencido, com a idade do que veio do PC", () => {
  const st = { ...base, sincronizado_em: "2026-12-23 20:00", atencao: { n: 3, titulo: "entregas" }, vencidos: [{ data_hora: "2026-12-23 21:00", texto: "Ligar" }] };
  const d = montaHoje({ st });
  const avisos = d.cartoes.find((c) => c.id === "avisos");
  assert.deepEqual([avisos.valor, avisos.detalhe], ["3 avisos", "Entregas"]);
  assert.match(avisos.velho, /Do PC, 23\/12 20:00/);
  const l = d.cartoes.find((c) => c.id === "lembretes");
  assert.deepEqual([l.titulo, l.detalhe], ["Lembrete vencido", "venceu ontem, às 21:00"]);
  const hojeTem = montaHoje({ st: { ...st, lembretes: [{ data_hora: "2026-12-24 18:00", texto: "Pão" }] } }).cartoes.find((c) => c.id === "lembretes");
  assert.equal(hojeTem.valor, "Pão");
  assert.match(hojeTem.detalhe, /1 vencido/);
  assert.equal(montaHoje({ st: { ...base, atencao: { n: 0 } } }).cartoes.length, 0);
});

test("clima e contas fora do ar: espera crescente, uma busca por vez, e o valor antigo diz de quando é", async () => {
  let t = 0; let buscas = 0; let cai = true;
  const lento = criarBuscaLenta(() => t);
  const buscar = async () => { buscas += 1; if (cai) throw new Error("fora"); return { ok: buscas }; };
  assert.deepEqual(await lento("clima", buscar), { valor: null, velho: 0 });
  t = 30_000; await lento("clima", buscar);
  assert.equal(buscas, 1); // antes tentava a cada atualização da tela
  t = 61_000; await lento("clima", buscar); t = 125_000; await lento("clima", buscar);
  assert.equal(buscas, 2); // a segunda falha espera 2 minutos
  cai = false; t = 200_000;
  const [a, b] = await Promise.all([lento("clima", buscar), lento("clima", buscar)]);
  assert.deepEqual([buscas, a.valor.ok, b.valor.ok, a.velho], [3, 3, 3, 0]);
  cai = true; t += 16 * 60_000;
  assert.deepEqual(await lento("clima", buscar), { valor: { ok: 3 }, velho: 200_000 });
  const c = montaHoje({ st: base, clima: { temperature: 20, week: [{ min: 1, max: 2 }] }, velhos: { clima: 200_000 } }).cartoes[0];
  assert.match(c.velho, /Não atualizou desde \d\d:\d\d/);
});
