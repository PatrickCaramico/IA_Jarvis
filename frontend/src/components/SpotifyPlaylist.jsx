import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { currentIndex, errorView, filterTracks, totalDuration } from "../utils/spotifyWindow.js";
import { fmtTime } from "../utils/spotifyMoods.js";

// V9.6.2: a playlist que está tocando, como no app do Spotify (modo expandido da janela). Três abas:
// TOCANDO (faixas da playlist/álbum atual, com a faixa atual destacada e busca), A SEGUIR (a fila) e PLAYLISTS
// (as do usuário: abre para ver as faixas e toca uma delas ou a playlist inteira). Clicar numa faixa toca a
// partir dela sem sair da playlist (context_uri + offset no backend).
export default function SpotifyPlaylist({ api, currentUri, showQueue = true, onPlayed, onError }) {
  const [tab, setTab] = useState("now");
  const [list, setList] = useState(null); // { context, current_uri }
  const [queue, setQueue] = useState(null);
  const [playlists, setPlaylists] = useState(null);
  const [opened, setOpened] = useState(null); // uma playlist do usuário aberta na aba PLAYLISTS
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState(null);
  const listRef = useRef(null);
  const scrolledFor = useRef("");

  const fail = useCallback((error) => {
    const view = errorView(error);
    setProblem(view);
    onError?.(view, error);
  }, [onError]);

  const loadList = useCallback(async () => {
    setLoading(true);
    try {
      setList(await api("/api/integrations/spotify/current-list", { timeout: 35000 }));
      setProblem(null);
    } catch (error) {
      fail(error);
    } finally {
      setLoading(false);
    }
  }, [api, fail]);

  const loadQueue = useCallback(async () => {
    try {
      setQueue((await api("/api/integrations/spotify/queue", { timeout: 20000 })).queue || []);
    } catch (error) {
      fail(error);
    }
  }, [api, fail]);

  const loadPlaylists = useCallback(async () => {
    try {
      setPlaylists((await api("/api/integrations/spotify/playlists", { timeout: 20000 })).playlists || []);
    } catch (error) {
      fail(error);
    }
  }, [api, fail]);

  // A lista e a fila acompanham a faixa atual (a lista em si vem do cache do backend, então é barato)
  useEffect(() => { loadList(); }, [loadList, currentUri]);
  useEffect(() => { if (showQueue && tab === "queue") loadQueue(); }, [loadQueue, showQueue, tab, currentUri]);
  useEffect(() => { if (tab === "playlists" && playlists === null) loadPlaylists(); }, [tab, playlists, loadPlaylists]);
  useEffect(() => { if (!showQueue && tab === "queue") setTab("now"); }, [showQueue, tab]);

  const context = opened || list?.context;
  const tracks = useMemo(() => filterTracks(context?.tracks, query), [context, query]);
  const playingIdx = currentIndex(context?.tracks, currentUri);

  // Leva a faixa atual para o meio da lista (uma vez por faixa), como o app faz ao abrir a playlist
  useEffect(() => {
    if (tab !== "now" || opened || query || playingIdx < 0 || !listRef.current) return;
    if (scrolledFor.current === currentUri) return;
    scrolledFor.current = currentUri;
    const row = listRef.current.querySelector(`[data-idx="${playingIdx}"]`);
    row?.scrollIntoView?.({ block: "center" });
  }, [tab, opened, query, playingIdx, currentUri, tracks]);

  const play = async (body) => {
    setProblem(null);
    try {
      await api("/api/integrations/spotify/play-context", { method: "POST", body: JSON.stringify(body), timeout: 40000 });
      onPlayed?.();
      setTimeout(loadList, 900);
    } catch (error) {
      fail(error);
    }
  };

  const playTrack = (track) => {
    if (!track.playable) return;
    if (context?.uri) play({ context_uri: context.uri, track_uri: track.uri });
  };

  const playFromQueue = (i) => {
    const track = queue?.[i];
    if (!track) return;
    // Na fila não dá para "pular para" uma faixa: se ela está na playlist atual, toca dali; senão, toca a fila dali
    const inList = currentIndex(list?.context?.tracks, track.uri) >= 0;
    if (inList && list?.context?.uri) play({ context_uri: list.context.uri, track_uri: track.uri });
    else play({ uris: queue.slice(i).map((t) => t.uri), position: 0 });
  };

  const openPlaylist = async (pl) => {
    setQuery("");
    setOpened({ ...pl, tracks: [], loading: true, type: "playlist" });
    try {
      setOpened(await api(`/api/integrations/spotify/context?uri=${encodeURIComponent(pl.uri)}`, { timeout: 35000 }));
    } catch (error) {
      setOpened(null);
      fail(error);
    }
  };

  const showingList = tab === "now" || (tab === "playlists" && opened);

  return (
    <div className="spl" aria-label="Playlist do Spotify">
      <div className="spl-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "now"} className={tab === "now" ? "is-on" : ""} onClick={() => { setTab("now"); setOpened(null); }}>TOCANDO</button>
        {showQueue && <button type="button" role="tab" aria-selected={tab === "queue"} className={tab === "queue" ? "is-on" : ""} onClick={() => setTab("queue")}>A SEGUIR</button>}
        <button type="button" role="tab" aria-selected={tab === "playlists"} className={tab === "playlists" ? "is-on" : ""} onClick={() => { setTab("playlists"); setOpened(null); }}>PLAYLISTS</button>
      </div>

      {problem && (
        <p className="spl-problem" role="status">{problem.text}</p>
      )}

      {showingList && (
        <>
          <header className="spl-head">
            {opened && <button type="button" className="spl-back" onClick={() => setOpened(null)} aria-label="Voltar para as playlists">←</button>}
            {context?.image ? <img src={context.image} alt="" loading="lazy" /> : <span className="spl-art" aria-hidden="true">♪</span>}
            <div className="spl-title">
              <small>{context?.type === "album" ? "ÁLBUM" : context?.type === "collection" ? "CURTIDAS" : "PLAYLIST"}</small>
              <strong title={context?.name}>{context?.name || (loading ? "Carregando…" : "Sem playlist")}</strong>
              {context?.tracks?.length > 0 && (
                <span>{[context.owner, `${context.total} faixas`, totalDuration(context.tracks)].filter(Boolean).join(" · ")}</span>
              )}
            </div>
            {opened?.uri && (
              <button type="button" className="spl-playall" onClick={() => play({ context_uri: opened.uri, position: 0 })} aria-label={`Tocar a playlist ${opened.name}`}>▶</button>
            )}
          </header>
          {context?.tracks?.length > 0 && (
            <input className="spl-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
              placeholder="Buscar nesta lista" aria-label="Buscar nesta lista" />
          )}
          <ol className="spl-list" ref={listRef}>
            {context && !context.listable && !context.loading && <li className="spl-empty">{context.message}</li>}
            {context?.listable && tracks.length === 0 && <li className="spl-empty">Nada com “{query}” nesta lista.</li>}
            {tracks.map((t) => {
              const now = t.uri === currentUri;
              return (
                <li key={`${t.uri}-${t.index}`} data-idx={t.index}>
                  <button type="button" className={`spl-row${now ? " is-now" : ""}${t.playable ? "" : " is-off"}`}
                    onClick={() => playTrack(t)} aria-current={now ? "true" : undefined}
                    aria-label={`Tocar ${t.title}, de ${t.artist}`} title={t.playable ? "Tocar a partir desta faixa" : "Indisponível no seu país"}>
                    <span className="spl-n">{now ? <i className="spl-eq" aria-hidden="true"><b /><b /><b /></i> : t.index + 1}</span>
                    {t.image ? <img src={t.image} alt="" loading="lazy" /> : <span className="spl-art" aria-hidden="true">♪</span>}
                    <span className="spl-txt"><strong>{t.title}</strong><span>{t.artist}</span></span>
                    <span className="spl-time">{fmtTime(t.duration_ms)}</span>
                  </button>
                </li>
              );
            })}
          </ol>
        </>
      )}

      {tab === "queue" && (
        <ol className="spl-list">
          {queue === null && <li className="spl-empty">Carregando a fila…</li>}
          {queue?.length === 0 && <li className="spl-empty">A fila está vazia.</li>}
          {queue?.map((t, i) => (
            <li key={`${t.uri}-${i}`}>
              <button type="button" className="spl-row" onClick={() => playFromQueue(i)} aria-label={`Tocar ${t.title}, de ${t.artist}`}>
                <span className="spl-n">{i + 1}</span>
                {t.image ? <img src={t.image} alt="" loading="lazy" /> : <span className="spl-art" aria-hidden="true">♪</span>}
                <span className="spl-txt"><strong>{t.title}</strong><span>{t.artist}</span></span>
                <span className="spl-time">{fmtTime(t.duration_ms)}</span>
              </button>
            </li>
          ))}
        </ol>
      )}

      {tab === "playlists" && !opened && (
        <ul className="spl-grid">
          {playlists === null && <li className="spl-empty">Carregando as suas playlists…</li>}
          {playlists?.length === 0 && <li className="spl-empty">Nenhuma playlist na sua conta.</li>}
          {playlists?.map((pl) => (
            <li key={pl.uri}>
              <button type="button" className={`spl-card${pl.uri === list?.context?.uri ? " is-now" : ""}`} onClick={() => openPlaylist(pl)} aria-label={`Abrir a playlist ${pl.name}`}>
                {pl.image ? <img src={pl.image} alt="" loading="lazy" /> : <span className="spl-art" aria-hidden="true">♪</span>}
                <strong>{pl.name}</strong>
                <span>{pl.total} faixas</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
