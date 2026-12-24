import { useCallback, useEffect, useState } from "react";
import ScreenHead from "./ui/ScreenHead.jsx";
import useEscape from "../hooks/useEscape.js";

export default function MonitorPanel({ onClose, onOpenWindow, onOpenSpotifyWindow }) {
  const [screens, setScreens] = useState([]);
  const [extended, setExtended] = useState(false);
  const [message, setMessage] = useState("");

  const detect = useCallback(async () => {
    setMessage("");
    try {
      setExtended(Boolean(window.screen?.isExtended));
      if (window.getScreenDetails) {
        const details = await window.getScreenDetails();
        setScreens(details.screens.map((screen, index) => ({
          index: index + 1,
          width: screen.width,
          height: screen.height,
          left: screen.availLeft,
          top: screen.availTop,
          primary: screen.isPrimary,
        })));
        return;
      }
      setScreens([{
        index: 1,
        width: window.screen.width,
        height: window.screen.height,
        left: window.screen.availLeft,
        top: window.screen.availTop,
        primary: true,
      }]);
      setMessage("O navegador não liberou a lista completa de monitores. A tela atual foi detectada.");
    } catch {
      setMessage("Permissão de gerenciamento de janelas não concedida. Mostrando apenas a tela atual.");
      setScreens([{
        index: 1,
        width: window.screen.width,
        height: window.screen.height,
        left: window.screen.availLeft,
        top: window.screen.availTop,
        primary: true,
      }]);
    }
  }, []);

  useEffect(() => { detect(); }, [detect]);
  useEscape(onClose);

  return (
    <div className="jm-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section className="jm is-wide" role="dialog" aria-modal="true" aria-label="Monitores">
        <ScreenHead icon="▥" title="Monitores" sub="Mandar telas do JARVIS para outro monitor" onClose={onClose} />
        <p className="mb-3 text-sm text-arc-300/80">
          {extended ? "Modo multi-monitor detectado." : "A janela atual está em uma única área de trabalho."}
        </p>
        <div className="space-y-2">
          {screens.map((screen) => (
            <div key={screen.index} className="flex items-center justify-between rounded border border-arc-700/70 p-3">
              <div>
                <p className="text-sm text-arc-100">Monitor {screen.index} {screen.primary && "· principal"}</p>
                <p className="text-xs text-arc-300/60">{screen.width} × {screen.height} · posição {screen.left}, {screen.top}</p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => {
                    window.open(
                      `${window.location.origin}${import.meta.env.BASE_URL}?display=secondary&monitor=${screen.index}`,
                      `jarvis-display-${screen.index}`,
                      `width=${screen.width || 1280},height=${screen.height || 720},left=${screen.left || 100},top=${screen.top || 100}`
                    );
                  }}
                  className="rounded border border-cyan-400/80 bg-cyan-950/40 px-3 py-1.5 text-xs font-['Orbitron'] text-cyan-200 hover:bg-cyan-500/30"
                >
                  Abrir Central na Tela {screen.index}
                </button>
                <button type="button" onClick={() => onOpenWindow(screen.index)} className="rounded border border-arc-400/50 px-3 py-1.5 text-xs text-arc-200 hover:bg-arc-500/20">
                  Clima
                </button>
                <button type="button" onClick={() => onOpenSpotifyWindow(screen.index)} className="rounded border border-emerald-400/50 px-3 py-1.5 text-xs text-emerald-200 hover:bg-emerald-500/20">
                  Spotify
                </button>
              </div>
            </div>
          ))}
        </div>
        {message && <p className="mt-3 text-xs text-amber-200/80">{message}</p>}
        <button type="button" onClick={detect} className="mt-4 rounded border border-arc-600 px-3 py-2 text-xs text-arc-200 hover:bg-arc-500/20">
          Detectar novamente
        </button>
      </section>
    </div>
  );
}
