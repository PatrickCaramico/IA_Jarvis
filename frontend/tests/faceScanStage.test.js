import { test } from "node:test";
import assert from "node:assert/strict";
import { applyScanStage, scanWaitText } from "../src/utils/faceScanStage.js";

test("V9.6.2: texto de espera segue a etapa real do escaneamento", () => {
  assert.equal(scanWaitText("preparing"), "PREPARANDO O RECONHECIMENTO…");
  assert.equal(scanWaitText("camera"), "LIGANDO A CÂMERA…");
  assert.equal(scanWaitText(undefined), "LIGANDO A CÂMERA…"); // backend antigo: como antes
  assert.equal(scanWaitText("qualquer"), "LIGANDO A CÂMERA…");
});

test("V9.6.2: a etapa só muda antes do primeiro quadro", () => {
  const start = { status: "scanning", phase: "searching", frame: null };
  assert.deepEqual(applyScanStage(start, { stage: "preparing" }), { ...start, stage: "preparing" });
  const withFrame = { ...start, frame: "abc" };
  assert.equal(applyScanStage(withFrame, { stage: "camera" }), withFrame);
  const done = { status: "verified", frame: null };
  assert.equal(applyScanStage(done, { stage: "camera" }), done);
  assert.equal(applyScanStage(start, { stage: "inventada" }), start);
  assert.equal(applyScanStage(undefined, { stage: "camera" }), undefined);
});
