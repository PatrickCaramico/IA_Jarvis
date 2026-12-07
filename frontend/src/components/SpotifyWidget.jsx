import { useCallback, useEffect, useRef, useState } from "react";
import { useNowPlaying } from "./NowPlaying.jsx";
import SpotifyPlaylist from "./SpotifyPlaylist.jsx";
import usePolling from "../hooks/usePolling.js";
import { hasTrack, standbyView } from "../utils/nowPlaying.js";
import { MOODS, clampVolume, fmtTime } from "../utils/spotifyMoods.js";
import { cameBack, connectionView, statusPollMs } from "../utils/spotifyConexao.js";
import { CONNECTED_NOTE_MS, CONNECTED_TEXT, DEFAULT_PREFS, RECONNECT_TEXT, REPEAT_LABELS, errorView, isConnectedMessage, justConnected, nextRepeat, seekFromClick } from "../utils/spotifyWindow.js";

// V9.1: janela do Spotify em VIDRO (glassmorphism), mais calma e futurista. Antes era um formulário com bordas
// retas e o nome da faixa num texto só. Agora: a capa do álbum desfocada vira o fundo (com uma aurora que se mexe
// devagar), capa grande com halo, barra de progresso fina, controles redondos, volume e atalhos de clima
// (lo-fi, relaxar, jazz, chuva). Os dados vêm das mesmas rotas de antes (track, control, volume, play).
//
// V9.6.2: três modos (mini, normal, expandida) e o que aparece é escolhido pelo usuário (`show`). Entraram
// aleatório e repetir, a barra de progresso clicável (pula para o ponto) e, no modo expandido, a playlist que está
// tocando (SpotifyPlaylist). Quando falta a permissão nova das playlists, a janela pede para conectar de novo.
const PLAYER_POLL_MS = 10000;

// Ícones de linha (o emoji 🔀/🔁 do Windows vira um quadrado azul que destoa do vidro)
const ShuffleIcon = () => (
  <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5" />
  </svg>
);
const RepeatIcon = ({ one }) => (
  <svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="m17 2 4 4-4 4M3 11v-1a4 4 0 0 1 4-4h14M7 22l-4-4 4-4M21 13v1a4 4 0 0 1-4 4H3" />
    {one && <text x="12" y="14.5" fontSize="7" textAnchor="middle" fill="currentColor" stroke="none" fontWeight="700">1</text>}
  </svg>
);

