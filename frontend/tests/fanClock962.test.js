// V9.6.2: contagem do jogo calculada na central (o print de 06/12: às 20:38 ainda "Em 1h 19min" para o jogo das 16:00).
import { test } from "node:test";
import assert from "node:assert/strict";
import { agoText, countdownText, fanPhase, freshness, phaseTag, pollDelay } from "../src/utils/fanClock.js";

// O jogo do print: Grêmio x Palmeiras, 16:00 de Brasília (19:00 UTC), dado lido às 14:41.
const at = (h, m = 0) => new Date(Date.UTC(2026, 11, 6, h + 3, m)); // hora de Brasília -> UTC
const GAME = {
  id: "espn_401", opponent: "Grêmio", status: "scheduled", time_known: true, is_match_day: true,
  date: "2026-12-06T16:00:00-03:00", updated_at: "2026-12-06T14:41:00-03:00",
  countdown: "Em 1h 19min", // o texto pronto do backend: não pode mais aparecer na tela
};

test("contagem sai do horário do jogo, não do texto pronto do backend", () => {
  assert.equal(fanPhase(GAME, at(14, 41)).countdown, "Em 1h 19min");
  assert.equal(fanPhase(GAME, at(15, 30)).countdown, "Em 30 min");
  assert.equal(fanPhase(GAME, at(15, 59, 30)).countdown, "Em 1 min");
  assert.equal(fanPhase(GAME, at(10, 0)).minsLeft, 360);
  assert.equal(countdownText(26 * 3600_000 + 5 * 60_000), "Em 1d 2h");
  assert.equal(countdownText(0), "Começando");
});

test("o dado parado das 14:41 vira AO VIVO e depois ENCERRADO, sem placar inventado", () => {
  const live = fanPhase(GAME, at(16, 40));
  assert.deepEqual([live.phase, live.estimated], ["live", true]);
  assert.equal(phaseTag(GAME, at(16, 40), "16:00"), "AO VIVO · PLACAR A CONFIRMAR");
  const late = fanPhase(GAME, at(20, 38)); // o horário do print
  assert.deepEqual([late.phase, late.estimated], ["done", true]);
  assert.equal(phaseTag(GAME, at(20, 38), "16:00"), "ENCERRADO · PLACAR A CONFIRMAR");
});

test("com o placar da fonte: AO VIVO com o minuto, INTERVALO e ENCERRADO", () => {
  const live = { ...GAME, status: "live", minute: "67'", score: { home: 1, away: 2 }, estimated: false };
  assert.equal(phaseTag(live, at(17, 10), "16:00"), "AO VIVO · 67'");
  assert.equal(phaseTag({ ...live, minute: "Intervalo" }, at(16, 50), "16:00"), "INTERVALO");
  const done = { ...live, status: "finished", minute: "Fim" };
  assert.equal(fanPhase(done, at(18, 0)).phase, "done");
  assert.equal(phaseTag(done, at(18, 0), "16:00"), "ENCERRADO");
});

test("antes do jogo: HOJE com o horário; outro dia: PRÓXIMO JOGO; sem horário: a confirmar", () => {
  assert.equal(phaseTag(GAME, at(14, 41), "16:00"), "HOJE · 16:00");
  assert.equal(phaseTag({ ...GAME, is_match_day: false }, at(14, 41), "16:00"), "PRÓXIMO JOGO");
  assert.equal(fanPhase({ ...GAME, time_known: false }, at(20, 0)).countdown, "Horário a confirmar");
  assert.equal(fanPhase({ status: "unknown" }, at(12)).phase, "unknown");
  assert.equal(fanPhase({ ...GAME, status: "postponed" }, at(12)).phase, "postponed");
});

test("dado velho aparece como velho", () => {
  // 14:41 -> 14:50: perto do jogo, ainda vale (menos de 15 min)
  assert.equal(freshness(GAME, at(14, 50)).stale, false);
  // 14:41 -> 15:10: a menos de 1 h do jogo, 29 min sem atualizar = velho
  const f = freshness(GAME, at(15, 10));
  assert.equal(f.stale, true);
  assert.equal(f.text, "atualizado há 29 min");
  // o print: 20:38 com o dado das 14:41
  assert.equal(freshness(GAME, at(20, 38)).text, "atualizado há 6 h");
  assert.equal(freshness(GAME, at(20, 38)).stale, true);
  // ao vivo pela fonte: 3 min já é velho
  const live = { ...GAME, status: "live", updated_at: "2026-12-06T16:30:00-03:00" };
  assert.equal(freshness(live, at(16, 32)).stale, false);
  assert.equal(freshness(live, at(16, 40)).stale, true);
  // jogo daqui a 3 dias lido de manhã: ainda vale à noite
  const far = { ...GAME, is_match_day: false, date: "2026-12-09T14:00:00-03:00", updated_at: "2026-12-06T10:00:00-03:00" };
  assert.equal(freshness(far, at(20, 0)).stale, false);
});

test("sem updated_at usa a hora em que a central recebeu o dado", () => {
  const old = { ...GAME };
  delete old.updated_at;
  assert.equal(freshness(old, at(15, 30), at(14, 41)).stale, true);
  assert.equal(freshness(old, at(15, 30)).text, "");
});

test("busca rápida perto e durante o jogo, calculada na hora", () => {
  assert.equal(pollDelay(GAME, at(14, 41)), 120_000);
  assert.equal(pollDelay(GAME, at(15, 45)), 30_000);
  assert.equal(pollDelay(GAME, at(16, 30)), 30_000); // passou do horário com dado velho: insiste
  assert.equal(pollDelay({ ...GAME, status: "finished" }, at(18, 0)), 120_000);
});

test("textos de tempo", () => {
  assert.equal(agoText(20_000), "agora");
  assert.equal(agoText(5 * 60_000), "há 5 min");
  assert.equal(agoText(2 * 3600_000), "há 2 h");
  assert.equal(agoText(26 * 3600_000), "há 1 dia");
});
