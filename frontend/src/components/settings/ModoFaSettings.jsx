// V9.6.2: Configurações › Modo Fã. Filme, data e hora da sessão, cinema, sala, assento e o aviso "hora de sair".
// Tudo também dá para dizer por voz ("minha sessão é sábado às 10:15 no Cinemark Tietê"). Salva o objeto inteiro
// em "modo_fa" (o backend valida e guarda os marcos já avisados).
import { useEffect, useState } from "react";
import { Note, Section, SelectRow, Toggle } from "./SettingsControls.jsx";
import { TELA_REMOTA } from "../../utils/api.js";
import { CHECKLIST, SAIR_OPCOES, toInput } from "../../utils/modoFa.js";

const FIELDS = [
  ["titulo", "Filme ou evento", "Vingadores: Doomsday"],
  ["cinema", "Cinema", "Ex.: Cinemark Tietê"],
  ["sala", "Sala", "Ex.: 5"],
  ["assento", "Assento", "Ex.: F12"],
];

export default function ModoFaSettings({ prefs, onPatch }) {
  const st = prefs.modo_fa || {};
  const [form, setForm] = useState(() => ({
    titulo: st.titulo || "Vingadores: Doomsday", cinema: st.cinema || "", sala: st.sala || "", assento: st.assento || "",
    sessao: toInput(st.sessao),
  }));
  useEffect(() => {
    setForm({ titulo: st.titulo || "Vingadores: Doomsday", cinema: st.cinema || "", sala: st.sala || "",
      assento: st.assento || "", sessao: toInput(st.sessao) });
  }, [st.titulo, st.cinema, st.sala, st.assento, st.sessao]);

  const save = (patch) => onPatch({ modo_fa: { ...st, ...patch } });
  const commit = (key) => {
    const value = key === "sessao" ? form.sessao : form[key].trim();
    if (value !== (key === "sessao" ? toInput(st.sessao) : st[key] || "")) save({ [key]: value });
  };
  const checklist = st.checklist || {};

  return (
    <div className="space-y-4">
      <Section title="MODO FÃ">
        <Toggle label="Modo Fã ligado" checked={Boolean(st.ativo) && !st.assistido}
          hint="O JARVIS entra no clima do filme: relógio da missão na central e no bloqueio, avisos de 30 dias, 7 dias, 24 horas, hora de sair, 1 hora e na hora da sessão."
          onChange={(v) => save({ ativo: v, assistido: false })} />
        <Toggle label="Voz sombria" checked={st.voz_sombria !== false}
          hint="Com o Modo Fã ligado, o JARVIS fala mais grave e mais devagar, no tom ameaçador do tema. (V9.6.3)"
          onChange={(v) => save({ voz_sombria: v })} />
        <Toggle label="Escudo anti-spoiler" checked={st.escudo_spoiler !== false}
          hint="Até o senhor assistir, as notícias que falam do filme somem dos cartões, do briefing, do bloqueio e dos avisos. Por voz: “desliga o escudo anti-spoiler”. (V9.6.3)"
          onChange={(v) => save({ escudo_spoiler: v })} />

        {FIELDS.filter(([key]) => !TELA_REMOTA || key === "titulo").map(([key, label, ph]) => (
          <label key={key} className="block py-1">
            <span className="block text-xs font-['Orbitron'] text-cyan-200 pb-1">{label}</span>
            <input value={form[key]} maxLength={60} placeholder={ph}
              onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} onBlur={() => commit(key)}
              className="w-full rounded border border-cyan-500/30 bg-black/50 px-2 py-1.5 text-xs text-cyan-100" />
          </label>
        ))}

        <label className="block py-1">
          <span className="block text-xs font-['Orbitron'] text-cyan-200 pb-1">Data e hora da sessão</span>
          <input type="datetime-local" value={form.sessao}
            onChange={(e) => setForm((f) => ({ ...f, sessao: e.target.value }))} onBlur={() => commit("sessao")}
            className="rounded border border-cyan-500/30 bg-black/50 px-2 py-1.5 text-xs text-cyan-100" />
        </label>
        {TELA_REMOTA && <Note>Cinema, sala e assento ficam só no PC.</Note>}
        <Note>Sem sessão, a contagem vai até a estreia ({st.estreia ? st.estreia.split("-").reverse().join("/") : "17/12"}).</Note>

        <SelectRow label="Avisar a hora de sair" value={String(st.sair_antes_min ?? 60)}
          onChange={(v) => save({ sair_antes_min: Number(v) })} options={SAIR_OPCOES.map(([v, l]) => [String(v), l])} />
      </Section>

      <Section title="CHECKLIST DA SESSÃO">
        {CHECKLIST.map(([k, label]) => (
          <Toggle key={k} label={label} checked={Boolean(checklist[k])}
            onChange={(v) => save({ checklist: { ...checklist, [k]: v } })} />
        ))}
        <Note>Também por voz: "checklist da sessão", "marca o ingresso no checklist" ou "pipoca ok".</Note>
      </Section>

      <Note>
        Por voz: "liga o Modo Fã", "minha sessão é sábado às 10:15 no Cinemark Tietê, sala 5, assento F12",
        "quanto falta para a sessão?", "nível de ameaça" e, depois do filme, "já assisti o filme". O cinema, a sala e o
        assento não aparecem na tela de bloqueio.
      </Note>
    </div>
  );
}
