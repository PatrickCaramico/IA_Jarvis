// V9.6.4: Configurações › Festas. As datas do tema de Natal e de Ano Novo, e o desligar.
import { useState } from "react";
import { MAX_DIAS, NOMES, PADRAO, diasDe, temaDe } from "../../utils/festas.js";
import { Note, Section, Toggle } from "./SettingsControls.jsx";

const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];

function Dia({ rotulo, valor, onChange }) {
  const [mes, dia] = valor.split("-");
  const campo = "rounded border border-cyan-500/30 bg-black/50 px-2 py-1.5 text-xs text-cyan-100";
  const ultimo = new Date(2024, Number(mes), 0).getDate();
  return (
    <span className="flex items-center gap-1">
      <select aria-label={`${rotulo}: dia`} className={campo} value={dia} onChange={(e) => onChange(`${mes}-${e.target.value}`)}>
        {Array.from({ length: ultimo }, (_, i) => String(i + 1).padStart(2, "0")).map((d) => <option key={d} value={d}>{Number(d)}</option>)}
      </select>
      <select aria-label={`${rotulo}: mês`} className={campo} value={mes} onChange={(e) => {
        const fim = new Date(2024, Number(e.target.value), 0).getDate();
        onChange(`${e.target.value}-${String(Math.min(Number(dia), fim)).padStart(2, "0")}`);
      }}>
        {MESES.map((m, i) => <option key={m} value={String(i + 1).padStart(2, "0")}>{m}</option>)}
      </select>
    </span>
  );
}

export default function FestasSettings({ prefs, onPatch }) {
  const st = { ...PADRAO, ...(prefs.festas || {}) };
  const [erro, setErro] = useState("");
  const salvar = (patch) => {
    const novo = { ...st, ...patch };
    const longo = Object.keys(NOMES).find((k) => diasDe(novo[k]) > MAX_DIAS);
    setErro(longo ? `Não mudei: ${NOMES[longo]} ficaria com mais de ${MAX_DIAS} dias.` : "");
    if (!longo) onPatch({ festas: novo });
  };
  const { festa, chave } = temaDe(st);
  const agora = chave ? NOMES[chave.replace(/-\d+$/, "")] : "";
  return (
    <Section title="TEMA DE FESTAS">
      <Toggle label="Tema de Natal e Ano Novo" checked={st.ativo} hint="Aparece e sai sozinho nas datas abaixo. Não toca som e não liga microfone nem câmera."
        onChange={(v) => salvar({ ativo: v, ...(v ? { desligado: "" } : {}) })} />
      {st.ativo && chave && (
        <Toggle label={`Mostrar o tema de ${agora} agora`} checked={Boolean(festa)} hint="Desligar aqui vale só para esta festa. A próxima volta sozinha."
          onChange={(v) => salvar({ desligado: v ? "" : chave })} />
      )}
      {Object.entries(NOMES).map(([k, nome]) => (
        <div key={k} className="flex flex-wrap items-center gap-2 py-1.5">
          <span className="w-20 text-xs font-['Orbitron'] text-cyan-200">{nome}</span>
          <Dia rotulo={`${nome}, começo`} valor={st[k][0]} onChange={(v) => salvar({ [k]: [v, st[k][1]] })} />
          <span className="text-xs text-cyan-300/60">até</span>
          <Dia rotulo={`${nome}, fim`} valor={st[k][1]} onChange={(v) => salvar({ [k]: [st[k][0], v] })} />
        </div>
      ))}
      {erro && <Note tone="warn">{erro}</Note>}
      <Note>No Modo Gamer, Foco, Estúdio, Fã ou Torcedor, o tema espera. No modo leve, sem neve.</Note>
    </Section>
  );
}
