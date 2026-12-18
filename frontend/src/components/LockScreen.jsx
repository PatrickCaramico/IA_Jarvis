import { useEffect, useState } from "react";
import LockReactor from "./LockReactor.jsx";
import LockManage from "./LockManage.jsx";
import { lockSleeping } from "../utils/lockLook.js";
import { FaceScanStatus } from "./FaceScanOverlay.jsx";
import LockCards from "./LockCards.jsx";
import ProgressBar from "./ProgressBar.jsx";
import PinPad from "./PinPad.jsx";
import { soundManager } from "../utils/soundEffects.js";
import { CLAP_STATUS_TEXT } from "../hooks/useClapDetector.js";
import useNow from "../hooks/useNow.js";
import { APP_VERSION } from "../utils/version.js";
import FanLockPanel from "./FanLockPanel.jsx";
import MobileAppQr from "./MobileAppQr.jsx";
import LockOrbe, { FaceCircle } from "./LockOrbe.jsx";
import DeskLock from "./DeskLock.jsx";
import HoloAvatar from "./HoloAvatar.jsx";
import PowerOffButton from "./PowerOffButton.jsx";
import { ModoFaMini } from "./ModoFaClock.jsx";
import RuneRing from "./RuneRing.jsx";
import { BACKEND_ON_THIS_PC } from "../utils/api.js";

// Tela inicial biométrica do J.A.R.V.I.S.
// phase: "ready" | "scanning" | "verified" | "failed" | "pin"
// Dois layouts: clássico (padrão, igual ao anterior quando tudo está desligado) e Sentinela.

function ClapIndicator({ clap }) {
  if (!clap?.enabled || clap.status === "off") return null;
  const listening = clap.status === "listening";
  const bars = [0.15, 0.3, 0.5, 0.7, 0.9];
  const lvl = Math.min(1, (clap.level || 0) * 6);
  return (
    <div className={`ls-clap ${clap.pulse ? "is-pulse" : ""}`} key={clap.pulse} role="status" aria-live="polite">
      <span className="ls-clap-bars" aria-hidden="true">
        {bars.map((b) => <span key={b} className={listening && lvl >= b ? "on" : ""} />)}
      </span>
      <span>
        {clap.needsGesture ? "Clique uma vez na tela para ativar as palmas" : listening ? "OUVINDO PALMAS" : CLAP_STATUS_TEXT[clap.status] || ""}
      </span>
    </div>
  );
}

// V4.4: botão do Modo Torcedor no bloqueio (ao lado do carimbo). fan: { enabled, busy, onToggle }
function FanToggle({ fan }) {
  if (!fan?.onToggle) return null;
  const on = Boolean(fan.enabled);
  return (
    <button
      type="button"
      className={`bp-fan-btn ${on ? "is-on" : ""} ${fan.error ? "is-error" : ""}`}
      onClick={(e) => { e.stopPropagation(); e.currentTarget.blur(); fan.onToggle(); }}
      disabled={fan.busy}
      aria-pressed={on}
      title={on ? "Desligar o Modo Torcedor" : "Ligar o Modo Torcedor"}
    >
      <span className="bp-fan-ball" aria-hidden="true">⚽</span>
      <span className="bp-fan-txt">
        <b>MODO TORCEDOR</b>
        <small role={fan.error ? "alert" : undefined}>{fan.busy ? "..." : fan.error || (on ? "LIGADO" : "DESLIGADO")}</small>
      </span>
      <span className="bp-fan-dot" aria-hidden="true" />
    </button>
  );
}

// V5.9.1: botão de fundo no bloqueio. Cada toque passa para o próximo: Blueprint -> Universo -> Clássico.
const BG_LABEL = { blueprint: "BLUEPRINT", space: "UNIVERSO", classic: "CLÁSSICO" };
const BG_ICON = { blueprint: "▦", space: "✦", classic: "◐" };
function BgToggle({ bg }) {
  if (!bg?.onCycle) return null;
  const value = BG_LABEL[bg.value] ? bg.value : "blueprint";
  return (
    <button
      type="button"
      className={`bp-fan-btn bp-bg-btn is-${value}`}
      onClick={(e) => { e.stopPropagation(); e.currentTarget.blur(); bg.onCycle(); }}
      title="Trocar o fundo (Blueprint, Universo, Clássico)"
      aria-label={`Fundo: ${BG_LABEL[value]}. Tocar para trocar`}
    >
      <span className="bp-fan-ball bp-bg-icon" aria-hidden="true">{BG_ICON[value]}</span>
      <span className="bp-fan-txt">
        <b>FUNDO</b>
        <small>{BG_LABEL[value]}</small>
      </span>
    </button>
  );
}

// V6.5.8: botão ÁUDIO (microfone e saída de áudio), ao lado do FUNDO
function AudioToggle({ audio }) {
  if (!audio?.onOpen) return null;
  return (
    <button
      type="button"
      className="bp-fan-btn bp-audio-btn"
      onClick={(e) => { e.stopPropagation(); e.currentTarget.blur(); audio.onOpen(); }}
      title="Microfone e saída de áudio"
      aria-label="Áudio: microfone e saída de som"
    >
      <span className="bp-fan-ball bp-bg-icon" aria-hidden="true">🎧</span>
      <span className="bp-fan-txt">
        <b>ÁUDIO</b>
        <small>MIC · SAÍDA</small>
      </span>
    </button>
  );
}

