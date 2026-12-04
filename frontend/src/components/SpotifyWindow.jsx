import { useCallback, useEffect, useRef, useState } from "react";
import SpotifyWidget from "./SpotifyWidget.jsx";
import { canDrag } from "../utils/touchDrag.js";
import {
  PARTS, SIZE_LABELS, SIZES, applySize, clampRect, isSheet, loadPrefs, moveTo, resizeTo, savePrefs, togglePart, viewportOf,
} from "../utils/spotifyWindow.js";
import "../spotify-window.css";

// V9.6.2: a janela do Spotify CONFIGURÁVEL. Antes ela usava a moldura genérica das janelas flutuantes (sempre
// 400 px, voltava para o canto a cada vez e mostrava tudo). Agora tem moldura própria:
// - arrasta pelo cabeçalho e redimensiona pelo canto (só com o mouse, como as outras: no dedo o gesto é rolagem);
// - tamanhos prontos: Mini (uma linha), Normal (o player) e Expandida (player + a playlist que está tocando);
// - fixar (não anda nem muda de tamanho e fica por cima) e esconder (vira uma bolinha ♫; a música continua);
// - a engrenagem escolhe o que aparece (capa grande, barra de progresso, volume, fila, atalhos);
// - tudo isso fica salvo NESTE navegador (utils/spotifyWindow.js explica o porquê).
// No celular (até 760 px) a janela vira uma folha que sobe de baixo, sem arrastar.
export default function SpotifyWindow({ api, onSend, onClose, initialView = null, monitor = 1, onMoveMonitor }) {
  const [viewport, setViewport] = useState(viewportOf);
  const [prefs, setPrefs] = useState(() => {
    const p = loadPrefs();
    // Pedido por voz ("mostra a playlist"): abre no tamanho pedido e reaparece se estava escondida
    const first = initialView && SIZES[initialView] ? { ...applySize(p, initialView), hidden: false } : { ...p, hidden: false };
    savePrefs(first);
    return first;
  });
  const [gear, setGear] = useState(false);
  const prefsRef = useRef(prefs);
  prefsRef.current = prefs;
  const sheet = isSheet(viewport);

  const update = useCallback((patch, persist = true) => {
    setPrefs((cur) => {
      const next = typeof patch === "function" ? patch(cur) : { ...cur, ...patch };
      if (persist) savePrefs(next);
      return next;
    });
  }, []);

  // Tela mudou de tamanho: a janela volta para dentro dela
  useEffect(() => {
    const onResize = () => {
      const vp = viewportOf();
      setViewport(vp);
      setPrefs((cur) => ({ ...cur, ...clampRect(cur, vp, cur.size) }));
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  // Esc fecha a engrenagem
  useEffect(() => {
    if (!gear) return undefined;
    const onKey = (e) => { if (e.key === "Escape") setGear(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [gear]);

  const startPointer = (event, kind) => {
    if (sheet || prefs.pinned || !canDrag(event) || (kind === "move" && event.target.closest("button, input, label"))) return;
    event.preventDefault();
    const start = { left: prefs.left, top: prefs.top, width: prefs.width, height: prefs.height };
    const x0 = event.clientX;
    const y0 = event.clientY;
    const vp = viewportOf();
    const size = prefs.size;
    const move = (e) => {
      const rect = kind === "move" ? moveTo(start, e.clientX - x0, e.clientY - y0, vp, size) : resizeTo(start, e.clientX - x0, e.clientY - y0, vp, size);
      update(rect, false); // grava só ao soltar
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.style.userSelect = "";
      savePrefs(prefsRef.current);
    };
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  if (prefs.hidden) {
    return (
      <button type="button" className="spw-bubble" onClick={() => update({ hidden: false })} aria-label="Mostrar a janela do Spotify" title="Mostrar o Spotify">
        <span aria-hidden="true">♫</span>
      </button>
    );
  }

  const style = sheet ? undefined : { left: prefs.left, top: prefs.top, width: prefs.width, height: prefs.height };

  return (
    <div
      className={`spw spw-${prefs.size}${sheet ? " is-sheet" : ""}${prefs.pinned ? " is-pinned" : ""}`}
      style={style}
      role="dialog"
      aria-label="Spotify"
    >
      <div className="spw-bar" onPointerDown={(e) => startPointer(e, "move")}>
        {sheet && <span className="spw-grip" aria-hidden="true" />}
        <span className="spw-title">♫ Spotify{!sheet && monitor > 1 ? ` · Monitor ${monitor}` : ""}</span>
        <div className="spw-sizes" role="group" aria-label="Tamanho da janela">
          {Object.keys(SIZES).map((s) => (
            <button key={s} type="button" className={prefs.size === s ? "is-on" : ""} aria-pressed={prefs.size === s}
              onClick={() => update((cur) => applySize(cur, s, viewportOf()))} title={`Tamanho: ${SIZE_LABELS[s]}`}>
              {SIZE_LABELS[s]}
            </button>
          ))}
        </div>
        <div className="spw-actions">
          <button type="button" onClick={() => setGear((g) => !g)} aria-expanded={gear} aria-label="Escolher o que aparece" title="O que aparece">⚙</button>
          {!sheet && (
            <button type="button" className={prefs.pinned ? "is-on" : ""} onClick={() => update({ pinned: !prefs.pinned })}
              aria-pressed={prefs.pinned} aria-label={prefs.pinned ? "Soltar a janela" : "Fixar a janela"} title={prefs.pinned ? "Fixada (não anda e fica por cima)" : "Fixar no lugar"}>
              {prefs.pinned ? "📌" : "📍"}
            </button>
          )}
          {!sheet && onMoveMonitor && <button type="button" onClick={onMoveMonitor} aria-label="Mover janela para outro monitor" title="Mover para monitor">▦</button>}
          <button type="button" onClick={() => update({ hidden: true })} aria-label="Esconder a janela (a música continua)" title="Esconder">—</button>
          <button type="button" onClick={onClose} aria-label="Fechar a janela do Spotify" title="Fechar">×</button>
        </div>
      </div>

      {gear && (
        <div className="spw-gear" role="group" aria-label="O que aparece na janela">
          <strong>O QUE APARECE</strong>
          {PARTS.map((part) => (
            <label key={part.id}>
              <input type="checkbox" checked={prefs.show[part.id] !== false} onChange={() => update((cur) => togglePart(cur, part.id))} />
              <span>{part.label}</span>
            </label>
          ))}
          <small>Fica salvo nesta tela.</small>
        </div>
      )}

      <div className="spw-body">
        <SpotifyWidget api={api} onSend={onSend} mode={prefs.size} show={prefs.show} />
      </div>

      {!sheet && !prefs.pinned && (
        <span className="spw-resize" onPointerDown={(e) => startPointer(e, "resize")} aria-hidden="true" title="Arraste para mudar o tamanho" />
      )}
    </div>
  );
}
