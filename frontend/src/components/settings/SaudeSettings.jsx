import { useState } from "react";
import useDiarioSaude from "../../hooks/useDiarioSaude.js";
import { DiarioFechado } from "../DiarioSaude.jsx";
import AvisoPrazo from "../AvisoPrazo.jsx";
import RegistrosSaude from "../RegistrosSaude.jsx";
import { Note, Section, Toggle } from "./SettingsControls.jsx";
import "../../diario-saude.css";

// V9.6.3 (Atualização Baymax): quando perguntar e o que mostrar. Os registros ficam na página Memória.
export function CheckinSettings({ prefs, onPatch }) {
  const on = prefs.checkin_saude !== false;
  const comBomDia = prefs.checkin_saude_bom_dia !== false;
  return (
    <div className="space-y-3">
      <Section title="PERGUNTA DA MANHÃ">
        <Toggle label="Perguntar como foi a noite" hint="Uma vez por dia, só com o senhor livre no PC. Nunca em foco, gravação, jogo, visita ou silêncio."
          checked={on} onChange={(v) => onPatch({ checkin_saude: v })} />
        <Toggle label="Logo depois do bom dia" hint="Sem o bom dia, pergunto no horário abaixo." disabled={!on}
          checked={comBomDia} onChange={(v) => onPatch({ checkin_saude_bom_dia: v })} />
        <label className="flex items-center justify-between gap-3 py-1.5 text-xs font-['Orbitron'] text-cyan-200">Horário
          <input type="time" value={prefs.checkin_saude_hora || "10:00"} disabled={!on} onChange={(e) => e.target.value && onPatch({ checkin_saude_hora: e.target.value })}
            className="rounded border border-cyan-500/30 bg-black/60 p-1.5 text-xs text-cyan-100" />
        </label>
        <Toggle label="Perguntar também de ontem" hint="“E ontem, como foi?”, em uma frase. Dá para pular." disabled={!on}
          checked={prefs.checkin_saude_dia !== false} onChange={(v) => onPatch({ checkin_saude_dia: v })} />
        <Note>Só guardo depois do seu “sim”, no diário cifrado. “Abre o check-in” pergunta como o senhor está, a qualquer hora.</Note>
        <Note>“Hoje não” encerra o dia. Depois de três recusas seguidas, pergunto a cada três dias; depois de cinco, pergunto uma vez se quer pausar.</Note>
      </Section>
      <Section title="NA TELA">
        <Toggle label="Resumo da semana" hint="Aos domingos, junto do check-in: humor, dor e sono em frases simples. Só na tela."
          checked={!!prefs.saude_resumo_semanal} onChange={(v) => onPatch({ saude_resumo_semanal: v })} />
        <Toggle label="Avisar de registro recente na tela Hoje" hint="Diz só que existe, nunca o que é. Some com visita."
          checked={!!prefs.saude_cartao_hoje} onChange={(v) => onPatch({ saude_cartao_hoje: v })} />
      </Section>
      <Section title="PRIVACIDADE">
        <Note>O diário fica cifrado para o seu usuário deste Windows, no PC e no backup. Se o PC for formatado ou trocado, ele não abre mais.
          Nenhuma IA recebe o que está nele, e a voz não repete o que o senhor respondeu.</Note>
        <Note>Dor sai sozinha depois de 1 ano e check-in depois de 120 dias, sempre com aviso no diário 15 dias antes. O senhor pode guardar sem prazo.</Note>
        <Note tone="warn">Isto não é avaliação médica. Em emergência, ligue 192.</Note>
      </Section>
    </div>
  );
}

export default function SaudeMemoria({ api }) {
  const { dados, erro, pedir } = useDiarioSaude(api);
  const [aberto, setAberto] = useState(false); // coberto até pedir, como as memórias privadas desta página
  return (
    <Section title={`♡ DIÁRIO DE SAÚDE${dados && !dados.fechado ? ` · ${dados.registros.length}` : ""}`}>
      <Note>Só o que o senhor contou, com a data. Cifrado neste PC, fora da IA, da nuvem e do arquivo de exportar.</Note>
      {erro && <Note tone="warn">{erro}</Note>}
      {dados?.fechado && <DiarioFechado pedir={pedir} />}
      {dados && !dados.fechado && (
        <button type="button" className="lgw-btn" aria-expanded={aberto} onClick={() => setAberto(!aberto)}>{aberto ? "COBRIR" : "MOSTRAR OS REGISTROS"}</button>
      )}
      {!aberto && dados?.a_vencer.length > 0 && <Note tone="warn">Há registros antigos que vão sair sozinhos. Mostre os registros para decidir.</Note>}
      {aberto && dados && !dados.fechado && <><AvisoPrazo dados={dados} pedir={pedir} /><RegistrosSaude dados={dados} pedir={pedir} /></>}
    </Section>
  );
}