// V4.4: carimbo de planta técnica (só aparece com o fundo blueprint; ver blueprint.css).
// O canto também leva o botão do Modo Torcedor e (V5.9.1) o do fundo, que aparecem em todos os fundos.
export function BlueprintStamp({ sheet = "BLOQUEIO", fan = null, bg = null, audio = null }) {
  return (
    <div className="bp-corner">
      <AudioToggle audio={audio} />
      <BgToggle bg={bg} />
      <FanToggle fan={fan} />
      <div className="bp-stamp" aria-hidden="true">
        <span className="bp-stamp-title">J.A.R.V.I.S.</span>
        <span>FOLHA · {sheet}</span>
        <span>REV. v{APP_VERSION}</span>
      </div>
    </div>
  );
}

function useClock(active) {
  return useNow(active); // relógio central (hooks/useNow.js)
}

// V9.5.0: economia de madrugada (utils/lockLook.js: lockSleeping). Marca html.lock-sleep: a tela escurece e as
// animações param; qualquer tecla, toque ou movimento acorda na hora.
function useLockSleep(phase, listening) {
  useEffect(() => {
    let last = Date.now();
    const root = document.documentElement;
    const wake = () => {
      last = Date.now();
      if (root.classList.contains("lock-sleep")) root.classList.remove("lock-sleep");
    };
    const check = () => {
      const on = lockSleeping({ hour: new Date().getHours(), idleMs: Date.now() - last, phase, listening });
      root.classList.toggle("lock-sleep", on);
    };
    const events = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"];
    events.forEach((ev) => window.addEventListener(ev, wake, { passive: true }));
    const t = setInterval(check, 30_000);
    return () => {
      clearInterval(t);
      events.forEach((ev) => window.removeEventListener(ev, wake));
      root.classList.remove("lock-sleep");
    };
  }, [phase, listening]);
}

