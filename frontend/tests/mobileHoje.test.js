import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { criarBuscaLenta } from "../src/utils/buscaLenta.js";
import { montaHoje } from "../src/utils/cloudHoje.js";
import { jaVisto } from "../src/utils/avisosCelular.js";
import { criarFalaWeb } from "../src/utils/falaWeb.js";
import { falarSegurando, vibrarAoAbrir } from "../src/utils/falarSegurando.js";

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
});

test("celular: microfone protegido também de 761 a 900 px, e alvos de 44 px", () => {
  const css = ler("../src/mobile.css");
  const bloco = css.slice(css.indexOf("@media (max-width: 900px), (pointer: coarse)"));
  assert.match(bloco, /\.hl-mic \{ touch-action: none/);
  assert.match(bloco, /\.hl-top button, \.hl-root \.hl-bottom button \{ min-width: 44px; min-height: 44px/);
  assert.match(bloco, /\.hl-view \{ min-width: 44px; min-height: 44px/);
  assert.match(bloco, /\.hl-btn-power \{ min-width: 44px; min-height: 44px/);
  assert.doesNotMatch(css, /\.hl-(view|btn-power) \{[^}]*40px/);
  // a legenda OUVINDO fica fora da fileira: dentro dela, o microfone saía de baixo do dedo
  assert.match(ler("../src/hud-center.css"), /\.hc-mic-wrap\.is-listening \.hc-mic-cap \{\s*position: absolute/);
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
  assert.deepEqual(await lento("clima", buscar), { valor: null, em: 0, velho: 0 });
  t = 30_000; await lento("clima", buscar);
  assert.equal(buscas, 1); // antes tentava a cada atualização da tela
  t = 61_000; await lento("clima", buscar); t = 125_000; await lento("clima", buscar);
  assert.equal(buscas, 2); // a segunda falha espera 2 minutos
  cai = false; t = 200_000;
  const [a, b] = await Promise.all([lento("clima", buscar), lento("clima", buscar)]);
  assert.deepEqual([buscas, a.valor.ok, b.valor.ok, a.velho], [3, 3, 3, 0]);
  cai = true; t += 16 * 60_000;
  assert.deepEqual(await lento("clima", buscar), { valor: { ok: 3 }, em: 200_000, velho: 200_000 });
});

test("clima e contas: a idade traz a data quando não é de hoje, e o que veio da memória também diz de quando é", () => {
  const relogio = new Date(2026, 11, 24, 15, 0).getTime();
  const em = (d, h) => new Date(2026, 11, d, h, 30).getTime();
  const velho = (idades, st = base) => montaHoje({ st, clima: { temperature: 20, week: [{ min: 1, max: 2 }] }, fin: { proximos: [{ nome: "luz", data: "2026-12-24" }] }, idades, relogio })
    .cartoes.map((c) => c.velho);
  assert.deepEqual(velho({ clima: { em: em(23, 14), velho: em(23, 14) } }), ["", "Não atualizou desde 23/12 14:30"]);
  assert.deepEqual(velho({ clima: { em: em(24, 14), velho: 0 }, contas: { em: em(24, 14), velho: em(24, 14) } }), ["Não atualizou desde 14:30", "Atualizado: 14:30"]);
  assert.deepEqual(velho({ clima: { em: relogio - 60_000, velho: 0 }, contas: { em: relogio, velho: 0 } }), ["", ""]);
  assert.match(velho({ contas: { em: relogio, velho: 0 } }, { ...base, sincronizado_em: "2026-12-23 20:00" })[0], /Do PC, 23\/12 20:00/);
});

test("clima fora do ar: quem não responde não segura a tela, e a próxima tentativa espera", async () => {
  let t = 0; let buscas = 0;
  const lento = criarBuscaLenta(() => t, 20);
  const nunca = () => { buscas += 1; return new Promise(() => {}); };
  assert.deepEqual(await lento("clima", nunca), { valor: null, em: 0, velho: 0 });
  await lento("clima", nunca);
  assert.equal(buscas, 1);
  t = 61_000;
  assert.equal((await lento("clima", async () => 7)).valor, 7);
});

test("Hoje pela nuvem: a conta dos avisos tem a própria hora, e o vencido já lido não volta", () => {
  const avisos = (st) => montaHoje({ st }).cartoes.find((c) => c.id === "avisos").velho;
  assert.equal(avisos({ ...base, atencao: { n: 1, titulo: "", em: "2026-12-24 14:58" } }), "");
  assert.match(avisos({ ...base, atencao: { n: 1, titulo: "", em: "2026-12-23 09:00" } }), /23\/12 09:00/); // o PC está ligado, mas não leu os avisos
  assert.equal(jaVisto({ id: 5, quando: 1000 }, "4", ["5|1000"]), true);
  assert.equal(jaVisto({ id: 5, quando: 1000 }, "5"), true);
  assert.equal(jaVisto({ id: 5, quando: 1000 }, "4", ["5|999"]), false);
  assert.equal(jaVisto({ id: 5, quando: 1000 }, null), false);
  assert.equal(jaVisto(null, "9"), false);
});

test("vibração: só quando o microfone abriu de fato", () => {
  let n = 0;
  const v = vibrarAoAbrir(() => { n += 1; });
  v.ficou(true);
  assert.equal(n, 1);
  v.ficou(false); v.mudou({ ouvindo: false, abrindo: true });
  assert.equal(n, 1); // a permissão ainda está na tela
  v.mudou({ ouvindo: true, abrindo: false }); v.mudou({ ouvindo: true, abrindo: false });
  assert.equal(n, 2);
  v.ficou(false); v.mudou({ ouvindo: false, abrindo: false }); v.mudou({ ouvindo: true, abrindo: false });
  assert.equal(n, 2); // desistiu: a próxima fala não vibra por ele
});

function micFalso() {
  const m = { recs: [], pedidos: [], vistos: [] };
  class SR {
    constructor() { m.recs.push(this); }
    start() { this.ligado = true; }
    stop() { this.onend(); }
    abort() { this.abortado = true; }
  }
  m.liberado = { ok: false };
  m.mic = criarFalaWeb({ SR, liberado: m.liberado, avisar: (t, x) => m.vistos.push(x ? `${t}:${x}` : t),
    pedirMic: () => new Promise((ok, falha) => m.pedidos.push({ ok, falha })) });
  return m;
}
const passo = () => new Promise((r) => setTimeout(r, 0));
const fala = (rec, texto) => rec.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: texto }], { isFinal: true })] });

