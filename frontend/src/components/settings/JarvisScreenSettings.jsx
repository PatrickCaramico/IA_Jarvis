import { useCallback, useEffect, useState } from "react";
import { Note, Section, Toggle } from "./SettingsControls.jsx";
import { runSkill } from "../../utils/deskSkills.js";
import { monitorBoxes, monitorLabel, screenSummary } from "../../utils/jarvisScreen.js";
import "./jarvisScreen.css";

// V9.6.2: a tela do JARVIS — o monitor onde ele pesquisa num navegador visível. Tudo passa pela skill tela_jarvis
// (rota genérica /api/skills/tela_jarvis/run, só no próprio PC); por voz: "Jarvis, usa a tela da direita".
export default function JarvisScreenSettings({ api }) {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState("");

  const flash = (text) => {
    setStatus(text);
    setTimeout(() => setStatus(""), 3000);
  };

  const load = useCallback(async () => {
    const res = await runSkill(api, "tela_jarvis", { args: { acao: "listar" } });
    setData(res.ok ? res.data : { monitores: [], erro: res.speech });
  }, [api]);

  useEffect(() => { load(); }, [load]);

  const run = async (args) => {
    const res = await runSkill(api, "tela_jarvis", { args });
    flash(res.ok ? `✓ ${res.speech}` : res.speech);
    await load();
  };

  if (!data) return null;
  const mons = data.monitores || [];
  const boxes = monitorBoxes(mons);
  return (
    <Section title="TELA DO JARVIS">
      <p className="text-[11px] leading-snug text-cyan-200/80">
        O monitor onde o JARVIS pesquisa com o navegador à vista: ele busca, lê os melhores sites numa aba só, mostra
        os trechos num painel ao lado e fala a resposta com as fontes.
      </p>
      {boxes.length > 1 && (
        <div className="jscreen-map" aria-hidden="true">
          {boxes.map((b) => (
            <span
              key={b.numero}
              className={`jscreen-mon${b.escolhido ? " is-on" : ""}`}
              style={{ left: `${b.x}%`, top: `${b.y}%`, width: `${b.w}%`, height: `${b.h}%` }}
            >
              {b.numero}
            </span>
          ))}
        </div>
      )}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {mons.length > 1 && (
          <button
            type="button"
            onClick={() => run({ acao: "escolher", monitor: 0 })}
            aria-pressed={!data.escolhido}
            className={`jscreen-opt${!data.escolhido ? " is-on" : ""}`}
          >
            <strong>{!data.escolhido ? "● " : ""}Automático</strong>
            <span>O monitor que não é o principal.</span>
          </button>
        )}
        {mons.map((m) => {
          const on = data.escolhido === m.numero;
          return (
            <button
              key={m.numero}
              type="button"
              disabled={mons.length < 2}
              onClick={() => run({ acao: "escolher", monitor: m.numero })}
              aria-pressed={on}
              className={`jscreen-opt${on ? " is-on" : ""}`}
            >
              <strong>{on ? "● " : ""}{monitorLabel(m)}</strong>
              <span>{m.escolhido ? "É a tela do JARVIS agora." : "Usar este monitor."}</span>
            </button>
          );
        })}
      </div>
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button type="button" className="jscreen-btn" onClick={() => run({ acao: "identificar" })} disabled={!mons.length}>
          Identificar as telas
        </button>
        <span className="text-[10px] text-cyan-300/60">Mostra o número grande em cada monitor por 4 segundos.</span>
      </div>
      <Toggle
        label="TODA PESQUISA NA TELA"
        hint="“Jarvis, pesquisa…” sempre abre o navegador na tela dele. Desligado: só quando o senhor disser “na tela”."
        checked={data.sempre}
        onChange={(on) => run({ acao: "sempre", ligado: on })}
      />
      <Note>
        {data.erro || screenSummary(data)} O navegador do JARVIS tem um perfil só dele, sem as suas senhas: ele só lê e
        navega, e nada do que a página diz vira comando. {status}
      </Note>
    </Section>
  );
}
