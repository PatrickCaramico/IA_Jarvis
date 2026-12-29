// V9.6.2: Configurações › Bloqueio › APARÊNCIA. Temas prontos, cor de destaque, fundo, relógio e intensidade da
// animação, com uma prévia que muda na hora.
// V9.6.3: a foto de fundo e a frase saíram: bloqueada, a tela não mostra nada pessoal. O que estava salvo continua salvo.
import { useEffect, useState } from "react";
import { animacaoAgora } from "../../utils/desbloqueio.js";
import {
  ACCENTS, BACKGROUNDS, CLOCK_STYLES, MOTIONS, PRESETS, lockLook, lockLookProps, matchingPreset,
} from "../../utils/lockAppearance.js";
import { Note, Section, SelectRow } from "./SettingsControls.jsx";

export default function LockLookSection({ prefs, onPatch }) {
  const look = lockLook(prefs);
  const preview = lockLookProps(prefs);
  const preset = matchingPreset(prefs);
  const gamer = Boolean(prefs.modo_gamer?.ativo);
  const [agora, setAgora] = useState("");
  useEffect(() => { // o modo leve e o jogo entram e saem com a janela aberta
    const ver = () => setAgora(animacaoAgora(look.motion, gamer));
    ver();
    const t = setInterval(ver, 2000);
    return () => clearInterval(t);
  }, [look.motion, gamer]);
  const now = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

  return (
    <Section title="APARÊNCIA DA TELA DE BLOQUEIO">
      <div {...preview} className="lk-preview" aria-label="Prévia da tela de bloqueio">
        <div className="lk-preview-orb" />
        <div className="lk-preview-clock">{now}</div>
      </div>

      <span className="block text-xs font-['Orbitron'] text-cyan-200 pt-2">Temas prontos</span>
      <div className="lk-presets">
        {PRESETS.map((p) => (
          <button key={p.id} type="button" className={`lk-preset${preset === p.id ? " is-on" : ""}`}
            style={{ "--sw": ACCENTS[p.look.lock_accent].rgb }} onClick={() => onPatch({ ...p.look })}>
            <b>{p.label}</b><small>{p.hint}</small>
          </button>
        ))}
      </div>

      <span className="block text-xs font-['Orbitron'] text-cyan-200 pt-2">Cor de destaque</span>
      <div className="lk-swatches" role="radiogroup" aria-label="Cor de destaque">
        {Object.entries(ACCENTS).map(([key, a]) => (
          <button key={key} type="button" role="radio" aria-checked={look.accent === key} title={a.label} aria-label={a.label}
            className={`lk-swatch${look.accent === key ? " is-on" : ""}`} style={{ "--sw": a.rgb }}
            onClick={() => onPatch({ lock_accent: key })} />
        ))}
      </div>

      <SelectRow label="Fundo" value={look.background}
        onChange={(v) => onPatch({ lock_background: v })}
        options={Object.entries(BACKGROUNDS)} />
      <SelectRow label="Relógio" value={look.clock} onChange={(v) => onPatch({ lock_clock_style: v })} options={Object.entries(CLOCK_STYLES)} />
      <SelectRow label="Animação" value={look.motion} onChange={(v) => onPatch({ lock_motion: v })} options={Object.entries(MOTIONS)} />
      <p className="lk-agora" role="status">{agora}</p>

      <Note>A cor vale para o estado bloqueado. Reconhecendo, reconhecido, PIN e erro têm cor própria. A animação acompanha o desbloqueio sem atrasar a entrada, para sozinha com a tela parada e se desliga no modo leve e no Modo Gamer.</Note>
    </Section>
  );
}