test("microfone: cancelou na permissão e apertou de novo, a segunda tentativa abre e a primeira não", async () => {
  const m = micFalso();
  m.mic.start(); m.mic.cancel(); m.mic.start();
  assert.equal(m.pedidos.length, 2);
  m.pedidos[0].ok(); await passo();
  assert.equal(m.recs.length, 0); // a cancelada não abre
  m.pedidos[1].ok(); await passo();
  assert.equal(m.recs.length, 1);
  assert.ok(!m.vistos.includes("ouvindo")); // ainda abrindo
  m.recs[0].onaudiostart(); fala(m.recs[0], "acender a luz"); m.mic.stop();
  assert.deepEqual(m.vistos.slice(-2), ["parcial:acender a luz", "fim:acender a luz"]);
});

test("microfone: o erro da tentativa cancelada não aparece, o da atual sim", async () => {
  const m = micFalso();
  m.mic.start(); m.mic.cancel(); m.mic.start();
  m.pedidos[0].falha(Object.assign(new Error(), { name: "NotAllowedError" })); await passo();
  assert.ok(!m.vistos.some((v) => v.startsWith("erro")));
  m.pedidos[1].falha(Object.assign(new Error(), { name: "NotFoundError" })); await passo();
  assert.equal(m.vistos.filter((v) => v.startsWith("erro")).length, 1);
  m.liberado.ok = true;
  m.mic.start(); await passo();
  const velha = m.recs[0];
  m.mic.cancel(); m.mic.start(); await passo();
  const antes = m.vistos.length;
  fala(velha, "não era para enviar"); velha.onerror({ error: "audio-capture" }); velha.onend();
  assert.equal(m.vistos.length, antes);
  assert.ok(velha.abortado && m.recs.length === 2);
  m.mic.cancel();
});

test("microfone: falha de rede reabre uma vez só; soltar antes de abrir fecha", async () => {
  const m = micFalso();
  m.liberado.ok = true;
  m.mic.start(); await passo();
  m.recs[0].onerror({ error: "network" }); m.recs[0].onend();
  assert.equal(m.recs.length, 2);
  m.recs[1].onerror({ error: "network" }); m.recs[1].onend();
  assert.deepEqual([m.recs.length, m.vistos.filter((v) => v.startsWith("erro")).length, m.vistos.at(-1)], [2, 1, "fim"]);
  m.liberado.ok = false;
  m.mic.start(); m.mic.stop(); m.pedidos[0].ok(); await passo();
  assert.equal(m.recs.length, 2);
});