export default function SpotifyWidget({ api, onSend, mode = "normal", show = DEFAULT_PREFS.show }) {
  const [status, setStatus] = useState(null); // null = ainda consultando
  const { track, progress, refresh } = useNowPlaying(api, Boolean(status?.connected));
  const [player, setPlayer] = useState(null); // aleatório, repetir, contexto e a uri da faixa (rota /player)
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [needsReconnect, setNeedsReconnect] = useState(false);
  const [query, setQuery] = useState("");
  const [playlist, setPlaylist] = useState(false);
  const [volume, setVolume] = useState(null);
  const [seekTo, setSeekTo] = useState(null); // posição escolhida na barra, até a próxima consulta confirmar
  const volTimer = useRef(null);
  // V9.6.2: confirmação "Spotify conectado" e a lista recarregada depois de conectar
  const prevStatus = useRef(null);
  const [connectedNote, setConnectedNote] = useState(false);
  const [listKey, setListKey] = useState(0);
  const [revived, setRevived] = useState(0); // V9.6.2: voltou sozinho (aparelho aberto / rede de volta)

  const loadStatus = useCallback(async () => {
    try {
      const s = await api("/api/integrations/spotify/status");
      if (justConnected(prevStatus.current, s)) {
        setConnectedNote(true);
        setListKey((k) => k + 1);
        setMessage("");
      }
      if (cameBack(prevStatus.current, s)) setRevived((n) => n + 1);
      prevStatus.current = s;
      setStatus(s);
      setNeedsReconnect(Boolean(s.needs_reconnect));
    } catch {
      setStatus({ configured: false, connected: false });
    }
  }, [api]);
  useEffect(() => {
    if (!connectedNote) return undefined;
    const t = setTimeout(() => setConnectedNote(false), CONNECTED_NOTE_MS);
    return () => clearTimeout(t);
  }, [connectedNote]);
  // A janelinha do Spotify avisa quando conectou (não precisa esperar a central voltar ao foco)
  useEffect(() => {
    const onMsg = (event) => { if (isConnectedMessage(event.data)) loadStatus(); };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, [loadStatus]);

  useEffect(() => { loadStatus(); }, [loadStatus]);
  // V9.6.2: estado da conexão conferido de tempos em tempos; "sem aparelho" e "sem resposta" perguntam logo de
  // novo e a janela volta sozinha quando o Spotify aparece (sem precisar clicar em nada)
  usePolling(loadStatus, statusPollMs(status), { enabled: Boolean(status), immediate: false });
  // Voltou da janelinha de conectar (OAuth): confere de novo se a permissão nova chegou
  useEffect(() => {
    window.addEventListener("focus", loadStatus);
    return () => window.removeEventListener("focus", loadStatus);
  }, [loadStatus]);
  useEffect(() => {
    if (!status?.connected) return;
    api("/api/integrations/spotify/volume", { timeout: 12000 })
      .then((d) => setVolume(clampVolume(d.percent)))
      .catch(() => setVolume(60));
  }, [api, status?.connected]);
  useEffect(() => () => clearTimeout(volTimer.current), []);

  const loadPlayer = useCallback(() => {
    api("/api/integrations/spotify/player", { timeout: 16000 })
      .then((p) => { setPlayer(p); setSeekTo(null); })
      .catch(() => {}); // sem player agora: o cartão "tocando agora" (rota /track) já mostra o estado
  }, [api]);
  usePolling(loadPlayer, mode === "mini" ? 0 : PLAYER_POLL_MS, { enabled: Boolean(status?.connected) });

  const refreshAll = () => { refresh(); loadPlayer(); };
  useEffect(() => { if (revived) { refresh(); loadPlayer(); } }, [revived]); // eslint-disable-line react-hooks/exhaustive-deps

  const showError = (error) => {
    const view = errorView(error);
    if (view.action === "reconnect") setNeedsReconnect(true);
    setMessage(view.text);
  };

  const control = async (action) => {
    setBusy(true);
    setMessage("");
    try {
      await api("/api/integrations/spotify/control", { method: "POST", body: JSON.stringify({ action }) });
      setTimeout(refreshAll, 600);
    } catch (error) {
      setMessage(error.message || "Abra o Spotify no PC ou no celular e tente de novo.");
    } finally {
      setBusy(false);
    }
  };

  const setMode = async (body) => {
    setBusy(true);
    setMessage("");
    try {
      await api("/api/integrations/spotify/mode", { method: "POST", body: JSON.stringify(body), timeout: 15000 });
      setTimeout(refreshAll, 500);
    } catch (error) {
      showError(error);
      setSeekTo(null);
    } finally {
      setBusy(false);
    }
  };

  const play = async (text, asPlaylist) => {
    if (!text.trim()) return;
    setBusy(true);
    setMessage("");
    try {
      const result = await api("/api/integrations/spotify/play", {
        method: "POST",
        body: JSON.stringify({ query: text.trim(), playlist: asPlaylist }),
      });
      setMessage(result.response);
      setTimeout(refreshAll, 1200);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  };

  const changeVolume = (value) => {
    const v = clampVolume(value);
    setVolume(v);
    clearTimeout(volTimer.current);
    volTimer.current = setTimeout(() => {
      api("/api/integrations/spotify/volume", { method: "POST", body: JSON.stringify({ percent: v }) })
        .catch((error) => setMessage(error.message));
    }, 350); // espera parar de arrastar
  };

  const connect = () => {
    window.open(`${api.baseUrl ?? "http://127.0.0.1:8000"}/api/integrations/spotify/authorize`, "_blank", "width=600,height=700");
  };

  const playing = track?.state === "playing";
  const withTrack = hasTrack(track);
  const shownProgress = seekTo ?? progress;
  const pct = withTrack && track.duration_ms ? Math.min(100, (shownProgress / track.duration_ms) * 100) : 0;
  const view = withTrack ? null : standbyView(track || { state: status?.connected ? "idle" : "off" });
  const mini = mode === "mini";
  const expanded = mode === "expanded";
  const conn = connectionView(status);
  const connAlert = status?.connected && ["no_device", "offline", "reconnect"].includes(conn.state);
  const repeat = player?.repeat || "off";
  const coverOn = show.cover !== false && !mini;

  const onSeek = (event) => {
    if (!withTrack || busy) return;
    const ms = seekFromClick(event.clientX, event.currentTarget.getBoundingClientRect(), track.duration_ms);
    setSeekTo(ms);
    setMode({ position_ms: ms });
  };
  const onSeekKey = (event) => {
    if (!withTrack || !["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const ms = Math.max(0, Math.min(track.duration_ms, shownProgress + (event.key === "ArrowRight" ? 10000 : -10000)));
    setSeekTo(ms);
    setMode({ position_ms: ms });
  };

  const playerBody = (
    <>
      <div className={`sg-now${coverOn ? "" : " is-compact"}`}>
        {track?.image ? <img className="sg-cover" src={track.image} alt="" /> : <span className="sg-cover is-empty" aria-hidden="true">♪</span>}
        <div className="sg-meta">
          <strong title={withTrack ? track.title : view.title}>{withTrack ? track.title : view.title}</strong>
          <span title={withTrack ? track.artist : view.sub}>{withTrack ? track.artist : view.sub}</span>
        </div>
        {playing && !mini && <span className="sg-eq" aria-hidden="true"><i /><i /><i /><i /></span>}
        {mini && (
          <div className="sg-controls is-mini">
            <button type="button" onClick={() => control("previous")} disabled={busy} aria-label="Faixa anterior">⏮</button>
            <button type="button" className="sg-main" onClick={() => control(playing ? "pause" : "play")} disabled={busy} aria-label={playing ? "Pausar" : "Tocar"}>{playing ? "⏸" : "▶"}</button>
            <button type="button" onClick={() => control("next")} disabled={busy} aria-label="Próxima faixa">⏭</button>
          </div>
        )}
      </div>

      {withTrack && (show.progress !== false || mini) && (
        <div className={`sg-progress${mini ? " is-mini" : ""}`}>
          <div className="sg-bar is-seek" role="slider" tabIndex={mini ? -1 : 0} aria-label="Andamento da faixa (clique para pular)"
            aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)} aria-valuetext={`${fmtTime(shownProgress)} de ${fmtTime(track.duration_ms)}`}
            onClick={onSeek} onKeyDown={onSeekKey}>
            <span style={{ transform: `scaleX(${pct / 100})` }} />
          </div>
          {!mini && <div className="sg-times"><span>{fmtTime(shownProgress)}</span><span>{fmtTime(track.duration_ms)}</span></div>}
        </div>
      )}

      {!mini && (
        <div className="sg-controls">
          <button type="button" className={`sg-small${player?.shuffle ? " is-on" : ""}`} onClick={() => setMode({ shuffle: !player?.shuffle })}
            disabled={busy || !player} aria-pressed={Boolean(player?.shuffle)} aria-label="Aleatório" title={player?.shuffle ? "Aleatório: ligado" : "Aleatório: desligado"}><ShuffleIcon /></button>
          <button type="button" onClick={() => control("previous")} disabled={busy} aria-label="Faixa anterior">⏮</button>
          <button type="button" className="sg-main" onClick={() => control(playing ? "pause" : "play")} disabled={busy} aria-label={playing ? "Pausar" : "Tocar"}>
            {playing ? "⏸" : "▶"}
          </button>
          <button type="button" onClick={() => control("next")} disabled={busy} aria-label="Próxima faixa">⏭</button>
          <button type="button" className={`sg-small${repeat !== "off" ? " is-on" : ""}`} onClick={() => setMode({ repeat: nextRepeat(repeat) })}
            disabled={busy || !player} aria-label={REPEAT_LABELS[repeat]} title={REPEAT_LABELS[repeat]}><RepeatIcon one={repeat === "track"} /></button>
        </div>
      )}

      {!mini && show.volume !== false && volume !== null && (
        <label className="sg-volume">
          <span aria-hidden="true">{volume === 0 ? "🔇" : volume < 50 ? "🔉" : "🔊"}</span>
          <input type="range" min={0} max={100} step={1} value={volume} onChange={(e) => changeVolume(e.target.value)} aria-label="Volume da música" style={{ "--sg-vol": `${volume}%` }} />
          <b>{volume}%</b>
        </label>
      )}

      {!mini && !expanded && show.moods !== false && (
        <>
          <div className="sg-moods" role="group" aria-label="Atalhos de clima">
            {MOODS.map((m) => (
              <button key={m.id} type="button" disabled={busy} onClick={() => play(m.query, m.playlist)} title={`Tocar uma playlist: ${m.label}`}>
                <span aria-hidden="true">{m.icon}</span>{m.label}
              </button>
            ))}
          </div>

          <form className="sg-search" onSubmit={(e) => { e.preventDefault(); play(query, playlist).then(() => setQuery("")); }}>
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder={playlist ? "Nome da playlist" : "Música ou artista"} aria-label="Buscar no Spotify" />
            <button type="button" className={`sg-toggle${playlist ? " is-on" : ""}`} onClick={() => setPlaylist((p) => !p)} aria-pressed={playlist} title="Buscar playlist">≡</button>
            <button type="submit" disabled={busy || !query.trim()} aria-label="Buscar e tocar">▶</button>
          </form>
        </>
      )}

      {!mini && !expanded && <button type="button" className="sg-link" onClick={() => onSend("abrir Spotify")}>Abrir o aplicativo ↗</button>}
    </>
  );

  return (
    <section
      className={`sg sg-mode-${mode}${playing ? " is-playing" : ""}${track?.image ? " has-art" : ""}`}
      aria-label="Spotify"
      style={track?.image ? { "--sg-art": `url("${track.image}")` } : undefined}
    >
      <div className="sg-bg" aria-hidden="true"><i /><i /><i /></div>

      {!mini && (
        <header className="sg-head">
          <span className="sg-dot" aria-hidden="true" />
          <span>{withTrack ? (playing ? "TOCANDO AGORA" : "PAUSADO") : "SPOTIFY"}</span>
          {player?.device && <span className="sg-device" title="Aparelho tocando">{player.device}</span>}
          {status && <span className={`sg-pill is-${conn.tone}${conn.tone === "ok" ? " is-on" : ""}`} title={conn.text}>{conn.pill}</span>}
        </header>
      )}

      {!status ? (
        <p className="sg-note" role="status">Consultando o Spotify…</p>
      ) : !status.configured ? (
        <p className="sg-note is-warn">Configure o Client ID e o Client Secret do Spotify no arquivo .env.</p>
      ) : !status.connected ? (
        <div className="sg-empty">
          {!mini && <span className="sg-cover is-empty" aria-hidden="true">♪</span>}
          <p>Conecte sua conta para ver e controlar a música aqui.</p>
          <button type="button" className="sg-cta" onClick={connect}>CONECTAR SPOTIFY</button>
        </div>
      ) : (
        <>
          {connectedNote && (
            <p className="sg-note is-ok" role="status">✓ {CONNECTED_TEXT}</p>
          )}
          {connAlert && (
            <div className={`sg-conn is-${conn.tone}`} role="status">
              <p>{conn.text}</p>
              {conn.action === "reconnect" && <button type="button" className="sg-cta" onClick={connect}>CONECTAR DE NOVO</button>}
              {conn.action === "open" && onSend && !mini && <button type="button" className="sg-cta" onClick={() => { onSend("abre o spotify"); setTimeout(loadStatus, 6000); }}>ABRIR SPOTIFY</button>}
            </div>
          )}
          {needsReconnect && !mini && conn.state !== "reconnect" && (
            <div className="sg-reconnect" role="status">
              <p>{RECONNECT_TEXT}</p>
              <button type="button" className="sg-cta" onClick={connect}>CONECTAR DE NOVO</button>
            </div>
          )}
          {expanded ? (
            <div className="sg-split">
              <div className="sg-player">{playerBody}</div>
              <SpotifyPlaylist
                key={listKey}
                api={api}
                currentUri={player?.track?.uri || ""}
                showQueue={show.queue !== false}
                onPlayed={() => setTimeout(refreshAll, 700)}
                onError={(v) => { if (v.action === "reconnect") setNeedsReconnect(true); }}
              />
            </div>
          ) : playerBody}
        </>
      )}
      {message && !mini && <p className="sg-note" role="status">{message}</p>}
    </section>
  );
}
