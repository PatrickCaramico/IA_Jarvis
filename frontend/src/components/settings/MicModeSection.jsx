import { useEffect, useRef, useState } from "react";
import { Note, SelectRow, Toggle } from "./SettingsControls.jsx";
import { MIC_MODES, MIC_MODE_HINTS, WAKE_SENSITIVITY, micMode, micModePatch, wakeTestText } from "../../utils/micMode.js";

// V9.6.2: modo do microfone (botão / só quando chamar "Jarvis" / sempre), sensibilidade, pausas e o teste "diga Jarvis".
export default function MicModeSection({ api, prefs, onPatch }) {
  const mode = micMode(prefs);
  const [test, setTest] = useState(null); // null | { waiting, status }
  const timer = useRef(null);

  useEffect(() => () => clearInterval(timer.current), []);

  const startTest = async () => {
    clearInterval(timer.current);
    try {
      const first = await api("/api/voice/wake/test", { method: "POST" });
      setTest({ waiting: true, status: first });
    } catch {
      setTest({ waiting: false, status: { active: false, heard: false } });
      return;
    }
    const started = Date.now();
    timer.current = setInterval(async () => {
      let status = null;
      try {
        status = await api("/api/voice/wake/test");
      } catch {
        status = null;
      }
      const done = status?.heard || Date.now() - started > 13000;
      setTest({ waiting: !done, status: status || { active: false, heard: false } });
      if (done) clearInterval(timer.current);
    }, 1000);
  };

  return (
    <div className="space-y-1">
      <SelectRow label="🎙 Microfone" value={mode} options={MIC_MODES} onChange={(v) => onPatch(micModePatch(v))} />
      <Note>{MIC_MODE_HINTS[mode]}</Note>
      {mode === "palavra" && (
        <>
          <SelectRow label="Sensibilidade do “Jarvis”" value={prefs.wake_sensitivity || "media"} options={WAKE_SENSITIVITY}
            onChange={(v) => onPatch({ wake_sensitivity: v })} />
          <Toggle label="Não acionar em reunião" hint="Teams, Zoom, Webex ou o modo reunião ligado."
            checked={!!prefs.wake_pause_meeting} onChange={(v) => onPatch({ wake_pause_meeting: v })} />
          <Toggle label="Não acionar em jogo" hint="Jogo ou programa em tela cheia (vídeo no navegador não conta)."
            checked={!!prefs.wake_pause_game} onChange={(v) => onPatch({ wake_pause_game: v })} />
          <Toggle label="Não acionar gravando" hint="OBS ou outro gravador aberto, ou o modo gravar do JARVIS."
            checked={!!prefs.wake_pause_recording} onChange={(v) => onPatch({ wake_pause_recording: v })} />
          <Note>Para desligar pela voz: “Jarvis, para de ouvir” (volta para o 🎙).</Note>
        </>
      )}
      {mode !== "sempre" && (
        <div className="flex items-center justify-between gap-3 py-1.5">
          <button type="button" onClick={startTest} disabled={test?.waiting}
            className="rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-1 text-xs font-['Orbitron'] text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-50">
            Testar: diga “Jarvis”
          </button>
          {test && <span className="text-[11px] text-cyan-200" role="status">{wakeTestText(test.status, test.waiting)}</span>}
        </div>
      )}
    </div>
  );
}
