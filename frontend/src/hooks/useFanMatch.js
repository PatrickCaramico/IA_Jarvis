import { useEffect, useState } from "react";
import { pollDelay } from "../utils/fanClock.js";

// V4.4: partida do Modo Torcedor (agenda real ESPN + Google Notícias, sem IA).
// Atualiza a cada 30 s com a bola rolando ou perto do jogo, e a cada 2 min no resto do tempo.
// Pausa com a aba escondida. `refreshKey` força uma nova leitura (ex.: depois de um gol).
// V9.6.2: em 06/12 o cartão ficou parado das 14:41 às 20:38. A chamada não tinha prazo: se ela não voltasse, o laço
// nunca agendava a próxima e a tela seguia com o dado velho. Agora toda chamada tem prazo, a próxima é agendada
// sempre (no `finally`), a aba que volta a aparecer busca na hora e `receivedAt` diz quando o dado chegou.
export const FAN_FETCH_TIMEOUT_MS = 20_000;

function withDeadline(promise, ms) {
  let timer;
  const deadline = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error("prazo do Modo Torcedor")), ms);
  });
  return Promise.race([promise, deadline]).finally(() => clearTimeout(timer));
}

export default function useFanMatch(api, enabled = true, refreshKey = 0) {
  const [data, setData] = useState({ match: null, team: null, upcoming: [], receivedAt: null });

  useEffect(() => {
    if (!enabled || !api) return undefined;
    let active = true;
    let timer;
    let busy = false;
    let last = null;
    const tick = async () => {
      clearTimeout(timer);
      if (busy) return;
      let next = 120_000;
      busy = true;
      try {
        if (!document.hidden) {
          const res = await withDeadline(api("/api/fan/match", { timeout: FAN_FETCH_TIMEOUT_MS }), FAN_FETCH_TIMEOUT_MS + 2_000);
          if (active && res?.match) {
            last = res.match;
            setData({ match: res.match, team: res.team || null, upcoming: res.upcoming || [], receivedAt: Date.now() });
          }
        }
      } catch {
        /* sem backend ou sem resposta no prazo: tenta de novo depois (o painel mostra a idade do dado) */
      } finally {
        busy = false;
        if (last) next = pollDelay(last, Date.now());
        if (active) timer = setTimeout(tick, next);
      }
    };
    const onVisible = () => {
      if (!document.hidden) tick();
    };
    document.addEventListener("visibilitychange", onVisible);
    tick();
    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [api, enabled, refreshKey]);

  return data;
}

// "Palmeiras 1 x 0 Remo" respeitando quem é mandante.
export function matchSides(match, teamName = "Palmeiras") {
  const weAreHome = match?.home_away !== "away";
  return {
    home: weAreHome ? teamName : match.opponent,
    away: match ? (weAreHome ? match.opponent : teamName) : "",
    homeScore: match?.score?.home ?? 0,
    awayScore: match?.score?.away ?? 0,
    weAreHome,
    homeLogoSide: weAreHome ? "ours" : "theirs",
    awayLogoSide: weAreHome ? "theirs" : "ours",
    homeLabel: "MANDANTE",
    awayLabel: "VISITANTE",
  };
}

// Escudo servido pelo backend (porta 8000), não pela interface. `base` é o API_URL e `token` vai só
// quando existe (celular); o backend aceita o token pela query, como nas outras imagens.
export function matchLogoUrl(match, side, { base = "", token = "" } = {}) {
  const query = new URLSearchParams({ v: String(match?.id ?? "") });
  if (token) query.set("token", token);
  return `${base}/api/fan/logo/${side}?${query.toString()}`;
}

export function matchTime(match) {
  if (!match?.time_known) return "horário a confirmar";
  try {
    return new Date(match.date).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit", timeZone: "America/Sao_Paulo" });
  } catch {
    return "";
  }
}
