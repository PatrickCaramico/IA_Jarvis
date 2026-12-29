import { useEffect, useState } from "react";
import { Note, Section, SelectRow, Toggle } from "./SettingsControls.jsx";
import TelaoPrevia from "./TelaoPrevia.jsx";

const OPCOES = [
  ["tudo", "Briefing e novidade importante"],
  ["briefing", "Só o briefing"],
  ["nunca", "Nunca"],
];
const LUGARES = [
  ["auto", "Automático"],
  ["cheia", "Tela cheia"],
  ["canto", "Sempre no canto"],
];

/** V9.6.8: o que aparece no monitor que não é o principal. */
export default function TelaoSettings({ prefs, onPatch, api }) {
  const [st, setSt] = useState(null);
  const escolha = prefs.telao || "tudo";
  useEffect(() => {
    let vivo = true;
    api("/api/telao/situacao").then((d) => vivo && setSt(d)).catch(() => vivo && setSt(null));
    return () => { vivo = false; };
  }, [api, escolha, prefs.telao_lugar]);
  return (
    <Section title="CARTÕES NA SEGUNDA TELA">
      <SelectRow label="O QUE VAI PARA LÁ" value={escolha} options={OPCOES} onChange={(v) => onPatch({ telao: v })} />
      {escolha !== "nunca" && <SelectRow label="TAMANHO DO BRIEFING" value={prefs.telao_lugar || "auto"} options={LUGARES} onChange={(v) => onPatch({ telao_lugar: v })} />}
      <Toggle label="ANIMAÇÃO" hint="Os cartões voam da central para a outra tela." checked={prefs.telao_animacao !== false}
        disabled={escolha === "nunca"} onChange={(on) => onPatch({ telao_animacao: on })} />
      {escolha !== "nunca" && <TelaoPrevia forma={st?.forma || (prefs.telao_lugar === "canto" ? "canto" : "cheia")} texto={Number(prefs.a11y_text_scale) || 100} />}
      <Note>
        {st && escolha !== "nunca" && (st.pode ? `Agora iriam para o monitor ${st.monitor}, à ${st.lado}. ` : `Agora ficariam na central: ${st.motivo}. `)}
        No automático, o papel de parede ocupa a tela toda; com um vídeo ou uma janela maximizada lá, os cartões ficam no canto. A novidade importante vai sempre no canto.
        {" "}A janela não pega o teclado e some sozinha. O fundo é o mesmo da central (Configurações › Geral › Fundo). Com jogo, gravação, reunião ou visita, nada vai para lá.
      </Note>
    </Section>
  );
}
