import assert from "node:assert/strict";
import test from "node:test";
import { montaHoje } from "../src/utils/cloudHoje.js";
import { falarSegurando } from "../src/utils/falarSegurando.js";

const base = { agora: "2026-12-24 15:00", sincronizado_em: "2026-12-24 14:58" };
const evento = (x = {}) => ({ button: 0, detail: 1, ...x });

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

test("segurar para falar: soltar envia; toque rápido liga; soltar depois do silêncio não reabre", () => {
  let aberto = false; let t = 0; let vezes = 0;
  const h = falarSegurando({ aberto: () => aberto, alternar: () => { aberto = !aberto; vezes += 1; }, agora: () => t });
  t = 1000; h.onPointerDown(evento()); t = 2500; h.onPointerUp(evento()); h.onClick(evento());
  assert.deepEqual([aberto, vezes], [false, 2]);
  h.onPointerDown(evento()); t += 100; h.onPointerUp(evento()); h.onClick(evento());
  assert.equal(aberto, true); // toque rápido: continua ouvindo
  h.onPointerDown(evento()); t += 100; h.onPointerUp(evento());
  assert.equal(aberto, false); // segundo toque fecha
  h.onPointerDown(evento()); aberto = false; t += 3000; vezes = 0; h.onPointerUp(evento());
  assert.deepEqual([aberto, vezes], [false, 0]);
  h.onClick(evento({ detail: 0 }));
  assert.equal(aberto, true); // teclado
});