export default function LockScreen({
  photoUrl,
  phase,
  name,
  message,
  jarvisState,
  onContinue,
  onChangePhoto,
  liveScan = null,
  clap = null,
  cards = null,
  hasPin = false,
  failCount = 0,
  onUsePin,
  pin = null,
  guestEnabled = false,
  onGuest,
  sentinel = null,
  mic = null, // V4.2.2: { muted, onToggle } — microfone da tela de bloqueio (escuta e palmas)
  introSound = "default",
  silent = false,
  fanToggle = null, // V4.4: { enabled, busy, onToggle } — botão do Modo Torcedor ao lado do carimbo
  bgToggle = null, // V5.9.1: { value, onCycle } — botão de fundo ao lado do Modo Torcedor
  audioToggle = null, // V6.5.8: { onOpen } — botão ÁUDIO (microfone e saída) ao lado do fundo
  onBiometric = null, // V6.0: no app com a digital ativada, "ENTRAR COM A DIGITAL"
  onNewProfile = null, // V4.5: "＋ NOVA PESSOA" (perfil próprio: rosto, PIN e preferências)
  onUpdate = null, // botão ATUALIZAR: no PC baixa a versão nova e reinicia; no app, atualiza o app (V5.7.1)
  updateCount = 0, // V6.7.2: versões novas esperando (bolinha com o número no botão)
  updateNote = "", // V5.7.1: resposta do ATUALIZAR APP ("O app já está na versão mais nova…")
  updateProgress = null, // V6.1: 0–100 enquanto o app baixa a versão nova
  phoneApp = false, // V4.5: dentro do app do celular (o rosto usaria a webcam do PC: entra pelo PIN)
  deskOn = false, // V8.0.1: o Modo Desk abre ao entrar?
  phrase = "", // V9.6.2: frase de boas-vindas escolhida em Configurações › Bloqueio › APARÊNCIA
  modoFa = null, // V9.6.2: Modo Fã (contagem da missão)
  lockStyle = "classico", // V7.12: "orbe" (igual ao vídeo: orbe de linhas, estado em cima, cartões numa faixa) | "classico"
  onLockStyle = null,
  deskLock = false, // V8.8.0 (ideia 11): Modo Desk ligado: o bloqueio com o robô JARVIS interagindo
  onDeskLock = null, // (on) => liga/desliga esse bloqueio
  avatarUrl = null, // V9.4: avatar holográfico (feito da foto do rosto) no centro, no lugar do reator/orbe
  freshCards = [], // V9.4: widgets recém-fixados por voz (entram com animação)
  lockKeyOn = false, // V9.4: tecla de acesso ligada: a câmera só começa depois da tecla certa
  keyShake = 0, // V9.4: muda a cada tecla errada (o aviso treme)
}) {
  const scanning = phase === "scanning";
  const orbState = scanning ? "processing" : phase === "ready" || phase === "pin" ? "idle" : jarvisState;
  const tone = phase === "verified" ? "ok" : phase === "failed" ? "fail" : "default";
  const liveFrame = scanning && liveScan?.frame ? liveScan : null;
  // V7.13.1: a verificação nova (rosto no círculo com máscara de pontos e progresso) vale nos dois estilos
  const lastFrame = liveFrame || (phase === "verified" && liveScan?.frame ? liveScan : null); // o rosto que foi confirmado
  const newCheck = Boolean(lastFrame) || scanning || (phase === "verified" && Boolean(photoUrl));
  const sentinelOn = Boolean(sentinel?.enabled);
  const now = useClock(sentinelOn && sentinel?.showClock);
  useLockSleep(phase, sentinelOn && (sentinel?.state === "awake" || sentinel?.state === "listening"));
  // V9.4: avatar holográfico (se a imagem não vier, volta para o reator/orbe)
  const [avatarBroken, setAvatarBroken] = useState(false);
  useEffect(() => setAvatarBroken(false), [avatarUrl]);
  const avatarOn = Boolean(avatarUrl) && !avatarBroken && !phoneApp;
  const avatarNode = avatarOn ? (
    <HoloAvatar src={avatarUrl} phase={phase} state={jarvisState} onMissing={() => setAvatarBroken(true)} />
  ) : null;
  // V9.4: com a tecla de acesso, espaço/clique não começam a verificação: o aviso diz o que fazer (sem dizer a tecla)
  const keyGate = lockKeyOn && !phoneApp && (phase === "ready" || phase === "failed");
  const keyHint = "Aperte a tecla de acesso e olhe para a câmera";
  const keyBadge = keyGate ? (
    <span key={`k${keyShake}`} className={`ls-key-lock${keyShake ? " is-shake" : ""}`} role="status">⌨ TECLA DE ACESSO</span>
  ) : null;

  useEffect(() => {
    if (silent) return;
    if (phase === "verified") {
      if (introSound === "off") return;
      if (introSound === "custom") {
        // Som do usuário em frontend/public/sounds/intro.mp3 (cai no padrão se não existir)
        const audio = new Audio(`${import.meta.env.BASE_URL}sounds/intro.mp3`);
        audio.play().catch(() => soundManager.playSuccess());
      } else {
        soundManager.playSuccess();
      }
    } else if (phase === "failed") {
      soundManager.playAlert();
    }
  }, [phase, introSound, silent]);

  const handleBtnClick = () => {
    soundManager.playClick();
    onContinue();
  };

  const clapHint = clap?.enabled && clap.status === "listening";
  const showPinButton = hasPin && phase === "failed";
  // V4.4: no Modo Torcedor o painel do jogo ocupa a coluna da esquerda e substitui o cartão "próximo jogo"
  const fanPanel = Boolean(cards?.fanModeEnabled && cards?.api);
  const cardsList = (cards?.list || []).filter((c) => !(fanPanel && c === "fan_match"));

  // ---------------------------------------------------------------- PIN
  const pinBlock = phase === "pin" && pin ? (
    <PinPad onSubmit={pin.onSubmit} onCancel={pin.onCancel} busy={pin.busy} message={pin.message} lockedUntil={pin.lockedUntil}
      onForgot={pin.onForgot} title={pin.title} />
  ) : null;

  const phoneEntry = phoneApp && (phase === "ready" || phase === "failed");
  const phoneHint = hasPin
    ? (onBiometric ? "Encoste o dedo ou use o PIN" : "Toque em ENTRAR COM PIN")
    : "Para entrar pelo celular, crie um PIN no PC (Configurações › Bloqueio)";
  const phonePinButton = phoneEntry && hasPin ? (
    <>
      {/* V6.0: digital ativada no app: botão principal; o PIN continua como alternativa */}
      {onBiometric && (
        <button type="button" onClick={(e) => { e.stopPropagation(); onBiometric(); }} className="ls-chip is-strong ls-phone-pin">👆 ENTRAR COM A DIGITAL</button>
      )}
      <button type="button" onClick={handleBtnClick} className={`ls-chip ${onBiometric ? "" : "is-strong "}ls-phone-pin`}>🔑 ENTRAR COM PIN</button>
    </>
  ) : null;

  // V7.12: troca entre o estilo ORBE (vídeo) e o clássico
  const styleToggle = onLockStyle ? (
    <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onLockStyle(lockStyle === "orbe" ? "classico" : "orbe"); }}>
      ◐ ESTILO: {lockStyle === "orbe" ? "ORBE" : "CLÁSSICO"}
    </button>
  ) : null;
  // Verificação rápida falhou: pode ser alguém novo. O convite para criar perfil fica em destaque.
  const unknownFace = Boolean(onNewProfile) && phase === "failed" && !phoneApp;
  const secondaryActions = (
    <>
    {unknownFace && (
      <p className="ls-hint ls-new-hint" role="status">
        Não reconheci você. Se é a sua primeira vez aqui, crie o seu perfil; se já tem perfil, tente de novo com o rosto de frente para a câmera ou use o PIN.
      </p>
    )}
    <div className="ls-secondary">
      {showPinButton && !phoneApp && (
        <button type="button" className={`ls-chip ${failCount >= 2 ? "is-strong" : ""}`} onClick={onUsePin}>
          ⌨ USAR PIN
        </button>
      )}
      {guestEnabled && phase !== "scanning" && phase !== "verified" && (
        <button type="button" className="ls-chip" onClick={onGuest}>👤 MODO VISITANTE</button>
      )}
      {onNewProfile && (phase === "ready" || phase === "failed") && (
        <button type="button" className={`ls-chip ${unknownFace ? "is-strong" : ""}`} onClick={(e) => { e.stopPropagation(); onNewProfile(); }}
          title="Criar o perfil de uma pessoa nova neste PC">
          {unknownFace ? "＋ SOU NOVO: CRIAR PERFIL" : "＋ NOVA PESSOA"}
        </button>
      )}
      {onUpdate && (phase === "ready" || phase === "failed") && (
        <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onUpdate(); }}
          title={phoneApp ? "Procurar e instalar a versão nova do app" : "Baixar a versão mais nova do JARVIS e reiniciar"}>
          {phoneApp ? "⟳ ATUALIZAR APP" : "⟳ ATUALIZAR"}
          {!phoneApp && updateCount > 0 && (
            <span className="upd-badge" aria-label={`${updateCount} ${updateCount === 1 ? "atualização disponível" : "atualizações disponíveis"}`}>{updateCount}</span>
          )}
        </button>
      )}
      {(phase === "ready" || phase === "failed") && (
        <>
          {/* V8.0.1: liga o Modo Desk e já começa a entrada (antes só ligava e nada mudava na tela) */}
          <button type="button" className={`ls-chip${deskOn ? " is-strong" : ""}`} aria-pressed={deskOn}
            onClick={(e) => {
              e.stopPropagation();
              const next = !deskOn;
              window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: next }));
              if (next && !phoneApp) handleBtnClick();
            }}
            title={deskOn ? "Desligar: entrar na central clássica" : "Entrar no Modo Desk (o JARVIS como app de assistente)"}>
            {deskOn ? "🖥 MODO DESK: LIGADO" : "🖥 ENTRAR NO MODO DESK"}
          </button>
          {onDeskLock && !deskLock && ( /* V8.10.0: volta para o bloqueio com o robô; V8.16: some dentro dele */
            <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onDeskLock(true); }}>🤖 BLOQUEIO COM O ROBÔ</button>
          )}
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("jarvis-desktop-download")); }}
            title="App do JARVIS para Windows (com a ilha no topo)">⬇ APP WINDOWS</button>
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("jarvis-open-branding")); }}
            title="Identidade visual do JARVIS">📘 BRANDING</button>
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("jarvis-open-optimizer")); }}
            title="Medir e deixar o JARVIS mais rápido neste aparelho">⚡ OTIMIZAR</button>
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("jarvis-open-notes")); }}
            title="O que mudou em cada versão">📝 NOTAS</button>
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); window.dispatchEvent(new CustomEvent("jarvis-open-diagnostic")); }}
            title="Testar IA, voz, internet, microfone e câmera">🩺 DIAGNÓSTICO</button>
        </>
      )}
      {lockStyle !== "orbe" && styleToggle}
      {updateProgress != null && (
        <div className="ls-update-progress"><ProgressBar pct={updateProgress} label="Atualizando o app" /></div>
      )}
      {updateNote && <p className="ls-update-note" role="status">{updateNote}</p>}
    </div>
    </>
  );

  // V9.5.0: Clássico e Sentinela: só o essencial fica à vista (PIN, criar perfil quando o rosto é novo, progresso
  // da atualização do app); o resto vai para o ⚙ GERENCIAR (LockManage), junto com o estilo e o "alterar foto".
  const ready = phase === "ready" || phase === "failed";
  const essentialActions = (
    <>
      {unknownFace && (
        <p className="ls-hint ls-new-hint" role="status">
          Não reconheci você. Se é a sua primeira vez aqui, crie o seu perfil; se já tem perfil, tente de novo com o rosto de frente para a câmera ou use o PIN.
        </p>
      )}
      {(showPinButton && !phoneApp) || unknownFace ? (
        <div className="ls-secondary lk-essential">
          {showPinButton && !phoneApp && (
            <button type="button" className={`ls-chip ${failCount >= 2 ? "is-strong" : ""}`} onClick={onUsePin}>⌨ USAR PIN</button>
          )}
          {unknownFace && (
            <button type="button" className="ls-chip is-strong" onClick={(e) => { e.stopPropagation(); onNewProfile(); }}>＋ SOU NOVO: CRIAR PERFIL</button>
          )}
        </div>
      ) : null}
      {updateProgress != null && (
        <div className="ls-update-progress"><ProgressBar pct={updateProgress} label="Atualizando o app" /></div>
      )}
      {updateNote && <p className="ls-update-note" role="status">{updateNote}</p>}
    </>
  );
  const manageMenu = (
    <LockManage updateCount={phoneApp ? 0 : updateCount}>
      <div className="ls-secondary lm-grid">
        {guestEnabled && phase !== "scanning" && phase !== "verified" && (
          <button type="button" className="ls-chip" onClick={onGuest}>👤 MODO VISITANTE</button>
        )}
        {onNewProfile && ready && !unknownFace && (
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onNewProfile(); }} title="Criar o perfil de uma pessoa nova neste PC">＋ NOVA PESSOA</button>
        )}
        {onUpdate && ready && (
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onUpdate(); }}
            title={phoneApp ? "Procurar e instalar a versão nova do app" : "Baixar a versão mais nova do JARVIS e reiniciar"}>
            {phoneApp ? "⟳ ATUALIZAR APP" : "⟳ ATUALIZAR"}
            {!phoneApp && updateCount > 0 && <span className="upd-badge">{updateCount}</span>}
          </button>
        )}
        {ready && (
          <>
            <button type="button" className={`ls-chip${deskOn ? " is-strong" : ""}`} aria-pressed={deskOn}
              onClick={(e) => {
                e.stopPropagation();
                const next = !deskOn;
                window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: next }));
                if (next && !phoneApp) handleBtnClick();
              }}
              title={deskOn ? "Desligar: entrar na central clássica" : "Entrar no Modo Desk (o JARVIS como app de assistente)"}>
              {deskOn ? "🖥 MODO DESK: LIGADO" : "🖥 MODO DESK"}
            </button>
            {onDeskLock && !deskLock && (
              <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onDeskLock(true); }}>🤖 BLOQUEIO COM O ROBÔ</button>
            )}
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-desktop-download"))}>⬇ APP WINDOWS</button>
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-branding"))}>📘 BRANDING</button>
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-optimizer"))}>⚡ OTIMIZAR</button>
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-notes"))}>📝 NOTAS</button>
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-diagnostic"))}>🩺 DIAGNÓSTICO</button>
            <button type="button" className="ls-chip" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-reactor"))} title="Forma e cor do reator (vale também aqui no bloqueio)">🎨 REATOR</button>
          </>
        )}
        {styleToggle}
        {!phoneApp && onChangePhoto && (
          <button type="button" className="ls-chip" onClick={(e) => { e.stopPropagation(); onChangePhoto(); }}>📷 ALTERAR FOTO DO ROSTO</button>
        )}
        {/* V9.6.2: desligar o JARVIS inteiro (só no PC: a rota recusa outros aparelhos) */}
        {!phoneApp && BACKEND_ON_THIS_PC && <PowerOffButton />}
      </div>
    </LockManage>
  );

  // ---------------------------------------------------------------- V8.8.0: bloqueio do Modo Desk (ideia 11)
  // Só a aparência muda: o desbloqueio (rosto ou PIN) é o mesmo das outras telas.
  // V8.8.1: também no celular (lá não tem a câmera do PC: entra pela digital ou pelo PIN, como no bloqueio do app).
  if (deskLock) {
    const autoEntering = Boolean(clap?.autoEntering || sentinel?.autoEntering);
    // V8.16: as mesmas funções do bloqueio clássico (estilo Orbe): Sentinela ouvindo, legenda, microfone, palmas,
    // cartões, painel do Torcedor e o GERENCIAR com os atalhos. Só a aparência é a do robô.
    const st = sentinel?.state || "sleeping";
    const listening = sentinelOn ? st === "awake" || st === "listening" : false;
    const wake = sentinel?.wakeLabel || "Jarvis";
    const deskHint = phoneEntry
      ? (phase === "failed" && message ? message : phoneHint)
      : phase === "verified"
        ? (autoEntering ? "Abrindo a central…" : "Aperte espaço ou toque em ENTRAR")
        : phase === "pin"
          ? "Digite o PIN"
          : keyGate
            ? keyHint
            : sentinelOn && sentinel.micStatus === "listening" && !sentinel.muted
            ? `Diga "abrir central" ou "${wake}, …"`
            : clapHint ? "Aperte espaço, toque no botão ou bata palmas 2x" : "Aperte espaço ou toque no botão para entrar";
    const failedActions = phase === "failed" && !phoneApp ? (
      <div className="lo-quick">
        {showPinButton && <button type="button" className={`ls-chip ${failCount >= 2 ? "is-strong" : ""}`} onClick={onUsePin}>⌨ USAR PIN</button>}
        {unknownFace && <button type="button" className="ls-chip is-strong" onClick={(e) => { e.stopPropagation(); onNewProfile(); }}>＋ SOU NOVO: CRIAR PERFIL</button>}
      </div>
    ) : null;
    return (
      <DeskLock
        api={cards?.api}
        phase={phase}
        name={name}
        message={message}
        photoUrl={photoUrl}
        scan={lastFrame}
        pinBlock={pinBlock}
        mainLabel={phase === "verified" ? "ENTRAR" : phase === "failed" ? "TENTAR DE NOVO" : "DESBLOQUEAR COM O ROSTO"}
        onMain={handleBtnClick}
        mainVisible={!(phase === "verified" && autoEntering) && !phoneEntry && !keyGate}
        failedActions={keyBadge ? <>{keyBadge}{failedActions}</> : failedActions}
        phoneButtons={phonePinButton}
        hint={phoneEntry ? (phase === "failed" && message ? message : phoneHint) : ""}
        stateHint={deskHint}
        phone={phoneApp}
        jarvisState={jarvisState}
        listening={listening}
        caption={sentinelOn && phase !== "scanning" ? sentinel.interim || sentinel.caption || "" : ""}
        fanPanelNode={fanPanel && phase !== "scanning" && phase !== "pin" ? <FanLockPanel api={cards.api} refreshKey={cards.fanRefresh} /> : null}
        mic={mic || (sentinelOn && !phoneApp ? { muted: sentinel.muted, onToggle: () => sentinel.onToggleMute?.() } : null)}
        clapNode={<ClapIndicator clap={clap} />}
        clapPulse={clap?.pulse || 0}
        stampNode={<BlueprintStamp sheet={sentinelOn ? "SENTINELA" : "BLOQUEIO"} fan={fanToggle} bg={bgToggle} audio={audioToggle} />}
        hubActions={secondaryActions}
        styleToggle={styleToggle}
        onChangePhoto={onChangePhoto}
        onClassic={onDeskLock ? () => onDeskLock(false) : null}
        onUpdate={onUpdate}
        updateCount={updateCount}
        updateNote={updateNote}
        updateProgress={updateProgress}
      />
    );
  }

  // ---------------------------------------------------------------- V7.12: estilo ORBE (padrão)
  if (lockStyle === "orbe") {
    const st = sentinel?.state || "sleeping";
    const listening = sentinelOn ? st === "awake" || st === "listening" : false;
    const wake = sentinel?.wakeLabel || "Jarvis";
    const autoEntering = Boolean(clap?.autoEntering || sentinel?.autoEntering);
    const orbeHint = phoneEntry
      ? (phase === "failed" && message ? message : phoneHint)
      : phase === "scanning"
        ? "Olhe para a câmera"
        : phase === "verified"
          ? (autoEntering ? "Abrindo a central…" : "Toque no orbe para entrar")
          : phase === "failed"
            ? "Toque para tentar de novo"
            : phase === "pin"
              ? "Digite o PIN"
              : keyGate
                ? keyHint
                : sentinelOn && sentinel.micStatus === "listening" && !sentinel.muted
                  ? `Diga "abrir central" ou "${wake}, …"`
                  : clapHint ? "Toque, aperte espaço ou bata palmas 2x" : "Toque no orbe ou aperte espaço";
    const failedActions = phase === "failed" && !phoneApp ? (
      <div className="lo-quick">
        {showPinButton && <button type="button" className={`ls-chip ${failCount >= 2 ? "is-strong" : ""}`} onClick={onUsePin}>⌨ USAR PIN</button>}
        {unknownFace && <button type="button" className="ls-chip is-strong" onClick={(e) => { e.stopPropagation(); onNewProfile(); }}>＋ SOU NOVO: CRIAR PERFIL</button>}
      </div>
    ) : null;
    return (
      <LockOrbe
        phase={phase}
        name={name}
        photoUrl={photoUrl}
        message={phase === "failed" ? message : ""}
        jarvisState={sentinelOn && (st === "awake" || st === "listening") && jarvisState !== "speaking" ? "idle" : jarvisState}
        hint={orbeHint}
        caption={sentinelOn && phase !== "scanning" ? sentinel.interim || sentinel.caption || "" : ""}
        listening={listening}
        liveScan={liveFrame}
        meCard={phase === "verified" ? liveScan?.me || null : null}
        pinBlock={pinBlock}
        mainLabel={phase === "verified" ? "Entrar" : phase === "failed" ? "Tentar novamente" : "Ativar e entrar"}
        onMain={handleBtnClick}
        mainVisible={!(phase === "verified" && autoEntering) && !phoneEntry && !keyGate}
        phoneButtons={phonePinButton}
        failedActions={keyBadge ? <>{keyBadge}{failedActions}</> : failedActions}
        hubActions={secondaryActions}
        avatarNode={avatarNode}
        freshCards={freshCards}
        keyGate={keyGate}
        cards={cards}
        cardsList={sentinelOn && sentinel.showClock ? cardsList.filter((c) => c !== "clock") : cardsList}
        fanPanelNode={fanPanel && phase !== "scanning" && phase !== "pin" ? <FanLockPanel api={cards.api} refreshKey={cards.fanRefresh} /> : null}
        mic={mic || (sentinelOn && !phoneApp ? { muted: sentinel.muted, onToggle: () => sentinel.onToggleMute?.() } : null)}
        clapNode={<ClapIndicator clap={clap} />}
        stampNode={<BlueprintStamp sheet={sentinelOn ? "SENTINELA" : "BLOQUEIO"} fan={fanToggle} bg={bgToggle} audio={audioToggle} />}
        phoneApp={phoneApp}
        onChangePhoto={onChangePhoto}
        styleToggle={styleToggle}
      />
    );
  }

  // ---------------------------------------------------------------- Sentinela
  if (sentinelOn) {
    const st = sentinel.state || "sleeping";
    const hour = now.getHours();
    const night = sentinel.nightDim && (hour >= 22 || hour < 7);
    const title = phase === "scanning"
      ? "ESCANEANDO BIOMETRIA FACIAL"
      : phase === "verified"
        ? `ACESSO AUTORIZADO${name ? `, ${name.toUpperCase()}` : ""}`
        : phase === "failed"
          ? "ACESSO NEGADO"
          : phase === "pin"
            ? "LIBERAÇÃO POR PIN"
            : st === "unlock"
              ? "CENTRAL BLOQUEADA · ESCANEAMENTO NECESSÁRIO"
              : st === "awake" || st === "listening"
                ? "ESTOU OUVINDO"
                : "MODO BLOQUEIO";
    const wake = sentinel.wakeLabel || "Jarvis";
    const caption = sentinel.caption || "";
    const sub = phoneEntry
      ? (phase === "failed" && message ? message : phoneHint)
      : phase === "verified"
      ? (sentinel.autoEntering ? "Abrindo a central..." : phoneApp ? "Toque em ENTRAR" : "Pressione espaço para entrar")
      : phase === "failed"
        ? (message || "Rosto não reconhecido.")
        : sentinel.micStatus === "listening"
          ? `Diga "abrir central" ou "${wake}, …"`
          : sentinel.micStatus === "blocked"
            ? "Microfone bloqueado: libere no cadeado do navegador"
            : sentinel.micStatus === "insecure"
              ? "Escuta indisponível nesta conexão (use localhost)"
              : sentinel.muted
                ? "Escuta silenciada"
                : "Clique ou pressione espaço para armar a sentinela";
    const orbSentinelState = scanning ? "processing" : st === "awake" || st === "listening" || jarvisState === "speaking" ? "speaking" : orbState;

    return (
      <div role="main" tabIndex={0} className={`ls-container ls-sentinel snt-${st} ${night ? "is-night" : ""}`}>
        <div className="ls-bracket ls-bracket-tl" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-tr" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-bl" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-br" aria-hidden="true" />

        {fanPanel && phase !== "scanning" && phase !== "pin" && (
          <FanLockPanel api={cards.api} refreshKey={cards.fanRefresh} />
        )}
        {sentinel.showClock && (
          <div className="snt-clock-wrap">
            <div className="snt-clock">{now.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</div>
            <div className="snt-date">{now.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" })}</div>
          </div>
        )}
        {phrase && <p className="lk-phrase">{phrase}</p>}
        <ModoFaMini st={modoFa} />

        {pinBlock || (
          <div className={`ls-orb-wrapper snt-orb ${clap?.pulse ? "is-clap-pulse" : ""}`} key={`orb-${clap?.pulse || 0}`}>
            <div className={`ls-hud-ring${scanning ? " is-scanning" : ""}`} />
            <RuneRing active={Boolean(modoFa?.ativo) && !modoFa?.assistido} /* V9.6.2: selo de runas do tema Doomsday */ />
            <div className={newCheck ? "ls-reactor-hidden" : undefined}>
              {avatarNode || <LockReactor state={orbSentinelState} phase={phase} listening={st === "awake" || st === "listening"} photoUrl={newCheck ? null : photoUrl} tone={tone} className="snt-hud" />}
            </div>
            {newCheck && <div className="ls-face-over"><FaceCircle scan={lastFrame} phase={phase} photoUrl={photoUrl} /></div>}
          </div>
        )}

        <div className="ls-status-box">
          <div className={`ls-title snt-title ${phase === "failed" ? "is-failed" : phase === "verified" ? "is-verified" : st === "unlock" ? "is-amber" : ""}`}>
            {title}
          </div>
          <div className="ls-hint">{sub}</div>
          {(caption || sentinel.interim) && phase !== "scanning" && (
            <div className="snt-caption" aria-live="polite">{sentinel.interim || caption}</div>
          )}
          {scanning && <FaceScanStatus scan={liveScan} />}
        </div>

        {phase === "verified" && !sentinel.autoEntering && (
          <button type="button" onClick={handleBtnClick} className="ls-chip is-strong">ENTRAR <span className="ls-key-badge">ESPAÇO</span></button>
        )}
        {phase === "failed" && !phoneApp && !keyGate && (
          <button type="button" onClick={handleBtnClick} className="ls-chip">TENTAR NOVAMENTE <span className="ls-key-badge">ESPAÇO</span></button>
        )}
        {keyBadge}
        {phonePinButton}
        {phase !== "pin" && essentialActions}

        {phase !== "scanning" && phase !== "pin" && (
          <LockCards api={cards?.api} cards={sentinel.showClock ? cardsList.filter((c) => c !== "clock") : cardsList}
            fanModeEnabled={cards?.fanModeEnabled} allRight={fanPanel} fresh={freshCards} />
        )}

        {/* V9.5.0: barra única embaixo: microfone, palmas, "espaço = liberar" e o ⚙ GERENCIAR (o "alterar foto" foi para ele) */}
        {!phoneApp && (
          <div className="snt-footer lk-dock">
            <button
              type="button"
              className={`snt-mic ${sentinel.micStatus === "listening" && !sentinel.muted ? "on" : ""}`}
              onClick={(e) => { e.stopPropagation(); sentinel.onToggleMute?.(); }}
              title={sentinel.muted ? "Reativar a escuta" : "Silenciar a escuta (privacidade)"}
            >
              <span className="dot" /> {sentinel.muted ? "MIC SILENCIADO" : sentinel.micStatus === "listening" ? "MIC ATIVO" : "MIC INATIVO"}
              <span className="ls-key-badge">P</span>
            </button>
            <ClapIndicator clap={clap} />
            {phase === "ready" && !keyGate && <span className="snt-key">ESPAÇO = LIBERAR</span>}
            {phase !== "scanning" && phase !== "pin" && manageMenu}
          </div>
        )}
        {phoneApp && phase !== "scanning" && phase !== "pin" && <div className="lk-dock">{manageMenu}</div>}
        {phase !== "scanning" && phase !== "pin" ? <BlueprintStamp sheet="SENTINELA" fan={fanToggle} bg={bgToggle} audio={audioToggle} /> : <BlueprintStamp sheet="SENTINELA" />}
        {/* V4.5: QR pequeno para baixar o app Android (só no modo rede) */}
        {cards?.api && phase !== "scanning" && phase !== "pin" && !phoneApp && <MobileAppQr api={cards.api} />}
      </div>
    );
  }

  // ---------------------------------------------------------------- Clássico
  const title =
    phase === "ready"
      ? "JARVIS EM ESPERA"
      : phase === "scanning"
      ? "ESCANEANDO BIOMETRIA FACIAL"
      : phase === "verified"
      ? `ACESSO AUTORIZADO${name ? `, ${name.toUpperCase()}` : ""}`
      : phase === "pin"
      ? "LIBERAÇÃO POR PIN"
      : message ? message.toUpperCase() : "ACESSO NÃO RECONHECIDO";

  const hint = phoneEntry
    ? (phase === "failed" && message ? message : phoneHint)
    : keyGate
      ? keyHint
    : phase === "ready"
      ? clapHint ? "Pressione espaço, clique ou bata palmas 2x para ativar" : "Pressione a barra de espaço ou clique para ativar"
      : phase === "verified"
      ? (clap?.autoEntering ? "Entrando na central de comando..." : "Pressione espaço para entrar na central de comando")
      : phase === "failed"
      ? clapHint ? "Pressione espaço ou bata palmas 2x para tentar de novo" : "Pressione espaço para tentar novo escaneamento"
      : phase === "pin"
      ? "Digite o PIN no teclado ou na tela"
      : "Centralize seu rosto na câmera do sensor";

  return (
    <div
      role="main"
      tabIndex={0}
      className="ls-container"
    >
      {/* Cantos Táticos do HUD */}
      <div className="ls-bracket ls-bracket-tl" aria-hidden="true" />
      <div className="ls-bracket ls-bracket-tr" aria-hidden="true" />
      <div className="ls-bracket ls-bracket-bl" aria-hidden="true" />
      <div className="ls-bracket ls-bracket-br" aria-hidden="true" />

      {/* Marca / Header */}
      <header className="ls-header">
        <div className="ls-status-pill">
          <span className="ls-dot" />
          <span>SISTEMA DE SEGURANÇA · JARVIS v{APP_VERSION}</span>
        </div>
        <h1 className="ls-brand">J.A.R.V.I.S.</h1>
        <p className="ls-subbrand">NEURAL INTERFACE & TACTICAL WORKSPACE</p>
        {phrase && <p className="lk-phrase">{phrase}</p>}
        <ModoFaMini st={modoFa} />
      </header>

      {fanPanel && phase !== "scanning" && phase !== "pin" && (
        <FanLockPanel api={cards.api} refreshKey={cards.fanRefresh} />
      )}

      {/* Orbe Arc Reactor Central com HUD de mira (ou o teclado do PIN) */}
      {pinBlock || (
        <div className={`ls-orb-wrapper ${clap?.pulse ? "is-clap-pulse" : ""}`} key={`orb-${clap?.pulse || 0}`}>
          <div className={`ls-hud-ring${scanning ? " is-scanning" : ""}`} />
          <RuneRing active={Boolean(modoFa?.ativo) && !modoFa?.assistido} /* V9.6.2: selo de runas do tema Doomsday */ />
          <div className={newCheck ? "ls-reactor-hidden" : undefined}>
            {avatarNode || <LockReactor state={orbState} phase={phase} photoUrl={newCheck ? null : photoUrl} tone={tone} />}
          </div>
          {newCheck && <div className="ls-face-over"><FaceCircle scan={lastFrame} phase={phase} photoUrl={photoUrl} /></div>}
        </div>
      )}

      {/* Status & Legendas */}
      <div className="ls-status-box">
        <div className={`ls-title ${phase === "failed" ? "is-failed" : phase === "verified" ? "is-verified" : ""}`}>
          {title}
        </div>
        <div className="ls-hint">
          <span>{hint}</span>
        </div>
        {scanning && <FaceScanStatus scan={liveScan} />}
      </div>

      {/* Ações / Botão Principal */}
      {phase !== "scanning" && phase !== "pin" && !(phase === "verified" && clap?.autoEntering) && (
        <div className="ls-actions">
          {keyBadge}
          {!keyGate && <button
            type="button"
            onClick={handleBtnClick}
            className="ls-btn-main"
          >
            <span className="ls-btn-glow" />
            <span className="ls-btn-text">
              {phoneEntry ? (hasPin ? "🔑 ENTRAR COM PIN" : "CRIE UM PIN NO PC")
                : phase === "verified" ? "ENTRAR E FALAR" : phase === "failed" ? "TENTAR NOVAMENTE" : "ATIVAR VOZ E ENTRAR"}
            </span>
            {!phoneApp && <span className="ls-key-badge">ESPAÇO</span>}
          </button>}

          {essentialActions}
        </div>
      )}

      {phase !== "scanning" && phase !== "pin" && (
        <LockCards api={cards?.api} cards={cardsList} fanModeEnabled={cards?.fanModeEnabled} allRight={fanPanel} fresh={freshCards} />
      )}

      <ClapIndicator clap={clap} />
      {/* V9.5.0: os atalhos (antes 10 botões embaixo do reator) ficam no ⚙ GERENCIAR */}
      {(mic || (phase !== "scanning" && phase !== "pin")) && (
        <div className="lk-dock lk-dock-classic">
          {mic && (
            <button
              type="button"
              className={`ls-mic-toggle ${mic.muted ? "" : "on"}`}
              onClick={(e) => { e.stopPropagation(); mic.onToggle(); }}
              title={mic.muted ? "Ligar o microfone (palmas e escuta)" : "Silenciar o microfone"}
              aria-pressed={!mic.muted}
            >
              <span className="dot" /> {mic.muted ? "MIC SILENCIADO · aperte P para ligar" : "MIC LIGADO"}
              <span className="ls-key-badge">P</span>
            </button>
          )}
          {phase !== "scanning" && phase !== "pin" && manageMenu}
        </div>
      )}

      {/* Rodapé Tático */}
      <footer className="ls-footer">
        <span>JARVIS · NÚCLEO DE PROTOCOLOS AUTÔNOMOS · BRASÍLIA BR</span>
      </footer>
      {phase !== "scanning" && phase !== "pin" ? <BlueprintStamp fan={fanToggle} bg={bgToggle} audio={audioToggle} /> : <BlueprintStamp />}
    </div>
  );
}
