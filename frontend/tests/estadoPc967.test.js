import assert from "node:assert/strict";
import test from "node:test";
import { deSinal, horaDe, linhasDoRegistro, nomeDaFonte, resumoDoPc } from "../src/utils/estadoPc.js";

const AGORA = new Date(2026, 11, 27, 14, 32).getTime();
const MIN = 60_000;

test("três estados, sempre com a hora da última confirmação, e nenhum afirma desligado", () => {
  const visto_em = AGORA - 7 * MIN;
  const ligado = resumoDoPc({ estado: "ligado", motivo: "respondeu", visto_em: AGORA }, AGORA);
  assert.deepEqual([ligado.titulo, ligado.texto], ["PC ligado", "Respondendo a este celular. Última confirmação: 14:32."]);
  const sem = resumoDoPc({ estado: "sem_contato", motivo: "nada", visto_em }, AGORA);
  assert.equal(sem.titulo, "PC sem contato recente");
  assert.match(sem.texto, /Pode estar desligado, suspenso ou sem internet\. Última confirmação: 14:25\./);
  const nao = resumoDoPc({ estado: "nao_confirmado", visto_em }, AGORA);
  assert.match(nao.texto, /Não consegui confirmar agora.*14:25/);
  assert.match(resumoDoPc({ estado: "nao_confirmado" }, AGORA).texto, /nenhuma confirmação/);
  assert.match(resumoDoPc(null, AGORA).titulo, /não confirmado/);
});

test("PC ligado que não deixa entrar diz o motivo e o próximo passo", () => {
  for (const motivo of ["https", "certificado"]) {
    const r = resumoDoPc({ estado: "ligado", motivo, visto_em: AGORA, host: "192.168.0.9" }, AGORA);
    assert.equal(r.titulo, "PC ligado");
    assert.match(r.fazer, /http:\/\/192\.168\.0\.9:8000\/api\/mobile\/certificado/);
  }
  assert.match(resumoDoPc({ estado: "ligado", motivo: "chave" }, AGORA).fazer, /leia o código de novo/);
  assert.match(resumoDoPc({ estado: "ligado", motivo: "nada", visto_em: AGORA }, AGORA).texto, /falou com a nuvem há pouco/);
});

test("sinal da nuvem: até 5 min é ligado; sem sinal nenhum, não confirmado", () => {
  assert.equal(deSinal({ idade_min: 5 }, AGORA).estado, "ligado");
  assert.equal(deSinal({ idade_min: 6 }, AGORA).estado, "sem_contato");
  assert.equal(deSinal({ idade_min: 6 }, AGORA).visto_em, AGORA - 6 * MIN);
  assert.equal(deSinal({ idade_min: null }, AGORA).estado, "nao_confirmado");
});

test("registro do mais novo para o mais antigo, fonte e hora de outro dia", () => {
  const l = linhasDoRegistro([{ em: AGORA - 24 * 60 * MIN, estado: "ligado", motivo: "https" }, { em: AGORA, estado: "sem_contato", motivo: "nada" }], AGORA);
  assert.deepEqual(l, [{ hora: "14:32", texto: "Sem contato recente" }, { hora: "26/12 14:32", texto: "Ligado · pede conexão segura" }]);
  assert.equal(nomeDaFonte("nuvem"), "Nuvem");
  assert.equal(horaDe(0, AGORA), "");
});
