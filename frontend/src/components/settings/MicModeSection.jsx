import { useEffect, useRef, useState } from "react";
import { Note, Section, SelectRow, Toggle } from "./SettingsControls.jsx";
import { MIC_MODES, MIC_MODE_HINTS, MIC_PRIVACY, WAKE_SENSITIVITY, micMode, micModePatch, testRows, testText } from "../../utils/micMode.js";

const NIVEL = Object.fromEntries(WAKE_SENSITIVITY.map(([v, l]) => [v, l.split(" ")[0].toLowerCase()]));

// V9.6.3: aba Microfone: espera pelo nome ou só no botão, sensibilidade, pausas, o teste guiado e o que sai do PC.
export default function MicModeSection({ api, prefs, onPatch }) {
  const mode = micMode(prefs);
  const [test, setTest] = useState(null);
  const timer = useRef(null);

  useEffect(() => () => clearInterval(timer.current), []);

  const startTest = async () => {
    clearInterval(timer.current);
    const falhou = (err) => setTest({ ativo: false, resultados: [], erro: err.message || "Não consegui falar com o PC." });
    try {
      setTest(await api("/api/voice/wake/test", { method: "POST" }));
    } catch (err) {
      falhou(err);
      return;
    }
    timer.current = setInterval(async () => {
      try {
        const st = await api("/api/voice/wake/test");
        setTest(st);
        if (!st.ativo) clearInterval(timer.current);
      } catch (err) {
        clearInterval(timer.current);
        falhou(err);
      }
    }, 400);
  };

  return (
    <div className="space-y-3">
      <Section title="MICROFONE DO PC">
        <SelectRow label="🎙 Microfone" value={mode} options={MIC_MODES} onChange={(v) => onPatch(micModePatch(v))} />
        <Note>{MIC_MODE_HINTS[mode]}</Note>
        <Note>Por voz: “Jarvis, desliga o microfone”. Desligado, ele só volta por aqui, pelo botão do indicador ou a pedido escrito.</Note>
      </Section>

      {mode === "palavra" && (
        <Section title="QUANDO NÃO ACIONAR PELO NOME">
          <Toggle label="Em reunião" hint="Teams, Zoom, Webex ou o modo reunião ligado."
            checked={!!prefs.wake_pause_meeting} onChange={(v) => onPatch({ wake_pause_meeting: v })} />
          <Toggle label="Em jogo" hint="Jogo ou programa em tela cheia (vídeo no navegador não conta)."
            checked={!!prefs.wake_pause_game} onChange={(v) => onPatch({ wake_pause_game: v })} />
          <Toggle label="Gravando" hint="OBS ou outro gravador aberto, ou o modo gravar do JARVIS."
            checked={!!prefs.wake_pause_recording} onChange={(v) => onPatch({ wake_pause_recording: v })} />
        </Section>
      )}

      <Section title="SENSIBILIDADE E TESTE">
        <SelectRow label="Sensibilidade do “Jarvis”" value={prefs.wake_sensitivity || "media"} options={WAKE_SENSITIVITY}
          onChange={(v) => onPatch({ wake_sensitivity: v })} />
        <Note>O teste dura meio minuto: diga o nome três vezes e duas frases parecidas. Nada do que for dito é guardado ou vira pedido.</Note>
        <button type="button" onClick={startTest} disabled={test?.ativo}
          className="rounded border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-['Orbitron'] text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-50">
          {test && !test.ativo ? "Testar de novo" : "Testar o meu “Jarvis”"}
        </button>
        {test && (
          <div className="mic-test">
            <p role="status">{testText(test)}</p>
            <ul>
              {testRows(test).map((r, i) => (
                <li key={`${r.frase}-${i}`} data-ok={r.ok === null ? undefined : r.ok}><b>“{r.frase}”</b> <span>{r.texto}</span></li>
              ))}
            </ul>
            {!test.ativo && test.sugestao && test.sugestao !== (prefs.wake_sensitivity || "media") && (
              <button type="button" onClick={() => onPatch({ wake_sensitivity: test.sugestao })}
                className="rounded border border-cyan-300 bg-cyan-500/20 px-3 py-1.5 text-xs text-cyan-50">
                Usar sensibilidade {NIVEL[test.sugestao]}
              </button>
            )}
          </div>
        )}
      </Section>

      <Section title="O QUE SAI DO PC">
        <Note>{MIC_PRIVACY}</Note>
      </Section>
    </div>
  );
}
