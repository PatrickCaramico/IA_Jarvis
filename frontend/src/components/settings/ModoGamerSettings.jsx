// V9.6.3: Configurações › Modo Gamer: o que avisa pelo Windows, a resposta dos pedidos e o preset do segundo monitor.
// Ligar e desligar passa pelo pedido ("modo gamer"), que também arruma as janelas e dá o resumo da saída.
import { useEffect, useState } from "react";
import { Note, Section, SelectRow, Toggle } from "./SettingsControls.jsx";
import { AVISOS, lista, normalize, texto, trocar } from "../../utils/modoGamer.js";

function Linhas({ label, value, placeholder, onSave }) {
  const [txt, setTxt] = useState(texto(value));
  useEffect(() => setTxt(texto(value)), [texto(value)]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <label className="block py-1">
      <span className="block text-xs font-['Orbitron'] text-cyan-200 pb-1">{label}</span>
      <textarea rows={3} value={txt} placeholder={placeholder} onChange={(e) => setTxt(e.target.value)}
        onBlur={() => texto(lista(txt)) !== texto(value) && onSave(lista(txt))}
        className="w-full rounded border border-cyan-500/30 bg-black/50 px-2 py-1.5 text-xs text-cyan-100" />
    </label>
  );
}

export default function ModoGamerSettings({ prefs, onPatch, onCommand }) {
  const st = normalize(prefs.modo_gamer);
  const save = (patch) => onPatch({ modo_gamer: { ...st, ...patch } });
  return (
    <div className="space-y-4">
      <Section title="MODO GAMER">
        <Toggle label="Modo Gamer ligado" checked={st.ativo}
          hint="O JARVIS fica calado e fora da tela do jogo. Por voz: “modo gamer” e “sai do modo gamer”."
          onChange={(v) => onCommand(v ? "modo gamer" : "sai do modo gamer")} />
        <SelectRow label="Quando eu peço algo" value={st.resposta} onChange={(v) => save({ resposta: v })}
          options={[["silencio", "Faz em silêncio"], ["minima", "Faz e dá um toque curto"]]} />
        <Note>Para ouvir uma resposta, termine o pedido com “em voz alta”.</Note>
      </Section>

      <Section title="AVISAR PELO WINDOWS">
        <Note>A notificação mostra só o tipo do aviso, nunca o texto. O resto espera e sai num resumo quando o senhor sai do modo.
          Com o jogo em tela cheia, o Windows pode guardar a notificação sem mostrar; aí ela entra no resumo.</Note>
        {AVISOS.map(([cat, label]) => (
          <Toggle key={cat} label={label} checked={st.avisar.includes(cat)} onChange={() => save({ avisar: trocar(st.avisar, cat) })} />
        ))}
      </Section>

      <Section title="JANELAS NO SEGUNDO MONITOR">
        <Linhas label="Sites (um por linha)" value={st.guias} placeholder="youtube.com" onSave={(guias) => save({ guias })} />
        <SelectRow label="Spotify" value={st.spotify} onChange={(v) => save({ spotify: v })}
          options={[["aberto", "Só aberto"], ["tocando", "Aberto e tocando"], ["nao", "Não abrir"]]} />
        <Linhas label="Aplicativos (um por linha)" value={st.apps} placeholder="Discord" onSave={(apps) => save({ apps })} />
        <SelectRow label="Monitor" value={String(st.monitor)} onChange={(v) => save({ monitor: Number(v) })}
          options={[["0", "Automático (o que não é o principal)"], ["1", "Monitor 1"], ["2", "Monitor 2"], ["3", "Monitor 3"]]} />
        <Note>O que já estiver aberto é aproveitado. O monitor principal fica livre e nenhum jogo é aberto.</Note>
      </Section>
    </div>
  );
}
