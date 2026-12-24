// V9.6.3: modos do microfone, indicador honesto, teste guiado e o 🎙 que usa o ouvido do PC.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { MIC_MODES, micMode, micModePatch, micView, testRows, testText } from "../src/utils/micMode.js";
import { ouvirNoPc, pararNoPc } from "../src/utils/pcMic.js";
import { micCaption } from "../src/utils/hudCenter.js";

const ler = (p) => readFileSync(new URL(p, import.meta.url), "utf8");

test("começa fechado; o antigo sempre ligado vira a espera pelo nome", () => {
  assert.equal(micMode({}), "botao");
  assert.equal(micMode(null), "botao");
  assert.equal(micMode({ mic_push_to_talk: false }), "botao");
  assert.equal(micMode({ mic_mode: "palavra" }), "palavra");
  assert.equal(micMode({ mic_mode: "sempre" }), "palavra");
  assert.deepEqual(MIC_MODES.map(([v]) => v), ["botao", "palavra"]);
  assert.deepEqual(micModePatch("palavra"), { mic_mode: "palavra", mic_push_to_talk: true });
});

test("o indicador mostra o que o ouvido faz: cada estado com a sua palavra", () => {
  const ids = ["desligado", "espera", "ouvindo", "pausado", "erro"];
  assert.equal(new Set(ids.map((estado) => micView({ estado }).label)).size, 5);
  assert.equal(micView({ estado: "desligado" }).label, "Microfone desligado");
  assert.equal(micView({ estado: "erro", motivo: "em uso", acao: "Feche o programa." }).detail, "em uso. Feche o programa.");
  assert.equal(micView(null).id, "sem_resposta"); // sem notícia do PC não afirma nada
  assert.equal(micView({ estado: "espera" }, { connected: false }).id, "sem_resposta");
  const css = ler("../src/mic-status.css");
  for (const id of ["espera", "ouvindo", "pausado", "erro"]) assert.ok(css.includes(`.mic-st[data-mic="${id}"]`), id);
});

test("teste guiado: diz a frase da vez e o que reconheceu", () => {
  const r = (frase, nome, ouvi, conf = null) => ({ frase, nome, ouvi, conf });
  const st = { ativo: true, passo: 1, resultados: [r("Jarvis", true, true, 0.91), r("Jarvis", true, false), r("já basta", false, false)] };
  assert.equal(testText({ ...st, passo: null }), "Abrindo o microfone…");
  assert.equal(testText(st), "Diga: “Jarvis”");
  assert.deepEqual(testRows(st).map((x) => x.ok), [true, null, null]);
  const fim = testRows({ ...st, ativo: false, passo: null });
  assert.deepEqual(fim.map((x) => x.texto), ["reconheci (certeza 91%)", "não reconheci", "ignorei, certo"]);
  assert.deepEqual(testRows({ ...st, ativo: false, passo: null, erro: "sem microfone" })[1], { frase: "Jarvis", texto: "", ok: null });
});

function falso(respostas) {
  const chamadas = [];
  const api = async (path, opt) => {
    chamadas.push([path, opt?.body]);
    if (path.endsWith("/falar")) {
      if (respostas.erro) throw respostas.erro;
      return { id: "abc" };
    }
    if (path.includes("/eventos")) return respostas.eventos.shift();
    return {};
  };
  return { api, chamadas };
}

test("🎙 no PC: só diz ouvindo quando abriu, e devolve o texto com a certeza", async () => {
  const { api } = falso({ eventos: [
    { eventos: [], fim: false },
    { eventos: [{ tipo: "ouvindo" }, { tipo: "parcial", texto: "que" }], fim: false },
    { eventos: [{ tipo: "texto", texto: "que horas são", conf: 0.9 }, { tipo: "fim" }], fim: true },
  ] });
  const vistos = [];
  const r = await ouvirNoPc({ api, avisar: (t, x) => vistos.push([t, x]), controle: { id: "", cancelado: false } });
  assert.deepEqual(r, { texto: "que horas são", conf: 0.9 });
  assert.deepEqual(vistos, [["ouvindo", ""], ["parcial", "que"]]);
});

test("cancelou antes de abrir: fecha o microfone e joga fora", async () => {
  const { api, chamadas } = falso({ eventos: [] });
  const controle = { id: "", cancelado: false };
  const p = ouvirNoPc({ api, avisar: () => assert.fail("nada a avisar"), controle });
  pararNoPc(api, controle, true);
  assert.equal((await p).texto, "");
  assert.equal(chamadas.at(-1)[1], JSON.stringify({ id: "abc", descartar: true }));
});

test("ouvido parado: explica, e o áudio nunca vai para outro serviço", async () => {
  const { api } = falso({ erro: Object.assign(new Error("O ouvido do JARVIS não está rodando neste PC."), { status: 503 }) });
  const vistos = [];
  await ouvirNoPc({ api, avisar: (t, x) => vistos.push([t, x]), controle: { id: "", cancelado: false } });
  assert.deepEqual(vistos, [["erro", "O ouvido do JARVIS não está rodando neste PC."]]);
  const hook = ler("../src/hooks/useSpeechRecognition.js");
  const start = hook.slice(hook.indexOf("const start = useCallback"));
  assert.ok(start.indexOf("if (noPc) { startPc(); return; }") < start.indexOf("web().start("));
  assert.ok(ler("../src/App.jsx").includes("noPc: BACKEND_ON_THIS_PC && !IS_JARVIS_APP"));
  assert.ok(ler("../src/components/IslandApp.jsx").includes("noPc: true"));
});

test("nada na central ouve sozinho: a escuta contínua, as palmas e a voz pela Groq saíram", () => {
  for (const f of ["hooks/useSentinelListener.js", "hooks/useClapDetector.js", "utils/voiceRecord.js"]) {
    assert.equal(existsSync(new URL(`../src/${f}`, import.meta.url)), false, f);
  }
  const app = ler("../src/App.jsx");
  for (const s of ["hands_free_enabled", "keepAwake", "useSentinelListener", "clap_wake_enabled"]) assert.ok(!app.includes(s), s);
});

test("o indicador está em todas as telas do PC", () => {
  for (const f of ["HudLayout", "HudAmbiente", "DeskApp"]) assert.ok(ler(`../src/components/${f}.jsx`).includes("<MicStatus"), f);
  assert.ok(ler("../src/App.jsx").includes("micStatus={IS_JARVIS_APP ? null : <MicStatus")); // bloqueio
  assert.ok(ler("../src/components/IslandApp.jsx").includes("micView(st?.microfone).short"));
  assert.equal(micCaption({ opening: true }), "ABRINDO…");
});
