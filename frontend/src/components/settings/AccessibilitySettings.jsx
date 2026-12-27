import { useEffect, useState } from "react";
import { Note, Section, SelectRow, Toggle } from "./SettingsControls.jsx";
import { TELA_REMOTA, api } from "../../utils/api.js";
import { IS_JARVIS_APP } from "../../utils/device.js";
import { estadoDoApp, versaoInstalada } from "../../utils/appVersao.js";
import { ESCOLHAS, economiaTexto, salvarEscolha, useEconomiaInfo } from "../../utils/economia.js";
import EstadoDoPc from "../EstadoDoPc.jsx";
import { peekEnabled, setPeekEnabled } from "../../utils/chatPeek.js";

// V9.6.3 (mobile): a escolha é do celular, não do PC (cada aparelho tem a própria bateria e a própria rede)
function EconomiaSection() {
  const info = useEconomiaInfo();
  return (
    <Section title="BATERIA E DADOS DESTE CELULAR">
      <SelectRow label="MODO LEVE" value={info.escolha} onChange={salvarEscolha} options={ESCOLHAS} />
      <Note>{economiaTexto(info)}</Note>
    </Section>
  );
}

// V9.6.4: antes só o Android sabia qual versão estava instalada
function AppSection() {
  const [info, setInfo] = useState(undefined);
  const [nota, setNota] = useState("");
  useEffect(() => {
    api("/api/mobile/info", { timeout: 8000 }).then(setInfo).catch(() => setInfo(null));
    const ouvir = (e) => setNota(e.detail?.message || "");
    window.addEventListener("jarvis-app-update", ouvir);
    return () => window.removeEventListener("jarvis-app-update", ouvir);
  }, []);
  const { nova, texto } = estadoDoApp(versaoInstalada(navigator.userAgent), info);
  return (
    <Section title="APLICATIVO">
      <Note>{info === undefined ? "Conferindo a versão…" : texto}</Note>
      {nova && window.JarvisApp?.checkUpdate && (
        <button type="button" className="hj-atalho" onClick={() => { setNota("Procurando no PC…"); window.JarvisApp.checkUpdate(); }}>Atualizar o aplicativo</button>
      )}
      {nota && <p role="status" className="text-sm">{nota}</p>}
    </Section>
  );
}

// V4.5: Acessibilidade. Cada mudança é salva na hora e vale em todas as telas (inclusive no bloqueio).
export default function AccessibilitySettings({ prefs, onPatch }) {
  const [peek, setPeek] = useState(peekEnabled); // V9.6.2: vale para este aparelho (fica no navegador)
  return (
    <div className="space-y-3">
      <Section title="LEITURA">
        <SelectRow
          label="TAMANHO DO TEXTO"
          value={String(prefs.a11y_text_scale ?? 100)}
          onChange={(v) => onPatch({ a11y_text_scale: Number(v) })}
          options={[["100", "Normal"], ["115", "Grande (115%)"], ["130", "Maior (130%)"]]}
        />
        <Toggle
          label="ALTO CONTRASTE"
          hint="Painéis bem mais escuros, bordas brancas e nenhum texto apagado. A planta azul fica mais escura."
          checked={prefs.a11y_high_contrast}
          onChange={(v) => onPatch({ a11y_high_contrast: v })}
        />
        {/* V9.6.2: o balão "JARVIS · TRANSCRIÇÃO" saiu do Canal Ativo e vem desligado; quem precisa liga aqui */}
        <Toggle
          label="TRANSCRIÇÃO NA TELA"
          hint="Mostra num balão o que o senhor disse e a resposta enquanto o JARVIS fala. A conversa continua sempre no Canal Ativo. Vale para este aparelho."
          checked={peek}
          onChange={(v) => setPeek(setPeekEnabled(v))}
        />
      </Section>

      {TELA_REMOTA && <Section title="ESTADO DO PC"><EstadoDoPc /></Section>}
      {IS_JARVIS_APP && <AppSection />}
      {TELA_REMOTA && <EconomiaSection />}

      <Section title="MOVIMENTO">
        <Toggle
          label="REDUZIR MOVIMENTO"
          hint="Para de girar o orbe, o brilho da planta e as comemorações animadas. Vale mesmo se o Windows não estiver com essa opção."
          checked={prefs.a11y_reduce_motion}
          onChange={(v) => onPatch({ a11y_reduce_motion: v })}
        />
      </Section>

      <Section title="TECLADO E VOZ">
        <Note>
          Tudo abre pelo teclado: Tab passa pelos botões (com um contorno amarelo bem visível), Espaço libera o
          bloqueio e P liga/desliga o microfone. O estado do JARVIS sempre aparece também em texto, não só na cor.
          Para respostas só em texto, ligue o modo silencioso na aba Geral.
        </Note>
      </Section>
    </div>
  );
}
