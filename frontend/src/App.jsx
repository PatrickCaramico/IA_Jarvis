import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import ArcReactorHUD from "./components/ArcReactorHUD.jsx";
import LockScreen from "./components/LockScreen.jsx";
import { animar, intensidadeAgora } from "./utils/desbloqueio.js"; // V9.6.8
import BlueprintStamp from "./components/BlueprintStamp.jsx";
import { depoisDoErro, depoisDoRosto, digitoAbrePin, erroDaEntrada, mexeuChamaRosto, tempoDaLegenda } from "./utils/bloqueio.js";
import CommandBar from "./components/CommandBar.jsx";
import ProfileMenu from "./components/ProfileMenu.jsx";
import TodoWidget from "./components/TodoWidget.jsx";
import FocusWidget from "./components/FocusWidget.jsx";
import WeatherWidget from "./components/WeatherWidget.jsx";
import AudioWaveformWidget from "./components/AudioWaveformWidget.jsx";
import DigitalClockWidget from "./components/DigitalClockWidget.jsx";
import SpotifyWindow from "./components/SpotifyWindow.jsx"; // V9.6.2: janela própria, configurável, com a playlist
import MotivationWidget, { getMotivationMessage } from "./components/MotivationWidget.jsx";
import HudLayout from "./components/HudLayout.jsx";
import { Voo } from "./components/BriefingFora.jsx";
import SideNav from "./components/SideNav.jsx";
import AlarmOverlay from "./components/AlarmOverlay.jsx";
import ProfileWelcome from "./components/ProfileWelcome.jsx";
import WaterWidget from "./components/WaterWidget.jsx";
import useSpeechRecognition from "./hooks/useSpeechRecognition.js";
import { setPrefs as setPrefsStore } from "./utils/prefsStore.js";
import { effectiveWakeWords, matchUnlock, stripWake } from "./utils/wakeWords.js";
import { buildDailySummary, shouldSpeakSummary } from "./utils/lockSummary.js";
import { statusSentence } from "./utils/waterMath.js";
import { subscribeNow } from "./hooks/useNow.js";
import { soundManager } from "./utils/soundEffects.js";
import { askWorld, worldIntent } from "./godseye/world.js";
import { temaDe } from "./utils/festas.js";
import useFesta from "./hooks/useFesta.js"; // V9.6.4: tema de Natal e Ano Novo
import { desempenhoDoPc, esquecerPc, useLiteMode } from "./utils/lite.js";
import { API_URL, BACKEND_ON_THIS_PC, TELA_REMOTA, api, clientId, getJarvisToken, hasMemoryToken, publicUrl, setJarvisToken, voiceHere } from "./utils/api.js";
import { REFAZER_EVENTO, shouldShowWelcome } from "./utils/primeiroUso.js";
import { enqueueHere, stopSpeech } from "./utils/speakHere.js";
import { applyAccessibility, applyBackground, applyFanMode, applyModoFa, applyTheme, modoFaLigado } from "./utils/theme.js";
import { IS_JARVIS_APP } from "./utils/device.js";
import { useEconomia } from "./utils/economia.js";
import AvisosDoCelular from "./components/AvisosDoCelular.jsx";
import { canDrag } from "./utils/touchDrag.js";
import { CLOUD_AVAILABLE, cloudRequested, isPhone, setCloudToken } from "./utils/cloudApi.js";
import { installCloudShim } from "./utils/cloudShim.js";
import { holoCommand, holoIntent, holoQuestion, quickQuestion, quizLetter, savedHoloIntent } from "./utils/holoIntent.js";
import QuickCard from "./components/QuickCard.jsx";
import { parseAgentMention } from "./utils/agentMention.js";
import { applyPerf } from "./utils/perfMode.js";
import { isImageFile, prepPhoto } from "./utils/photoPrep.js";
import PdfReader from "./components/PdfReader.jsx";
import CriacoesWindow from "./components/CriacoesWindow.jsx";
import { isPdfFile, pdfFileProblem } from "./utils/pdfReader.js";

applyPerf(); // V7.2: modo leve escolhido neste aparelho

// V6.3: tela longe do PC (app do celular, ou navegador por túnel/rede): a câmera do PC não vê quem está
// usando, então a entrada é pelo PIN (e a digital, no app) em vez da verificação do rosto.
import useJarvisSocket from "./hooks/useJarvisSocket.js";
import useSearchIndicator from "./hooks/useSearchIndicator.js";
import WaterAutoClose from "./components/WaterAutoClose.jsx";
import NotificationTray from "./components/NotificationTray.jsx";
import lazyComponent from "./utils/lazyComponent.jsx";
import OfflineBanner from "./components/ui/OfflineBanner.jsx";
import { useCreepingProgress } from "./components/ProgressBar.jsx";
import UpdateSteps from "./components/UpdateSteps.jsx";
import WelcomeLogo from "./components/WelcomeLogo.jsx";
import { APP_VERSION } from "./utils/version.js";
import { PC_SCAN_EVENT, openPcScan, scanFromCards } from "./utils/pcScan.js";
import { tabTitle } from "./utils/tabTitle.js";
import { checkOutcome, markAutoUpdateAttempt, readAutoUpdateAttempt, shouldAutoUpdateOnOpen, updateButtonAction } from "./utils/updateCheck.js";
import { rememberAlwaysOn, rememberStartup } from "./utils/bootStatus.js";
import { EMPTY_STREAM, applyStream, markStreamed } from "./utils/streamState.js";
import BootReconnect from "./components/BootReconnect.jsx";
import { porQueAbriu, canResumeSession, consumeUpdateReload, hasLoggedBefore, launcherWorks, markLauncherWorks, rememberLogin, reloadAfterUpdate } from "./utils/session.js";
import { enqueue, canDrain } from "./utils/turnQueue.js";
import CommandPalette from "./components/CommandPalette.jsx";
import { startMood } from "./utils/mood.js";
import { shouldAutoOpen } from "./utils/security.js";
import { LOCK_ALERT_MS, lockAlertToClear, lockKeyPress, pastedImage, recadoPin } from "./utils/lockExtras.js";
import { reduceMarket } from "./utils/marketStage.js"; // V9.6.2: palco do mercado
import { entryGreetingText } from "./utils/entryGreeting.js"; // V9.6.2: entrar não começa o briefing
import RecordingBadge from "./components/RecordingBadge.jsx";
import MissionCard from "./components/MissionCard.jsx"; // V9.6.2: cartão MISSÃO
import UpdateSoon from "./components/UpdateSoon.jsx";
import ReminderDue from "./components/ReminderDue.jsx";
import LogsWindow from "./components/LogsWindow.jsx";
import IdeasPad from "./components/IdeasPad.jsx";
import DiarioSaude from "./components/DiarioSaude.jsx"; // V9.6.3 (Baymax)
import { abreAqui } from "./utils/diarioSaude.js";
import ReminderModal from "./components/ReminderModal.jsx";
import ReactorOrb from "./components/ReactorOrb.jsx";
import ReactorStudio from "./components/ReactorStudio.jsx";
import { applyScanStage } from "./utils/faceScanStage.js";
import { recheckCloseMs } from "./utils/webcamMe.js"; // V9.6.2
import { wakeListeningUntil } from "./utils/micMode.js"; // V9.6.2: "Jarvis" ouvido pelo ouvido do PC
import MicStatus from "./components/MicStatus.jsx"; // V9.6.3
import { canReloadCentral, watchNewBuild } from "./utils/newBuild.js"; // V9.6.2: central pega a versão nova sozinha
import { nextCheckIn, opensInDesk, shouldLeaveDesk } from "./utils/deskToCentral.js"; // V9.6.2: Desk da abertura vira central

// Carregados sob demanda (otimização 4.2: pacote inicial menor)
// V7: telas e janelas que nem sempre aparecem também saem do pacote inicial
const EnrollScreen = lazyComponent(() => import("./components/EnrollScreen.jsx"));
const MicrophoneSelectModal = lazyComponent(() => import("./components/MicrophoneSelectModal.jsx"));
const AudioSettingsModal = lazyComponent(() => import("./components/AudioSettingsModal.jsx"));
const BrowserChooser = lazyComponent(() => import("./components/BrowserChooser.jsx"));
const FanModeBackground = lazyComponent(() => import("./components/FanModeBackground.jsx"));
const FanNewsWidget = lazyComponent(() => import("./components/FanNewsWidget.jsx"));
const FanScoreWidget = lazyComponent(() => import("./components/FanScoreWidget.jsx"));
const FanGoalOverlay = lazyComponent(() => import("./components/FanGoalOverlay.jsx"));
const NewProfileScreen = lazyComponent(() => import("./components/NewProfileScreen.jsx"));
const FaceRecheckPanel = lazyComponent(() => import("./components/FaceRecheckPanel.jsx"));
const GuestScreen = lazyComponent(() => import("./components/GuestScreen.jsx"));
const GodsEye = lazyComponent(() => import("./godseye/GodsEye.jsx"));
const DeskApp = lazyComponent(() => import("./components/DeskApp.jsx")); // V8.0: Modo Desk
const TimerPill = lazyComponent(() => import("./components/TimerPill.jsx")); // V9.6.2: timer sempre à vista
// V8.1.7: tela de atualização (import direto: durante o reinício o servidor da interface some)
const DesktopDownload = lazyComponent(() => import("./components/DesktopDownload.jsx")); // V8.0: JARVIS.exe
const SettingsPanel = lazyComponent(() => import("./components/SettingsPanel.jsx"));
const DeviceTestModal = lazyComponent(() => import("./components/DeviceTestModal.jsx"));
const Calendario = lazyComponent(() => import("./components/Calendario.jsx")); // V9.6.5
const NetworkQrModal = lazyComponent(() => import("./components/NetworkQrModal.jsx"));
const WidgetWorkspace = lazyComponent(() => import("./components/WidgetWorkspace.jsx"));
const MonitorPanel = lazyComponent(() => import("./components/MonitorPanel.jsx"));
// V6.6: modo nuvem (notebook desligado): só carrega quando precisa
const CloudMode = lazyComponent(() => import("./components/CloudMode.jsx"));
const CameraWindow = lazyComponent(() => import("./components/CameraWindow.jsx")); // V6.8.2
const AgentsHub = lazyComponent(() => import("./components/AgentsHub.jsx")); // V6.8.3
const HoloStage = lazyComponent(() => import("./components/HoloStage.jsx")); // V7.1
const BrandingBook = lazyComponent(() => import("./components/BrandingBook.jsx")); // V7.2
const OptimizerPanel = lazyComponent(() => import("./components/OptimizerPanel.jsx")); // V7.2
const ReleaseNotes = lazyComponent(() => import("./components/ReleaseNotes.jsx")); // V7.3
const DiagnosticPanel = lazyComponent(() => import("./components/DiagnosticPanel.jsx")); // V7.4
const PcScanPanel = lazyComponent(() => import("./components/PcScanPanel.jsx")); // V8.10.0
const SecurityReport = lazyComponent(() => import("./components/SecurityReport.jsx")); // V9.3
const PhotoPanel = lazyComponent(() => import("./components/PhotoPanel.jsx")); // V7.8
const LogReportWidget = lazyComponent(() => import("./components/LogReportWidget.jsx"));
const Onboarding = lazyComponent(() => import("./components/Onboarding.jsx"));
const BioScanModal = lazyComponent(() => import("./components/BioScanModal.jsx"));
const DeepSearchModal = lazyComponent(() => import("./components/DeepSearchModal.jsx"));
const SearchModePromptModal = lazyComponent(() => import("./components/SearchModePromptModal.jsx"));

const STATE_LABEL = { idle: "Pronto", processing: "Processando", speaking: "Falando", listening: "Ouvindo" }; // V9.6.2: "Jarvis" ouvido pelo ouvido do PC
// V8.13.1: aviso "Bloqueando em N s" antes do bloqueio por ausência (antes 30 s; mexer o mouse ainda cancela)
const RELOCK_WARNING_S = 10;

export default function App() {
  // boot -> (enroll | lock) -> main
  const [screen, setScreen] = useState("boot");
  const [bootError, setBootError] = useState("");
  const [bootOffline, setBootOffline] = useState(false); // backend do PC desligado (sem resposta)
  // V6.6: modo nuvem (funções do Netlify) com o notebook desligado. "?nuvem=1" (o app usa) entra direto.
  const [cloudMode, setCloudMode] = useState(cloudRequested);
  const [cloudActive, setCloudActive] = useState(false); // V6.6.5: a central de sempre rodando pela nuvem
  // Botão LIGAR O JARVIS (atalho jarvis://): "" | "trying" | "opening" | "missing"
  const [launchState, setLaunchState] = useState("");
  // V8.12.3: o que a tela de "reconectando" mostra ao vivo: desde quando procura, tentativas e a próxima conferência
  const [probe, setProbe] = useState(null); // { since, attempts, lastAt, nextAt, checking }
  // V5.1: alarme tocando (evento "alarm" do backend): { id, hora, rotulo, snooze_minutes } ou null
  const [alarm, setAlarm] = useState(null);
  const alarmRef = useRef(null);
  const alarmVezRef = useRef(0); // V9.6.3: muda a cada notícia do alarme; resposta pedida antes dela não vale mais
  alarmRef.current = alarm;
  // Botão ATUALIZAR: null | { message } enquanto baixa a versão nova e reinicia
  const [updating, setUpdating] = useState(null);
  const [updateSoon, setUpdateSoon] = useState(null);
  const [logsOpen, setLogsOpen] = useState(false); // V9.4.2: janela 📜 LOGS
  const [ideasOpen, setIdeasOpen] = useState(false); // V9.5.6: 💡 BLOCO DE IDEIAS
  const [saudeAba, setSaudeAba] = useState(""); // V9.6.3 (Baymax): aba aberta do diário de saúde ("" = fechado)
  const [reminderOpen, setReminderOpen] = useState(false); // V9.4.2: NOVO LEMBRETE
  const [remindersDue, setRemindersDue] = useState([]); // V9.5.6: avisos "⏰ LEMBRETE" esperando OK/ADIAR
  const doneReminder = useCallback((key) => setRemindersDue((list) => list.filter((r) => r.key !== key)), []);
  const [reactorOpen, setReactorOpen] = useState(false); // V9.4.2: 🎨 PERSONALIZAR O REATOR
  useEffect(() => {
    const openLogs = () => setLogsOpen(true);
    const newReminder = () => setReminderOpen(true);
    window.addEventListener("jarvis-open-logs", openLogs);
    const openIdeas = () => setIdeasOpen(true);
    window.addEventListener("jarvis-open-ideas", openIdeas);
    window.addEventListener("jarvis-new-reminder", newReminder);
    const openReactor = () => setReactorOpen(true);
    window.addEventListener("jarvis-open-reactor", openReactor);
    return () => {
      window.removeEventListener("jarvis-open-reactor", openReactor);
      window.removeEventListener("jarvis-open-logs", openLogs);
      window.removeEventListener("jarvis-open-ideas", openIdeas);
      window.removeEventListener("jarvis-new-reminder", newReminder);
    };
  }, []); // V9.4.1: { version, until, notes } — aviso da atualização automática
  const [lockPhase, setLockPhase] = useState("ready"); // ready | scanning | verified | failed
  const [lockMessage, setLockMessage] = useState("");
  const [lockMotivo, setLockMotivo] = useState({ motivo: "", quieto: false }); // V9.6.3: por que falhou, e se ninguém tinha pedido (aí sem som)
  // V9.6.2: o aviso da tela de bloqueio some depois de 10 s e a tela volta ao normal (antes ficava até a próxima tentativa)
  useEffect(() => {
    if (!lockAlertToClear(lockPhase, lockMessage)) return undefined;
    const t = setTimeout(() => {
      setLockPhase((p) => (p === "failed" ? "ready" : p));
      setLockMessage("");
    }, LOCK_ALERT_MS);
    return () => clearTimeout(t);
  }, [lockPhase, lockMessage]);
  const [name, setName] = useState("");
  const [photoVersion, setPhotoVersion] = useState(() => Date.now());
  const [enrollError, setEnrollError] = useState("");
  // V4.5: perfis por pessoa — nome de quem acabou de criar o perfil (mostra o painel de boas-vindas)
  const [welcomeName, setWelcomeName] = useState(null);
  const [saving, setSaving] = useState(false);

  const [jarvisState, setJarvisState] = useState("idle"); // idle | processing | speaking
  const [wakeUntil, setWakeUntil] = useState(0); // V9.6.2: o ouvido do PC ouviu "Jarvis" (até quando mostrar)
  const pendingRef = useRef([]); // V9.0: fila de pedidos feitos enquanto ele pensava
  const [paletteOpen, setPaletteOpen] = useState(false); // V9.0: paleta de comandos (Ctrl+K)
  const [doing, setDoing] = useState(""); // V9.1.2: "pensando com a inteligência artificial", "esperando…"
  const [queued, setQueued] = useState([]);
  // V8.13: resposta da IA chegando em pedaços (streaming) — { seq, text }
  const [stream, setStream] = useState(EMPTY_STREAM);
  const streamRef = useRef(EMPTY_STREAM);
  streamRef.current = stream;
  const stopTurn = useCallback(() => { // V8.13: botão PARAR do chat (corta a IA e a fala)
    setStream(EMPTY_STREAM);
    api("/api/cancel", { method: "POST" }).catch(() => {});
  }, []);
  const [steps, setSteps] = useState({});
  const [userText, setUserText] = useState("");
  const [response, setResponse] = useState("");
  const [responseCards, setResponseCards] = useState([]);
  // V4.3: briefing "bom dia" em etapas (null | {phase: "running" | "done", tabs, current, cards...})
  const [briefing, setBriefing] = useState(null);
  const [telao, setTelao] = useState(null); // V9.6.8: o briefing está na segunda tela
  const [voo, setVoo] = useState(null); // V9.6.8: a novidade importante também voa para lá
  // V9.6.2: palco do mercado (skill panorama_mercado): item falado, gráfico atrás do orbe e coluna de cotações
  const [marketStage, setMarketStage] = useState(null);
  const clearMarket = useCallback((id) => setMarketStage((s) => (s && (!id || s.id === id) ? null : s)), []);
  const [error, setError] = useState("");
  const [connected, setConnected] = useState(false);
  // V9.6.2: primeiro uso guiado. Confere com o PC ao conectar e ao liberar a central (com ela travada, a rota
  // responde 403 e a tela não aparece); "Refazer o primeiro uso" (Configurações) abre pelo evento.
  useEffect(() => {
    if (!connected || !BACKEND_ON_THIS_PC || screen !== "main") return undefined;
    let alive = true;
    api("/api/setup/status")
      .then((st) => { if (alive && shouldShowWelcome(st)) setShowOnboarding(true); })
      .catch(() => {});
    return () => { alive = false; };
  }, [connected, screen]);
  // V9.6.3: modo leve do PC (jogo, gravação, bateria, processador no limite ou "Jarvis, modo leve")
  useLiteMode(null);
  useEconomia(); // V9.6.3 (mobile): no celular, bateria fraca ou dados móveis deixam a tela e as consultas mais leves
  useEffect(() => {
    if (!connected) esquecerPc();
    if (!connected || !BACKEND_ON_THIS_PC) return;
    api("/api/desk").then((d) => desempenhoDoPc(d.leve_agora)).catch(() => {});
  }, [connected, screen]);
  useEffect(() => {
    const open = () => setShowOnboarding(true);
    window.addEventListener(REFAZER_EVENTO, open);
    return () => window.removeEventListener(REFAZER_EVENTO, open);
  }, []);

  // Preferências (Fase 1)
  const [aiName, setAiName] = useState("J.A.R.V.I.S.");
  const [activeWidgets, setActiveWidgets] = useState(["status", "about"]);
  const [fanModeEnabled, setFanModeEnabled] = useState(false);
  const [fanTeam, setFanTeam] = useState("palmeiras");
  const [showSettings, setShowSettings] = useState(false);
  // V9.6.2: o primeiro uso guiado aparece quando o PC diz que é uma instalação nova (/api/setup/status), não mais
  // por uma marca deste navegador (quem já usava o JARVIS via a apresentação antiga em todo navegador novo)
  const [showOnboarding, setShowOnboarding] = useState(false);
  const [services, setServices] = useState({});
  const [deviceTest, setDeviceTest] = useState(null);
  const [calendario, setCalendario] = useState(null); // V9.6.5: { vista, dia } com a janela aberta
  const [showNetworkQr, setShowNetworkQr] = useState(false);
  const [showMicrophoneSelect, setShowMicrophoneSelect] = useState(false);
  const [microphoneId, setMicrophoneId] = useState(() => localStorage.getItem("jarvis.microphone.id") || "");
  const [networkAccessUrl, setNetworkAccessUrl] = useState("");
  const [showWidgetWorkspace, setShowWidgetWorkspace] = useState(false);
  const [widgetLayout, setWidgetLayout] = useState({});
  const [showMonitorPanel, setShowMonitorPanel] = useState(false);
  const [floatingWindows, setFloatingWindows] = useState([]);
  const [showAudioWidget, setShowAudioWidget] = useState(false);
  const [showLogReport, setShowLogReport] = useState(false);
  const [showSideNav, setShowSideNav] = useState(false);
  const [activeSection, setActiveSection] = useState("chat");
  const [screensTab, setScreensTab] = useState(null);
  const [zenMode, setZenMode] = useState(false);
  const [showBioScan, setShowBioScan] = useState(false);
  const [deepSearchData, setDeepSearchData] = useState(null);
  const [searchModePromptData, setSearchModePromptData] = useState(null);
  const searchModePromptDataRef = useRef(null);
  searchModePromptDataRef.current = searchModePromptData;
  const [sessionStartedAt, setSessionStartedAt] = useState(null);
  const [sessionElapsed, setSessionElapsed] = useState(0);

  // ---- Seções 14 a 18 e Modo Sentinela ----
  const [appPrefs, setAppPrefs] = useState({});
  const [accessInfo, setAccessInfo] = useState(null); // {state, effective, enforced}
  const [hasPhoto, setHasPhoto] = useState(false);
  const [faceScan, setFaceScan] = useState({ status: "idle" }); // idle | scanning | verified | failed
  const [recheckOpen, setRecheckOpen] = useState(false);
  const [hasPin, setHasPin] = useState(false);
  const hasPinRef = useRef(false);
  hasPinRef.current = hasPin;
  const [pinState, setPinState] = useState({ busy: false, message: "", erro: "", lockedUntil: null, initial: "" });
  const [sentinelReply, setSentinelReply] = useState("");
  const [browserChoice, setBrowserChoice] = useState(null); // V6.5.11: "Em qual navegador?"
  const [chatFresh, setChatFresh] = useState(false); // V6.5.18: conversa recente (a janelinha da Área Limpa aparece)
  const [chatPoke, setChatPoke] = useState(0);
  const pokeChat = useCallback(() => setChatPoke((n) => n + 1), []);
  useEffect(() => {
    if (!(userText || response || error) && !chatPoke) return undefined;
    setChatFresh(true);
    const t = setTimeout(() => setChatFresh(false), 45000);
    return () => clearTimeout(t);
  }, [userText, response, error, chatPoke]);
  const closeBrowserChoice = useCallback(() => setBrowserChoice(null), []);
  // V9.6.3: o que o microfone do PC está fazendo de verdade (GET /api/voice/mic e o aviso "microfone")
  const [mic, setMic] = useState(null);
  const [pendingRequest, setPendingRequest] = useState(null);
  const [pendingToRun, setPendingToRun] = useState(null);
  // V4.5: "repetir o briefing ou pular?" na segunda entrada do dia ({ command } | null)
  const [briefingAsk, setBriefingAsk] = useState(null);
  const briefingAskRef = useRef(null);
  briefingAskRef.current = briefingAsk;
  const answerBriefingRef = useRef(() => {});
  answerBriefingRef.current = (repeat) => {
    const ask = briefingAskRef.current;
    setBriefingAsk(null);
    if (repeat && ask) setPendingToRun(ask.command);
    else {
      // V6.5.3: varia a resposta ao "pular" o briefing
      const replies = ["Certo, senhor. Em que posso ajudar?", "Sem problemas. O que vai ser?", "Combinado. Estou à disposição.", "Tudo bem, senhor. Às ordens."];
      const text = replies[Math.floor(Math.random() * replies.length)];
      api("/api/speak", { method: "POST", body: JSON.stringify({ text }) }).catch(() => {});
    }
  };
  useEffect(() => {
    if (!briefingAsk) return undefined;
    const onKey = (e) => {
      if (["INPUT", "TEXTAREA"].includes(e.target?.tagName)) return; // digitando um pedido: não atrapalha
      if (e.key === "Enter") { e.preventDefault(); answerBriefingRef.current(true); }
      if (e.key === "Escape") { e.preventDefault(); answerBriefingRef.current(false); }
    };
    window.addEventListener("keydown", onKey);
    const t = setTimeout(() => setBriefingAsk(null), 45_000); // some sozinha se ninguém responder
    return () => { window.removeEventListener("keydown", onKey); clearTimeout(t); };
  }, [briefingAsk]);
  const [guestReply, setGuestReply] = useState("");
  const [guestCards, setGuestCards] = useState([]); // V9.6.3: cartões do pedido de quem mostrou o rosto no modo família
  const [relockWarning, setRelockWarning] = useState(null); // segundos até bloquear
  const [summaryActive, setSummaryActive] = useState(false);
  const [godsEyeOpen, setGodsEyeOpen] = useState(false);
  const [godsEyeLayer, setGodsEyeLayer] = useState(null);
  const [audioOpen, setAudioOpen] = useState(false); // V6.5.8: som do PC (CONTROLES › Música e som)
  const [notice, setNotice] = useState("");
  // V6.8.2: câmera do aparelho (null | { auto })
  const [cameraWin, setCameraWin] = useState(null);
  const [agentsOpen, setAgentsOpen] = useState(false); // V6.8.3: Central de Agentes
  useEffect(() => {
    const open = (e) => setAgentsOpen({ agent: e?.detail?.agent || "mercado" }); // V7.9: abre na aba pedida
    window.addEventListener("jarvis-open-agents", open);
    return () => window.removeEventListener("jarvis-open-agents", open);
  }, []);
  const cameraWinRef = useRef(null);
  cameraWinRef.current = cameraWin;
  useEffect(() => {
    if (screen !== "main") return undefined;
    let seen = null;
    try {
      seen = localStorage.getItem("jarvis.notesSeen");
      localStorage.setItem("jarvis.notesSeen", APP_VERSION);
    } catch {
      return undefined;
    }
    if (!seen || seen === APP_VERSION) return undefined; // 1º uso ou já viu: não abre
    const t = setTimeout(() => setNotesOpen({ highlight: APP_VERSION }), 4000); // depois da saudação
    return () => clearTimeout(t);
  }, [screen]);

  // V7.2: 📘 Branding Book e ⚡ Otimizar (botões na central, em CONTROLES, no perfil e na tela de bloqueio)
  const [brandingOpen, setBrandingOpen] = useState(false);
  const [optimizerOpen, setOptimizerOpen] = useState(false);
  // V7.3: 📝 NOTAS DA VERSÃO (abre sozinha uma vez depois de cada atualização)
  const [notesOpen, setNotesOpen] = useState(null);
  useEffect(() => {
    const open = () => setNotesOpen({ highlight: "" });
    window.addEventListener("jarvis-open-notes", open);
    return () => window.removeEventListener("jarvis-open-notes", open);
  }, []);
  // V7.8: FOTO ENVIADA (galeria, clipe 📎, arrastar no PC). A foto só existe na memória desta tela.
  const [photoWin, setPhotoWin] = useState(null);
  const [photoDrag, setPhotoDrag] = useState(false);
  const openPhotoFile = useCallback(async (file) => {
    try {
      const { dataUrl } = await prepPhoto(file);
      setPhotoWin({ dataUrl, at: Date.now() });
    } catch (err) {
      setNotice(err.message);
    }
  }, []);
  useEffect(() => {
    const onFile = (e) => openPhotoFile(e.detail);
    window.addEventListener("jarvis-photo-file", onFile);
    return () => window.removeEventListener("jarvis-photo-file", onFile);
  }, [openPhotoFile]);
  // V9.6.2: LEITOR DE PDF (📄 na conversa da central e do Modo Desk, ou soltar o PDF na tela)
  const [pdfWin, setPdfWin] = useState(null);
  const openPdfFile = useCallback((file) => {
    const problem = pdfFileProblem(file);
    if (problem) {
      setNotice(problem);
      return;
    }
    setPdfWin({ source: { file }, at: Date.now() });
  }, []);
  // V9.6.2: BIBLIOTECA. Abre um livro guardado (na página e com o trecho em destaque); se ele já está aberto, só vai
  // até lá. Sem livro: a lista da biblioteca. CRIAÇÕES: o que ele criou com base num livro (janela própria).
  const pdfWinRef = useRef(null);
  pdfWinRef.current = pdfWin;
  const openBook = useCallback((livroId, pagina = 1, trecho = "") => {
    if (!livroId) return;
    if (pdfWinRef.current?.livroId === livroId) {
      window.dispatchEvent(new CustomEvent("jarvis-pdf-ir", { detail: { livro_id: livroId, pagina, trecho } }));
      return;
    }
    setPdfWin({ source: { livroId, pagina, trecho }, livroId, at: Date.now() });
  }, []);
  const [crcWin, setCrcWin] = useState(null);
  useEffect(() => {
    const onFile = (e) => openPdfFile(e.detail);
    window.addEventListener("jarvis-pdf-file", onFile);
    return () => window.removeEventListener("jarvis-pdf-file", onFile);
  }, [openPdfFile]);
  useEffect(() => {
    if (screen !== "main") return undefined;
    let depth = 0;
    const hasFile = (e) => Array.from(e.dataTransfer?.types || []).includes("Files");
    const enter = (e) => {
      if (!hasFile(e)) return;
      e.preventDefault();
      depth += 1;
      setPhotoDrag(true);
    };
    const over = (e) => { if (hasFile(e)) e.preventDefault(); };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (!depth) setPhotoDrag(false);
    };
    const drop = (e) => {
      if (!hasFile(e)) return;
      e.preventDefault();
      depth = 0;
      setPhotoDrag(false);
      const pdf = Array.from(e.dataTransfer.files || []).find(isPdfFile); // V9.6.2: PDF abre o leitor
      if (pdf) {
        openPdfFile(pdf);
        return;
      }
      const file = Array.from(e.dataTransfer.files || []).find(isImageFile);
      if (file) openPhotoFile(file);
      else setNotice("Solte uma imagem (JPG, PNG ou WEBP) ou um PDF.");
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragover", over);
    window.addEventListener("dragleave", leave);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragover", over);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("drop", drop);
    };
  }, [screen, openPhotoFile, openPdfFile]);

  // V7.4: 🩺 DIAGNÓSTICO
  const [diagOpen, setDiagOpen] = useState(false);
  const [pcScan, setPcScan] = useState(null); // V8.10.0: varredura do PC lento ({ data } ou null)
  const [security, setSecurity] = useState(null); // V9.3: relatório de segurança aberto ({ initial } ou null)
  useEffect(() => {
    const on = (e) => setPcScan({ data: e.detail || null, at: Date.now() });
    window.addEventListener(PC_SCAN_EVENT, on);
    return () => window.removeEventListener(PC_SCAN_EVENT, on);
  }, []);
  useEffect(() => {
    const open = () => setDiagOpen(true);
    const som = () => setAudioOpen(true); // V9.6.3: "Som do PC" saiu do bloqueio (trocava o som sem desbloquear) e veio para o CONTROLES
    window.addEventListener("jarvis-open-diagnostic", open);
    window.addEventListener("jarvis-open-audio", som);
    return () => {
      window.removeEventListener("jarvis-open-diagnostic", open);
      window.removeEventListener("jarvis-open-audio", som);
    };
  }, []);
  useEffect(() => {
    const openBranding = () => setBrandingOpen(true);
    const openOptimizer = () => setOptimizerOpen(true);
    window.addEventListener("jarvis-open-branding", openBranding);
    window.addEventListener("jarvis-open-optimizer", openOptimizer);
    return () => {
      window.removeEventListener("jarvis-open-branding", openBranding);
      window.removeEventListener("jarvis-open-optimizer", openOptimizer);
    };
  }, []);
  // V7.1: HOLOGRAMA (pesquisa vira tela viva: apresentação narrada ou receita com modo cozinha)
  const [holo, setHolo] = useState(null);
  const [quickCard, setQuickCard] = useState(null); // V7.14: cartão animado das perguntas rápidas
  // V8.0: MODO DESK (o JARVIS como app de assistente). Lembrado por aparelho; o JARVIS.exe abre com ?desk=1.
  useEffect(() => { // V9.6.2: o "Ouvindo… pode falar" some sozinho no fim do prazo (se o aviso de fim se perder)
    if (!wakeUntil) return undefined;
    const t = setTimeout(() => setWakeUntil(0), Math.max(0, wakeUntil - Date.now()));
    return () => clearTimeout(t);
  }, [wakeUntil]);
  const [deskMode, setDeskMode] = useState(opensInDesk); // V9.6.3: abre sempre na central (utils/deskToCentral.js)
  useEffect(() => {
    const onToggle = (e) => setDeskMode((cur) => {
      const next = typeof e.detail === "boolean" ? e.detail : !cur;
      try {
        localStorage.setItem("jarvis.desk", next ? "1" : "0");
      } catch {
        /* sem armazenamento */
      }
      return next;
    });
    window.addEventListener("jarvis-desk-toggle", onToggle);
    return () => window.removeEventListener("jarvis-desk-toggle", onToggle);
  }, []);
  // V9.6.2: o Desk da abertura vira central sozinho depois de alguns minutos (utils/deskToCentral.js)
  const deskStartRef = useRef({ startedInDesk: deskMode, openedAt: Date.now(), lastInputAt: 0 });
  useEffect(() => {
    const st = deskStartRef.current;
    if (!st.startedInDesk || !deskMode) {
      st.startedInDesk = false; // saiu do Desk (ou nunca abriu nele): daqui em diante, o senhor decide
      return undefined;
    }
    const touch = () => { st.lastInputAt = Date.now(); };
    const events = ["pointerdown", "keydown", "wheel"];
    events.forEach((ev) => window.addEventListener(ev, touch, { passive: true }));
    let timer;
    const check = () => {
      const now = Date.now();
      if (shouldLeaveDesk({ ...st, deskMode: true, now })) {
        st.startedInDesk = false;
        setDeskMode(false); // não grava no aparelho: na próxima abertura ele começa no Desk de novo
        return;
      }
      timer = setTimeout(check, nextCheckIn({ ...st, now }));
    };
    timer = setTimeout(check, nextCheckIn({ ...st, now: Date.now() }));
    return () => {
      clearTimeout(timer);
      events.forEach((ev) => window.removeEventListener(ev, touch));
    };
  }, [deskMode]);
  const [desktopDl, setDesktopDl] = useState(false); // V8.0: ⬇ APP PARA WINDOWS
  // V8.0: tecla de atalho do JARVIS.exe: abre o Modo Desk na conversa, com o campo pronto para escrever
  useEffect(() => {
    const talk = () => {
      setDeskMode(true);
      try {
        localStorage.setItem("jarvis.desk.section", "conversa");
      } catch {
        /* sem armazenamento */
      }
      window.dispatchEvent(new CustomEvent("jarvis-desk-go", { detail: "conversa" }));
      setTimeout(() => document.querySelector(".dk-input input")?.focus(), 150);
      toggleMicRef.current(); // V9.6.3: a tecla global já abre o microfone, com a espera ligada ou não
    };
    window.addEventListener("jarvis-desktop-talk", talk);
    return () => window.removeEventListener("jarvis-desktop-talk", talk);
  }, []);
  useEffect(() => {
    const open = () => setDesktopDl(true);
    window.addEventListener("jarvis-desktop-download", open);
    return () => window.removeEventListener("jarvis-desktop-download", open);
  }, []);
  useEffect(() => {
    const open = () => setHolo({ library: true, at: Date.now() });
    window.addEventListener("jarvis-open-holo-saved", open);
    return () => window.removeEventListener("jarvis-open-holo-saved", open);
  }, []);
  const holoRef = useRef(null);
  holoRef.current = holo;
  // V6.8: link aberto por um agente que o navegador bloqueou (aparece como botão por 20 s)
  const [agentLink, setAgentLink] = useState(null);
  useEffect(() => {
    if (!agentLink) return undefined;
    const t = setTimeout(() => setAgentLink(null), 20000);
    return () => clearTimeout(t);
  }, [agentLink]);
  const openOnThisDevice = useCallback((url) => {
    if (!/^https:\/\//.test(url || "")) return;
    const label = /google\.com\/maps/.test(url) ? "🧭 Abrir a rota no Google Maps" : /youtube\.com/.test(url) ? "▶ Abrir no YouTube" : "Abrir o link";
    if (IS_JARVIS_APP) {
      window.location.href = url; // no app, o Android abre o Google Maps / YouTube
      return;
    }
    const w = window.open(url, "_blank");
    if (w) w.opener = null;
    else setAgentLink({ url, label }); // o navegador bloqueou: vira um botão
  }, []);
  // V4.4: comemoração do Modo Torcedor (gol, gol sofrido, grito) e releitura do placar
  const [fanEvent, setFanEvent] = useState(null);
  const clearFanEvent = useCallback(() => setFanEvent(null), []);
  // V6.7.4: a conferência diária antiga (Releases do GitHub) saiu: a bolinha do ATUALIZAR confere a cada 30 min
  const [notifItems, setNotifItems] = useState([]);
  // V5.5: aparelhos com a central aberta (evento "devices" do WebSocket)
  const [devices, setDevices] = useState([]);
  const [countdowns, setCountdowns] = useState([]); // V5.6
  const devicesRef = useRef(null);
  const [orbFlash, setOrbFlash] = useState(null); // Branding 4.2: "success" | "error" por um instante
  const orbFlashTimer = useRef(null);
  const flashOrb = (kind) => {
    clearTimeout(orbFlashTimer.current);
    setOrbFlash(kind);
    if (screenRef.current === "main") {
      if (kind === "error") soundManager.playError();
      else soundManager.playStateSuccess();
    }
    orbFlashTimer.current = setTimeout(() => setOrbFlash(null), kind === "error" ? 700 : 600);
  };
  const screenRef = useRef(screen);
  screenRef.current = screen;
  const lockPhaseRef = useRef(lockPhase);
  lockPhaseRef.current = lockPhase;
  const appPrefsRef = useRef(appPrefs);
  appPrefsRef.current = appPrefs;
  const responseCardsRef = useRef(responseCards);
  responseCardsRef.current = responseCards;
  const pendingRequestRef = useRef(pendingRequest);
  pendingRequestRef.current = pendingRequest;
  const wakeHandledRef = useRef(false);
  const micLangRef = useRef(""); // V9.6.3: "en-US" enquanto o desafio de inglês espera a resposta
  const englishTimerRef = useRef(null);
  const semRostoRef = useRef(0); // V9.6.3: tentativas que começaram sozinhas e não viram ninguém
  const [autoArmed, setAutoArmed] = useState(false); // V9.6.3: a página abriu com o PC parado; espera alguém mexer
  // V9.4: tecla de acesso (a câmera só começa depois da tecla certa) e widgets recém-fixados por voz no bloqueio
  const [lockKeyOn, setLockKeyOn] = useState(false);
  const lockKeyRef = useRef(false);
  lockKeyRef.current = lockKeyOn && !TELA_REMOTA;
  const [keyShake, setKeyShake] = useState(0);
  const recheckTimerRef = useRef(null);
  const openWaterPanelRef = useRef(() => {});
  const { openSearchIndicator } = useSearchIndicator();
  const apiWithBase = useCallback((path, options) => api(path, options), []);
  apiWithBase.baseUrl = API_URL;

  // V9.6.2: `view` (mini | normal | expanded) abre a janela num tamanho; posição e tamanho vêm do que o usuário salvou
  const openSpotifyWindow = useCallback((monitor = 1, view = null) => {
    setShowMonitorPanel(false);
    setShowWidgetWorkspace(false);
    setFloatingWindows((current) => [
      ...current.filter((item) => item.type !== "spotify"),
      { id: `spotify-${Date.now()}`, type: "spotify", monitor, view, minimized: false, maximized: false },
    ]);
  }, []);

  // V9.6.2: "Jarvis, mostra a playlist" (skills/spotify_playlist.py) abre a janela expandida neste aparelho
  useEffect(() => {
    const onOpen = (e) => openSpotifyWindow(1, e.detail?.view || "expanded");
    window.addEventListener("jarvis-open-spotify", onOpen);
    return () => window.removeEventListener("jarvis-open-spotify", onOpen);
  }, [openSpotifyWindow]);

  useEffect(() => {
    const handleGodsEyeShortcut = (event) => {
      const target = event.target;
      if (screenRef.current !== "main" || target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) return;
      if (event.key.toLowerCase() !== "g") return;
      setGodsEyeOpen((current) => {
        const next = !current;
        if (next) soundManager.playSuccess();
        else soundManager.playIdle();
        return next;
      });
    };
    window.addEventListener("keydown", handleGodsEyeShortcut);
    return () => window.removeEventListener("keydown", handleGodsEyeShortcut);
  }, []);

  useEffect(() => {
    const handleOpenDeep = (e) => {
      if (e.detail) setDeepSearchData(e.detail);
    };
    window.addEventListener("jarvis_open_deep_search", handleOpenDeep);
    return () => window.removeEventListener("jarvis_open_deep_search", handleOpenDeep);
  }, []);

  const connectedRef = useRef(false);
  const busyRef = useRef(false);
  // V8.11.1: conta os pedidos enviados; um "cancelado" que volta atrasado só solta a tela se nenhum pedido novo saiu
  const sendSeqRef = useRef(0);
  const bootedRef = useRef(false);
  const enterMainRef = useRef(() => {}); // boot() vem antes de enterMain no arquivo
  // V5.5: fora do PC (app do celular, outro aparelho) a imagem precisa da chave: o <img> não manda cabeçalho
  const photoToken = !BACKEND_ON_THIS_PC && getJarvisToken() ? `&token=${encodeURIComponent(getJarvisToken())}` : "";
  const photoUrl = `${API_URL}/api/profile/photo?v=${photoVersion}${photoToken}`;

  useEffect(() => {
    api("/api/network-access")
      .then((data) => setNetworkAccessUrl(data.url ?? ""))
      .catch(() => {});
  }, []);

  // ---- Carrega preferências ----
  // Com a central bloqueada o backend devolve só as chaves públicas (restricted=true):
  // widgets e layout só são aplicados depois do acesso liberado.
  const loadPrefs = useCallback(() => api("/api/prefs").then((data) => {
    setAiName(data.ai_name ? data.ai_name.toUpperCase() : "J.A.R.V.I.S.");
    if (!data.restricted) {
      setActiveWidgets(data.widgets ?? ["status", "about"]);
      setWidgetLayout(data.widget_layout ?? {});
    }
    applyTheme(data.theme_colors);
    applyBackground(data.background_style);
    applyAccessibility(data);
    const isFan = Boolean(data.fan_mode_enabled && data.fan_team); // V9.6.3: bloqueado, o PC não diz o time
    const team = data.fan_team || "palmeiras";
    setFanModeEnabled(isFan);
    setFanTeam(team);
    applyFanMode(isFan, team);
    setAppPrefs(data);
    setPrefsStore(data);
    return data;
  }).catch(() => null), []);

  useEffect(() => {
    loadPrefs();
  }, [loadPrefs]);

  useEffect(() => {
    let active = true;
    let timer;
    const loadStatus = () => api("/api/health").then((data) => {
      if (active) setServices(data.services ?? {});
    }).catch(() => active && setServices((current) => ({ ...current, backend: false })));
    const start = () => {
      if (document.hidden) return;
      loadStatus();
      timer = setInterval(loadStatus, 30000);
    };
    const onVisibility = () => {
      clearInterval(timer);
      if (!document.hidden) start();
    };
    start();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      active = false;
      clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  const handlePrefsChange = useCallback((data) => {
    setAppPrefs(data);
    setPrefsStore(data);
    setAiName(data.ai_name ? data.ai_name.toUpperCase() : "J.A.R.V.I.S.");
    setActiveWidgets(data.widgets ?? ["status", "about"]);
    applyTheme(data.theme_colors);
    if (data.background_style) applyBackground(data.background_style);
    if (data.a11y_text_scale !== undefined) applyAccessibility(data);
    if (data.fan_mode_enabled !== undefined) {
      const isFan = Boolean(data.fan_mode_enabled);
      const team = data.fan_team || fanTeam;
      setFanModeEnabled(isFan);
      setFanTeam(team);
      applyFanMode(isFan, team);
    }
    // Persiste os widgets no backend
    api("/api/prefs", {
      method: "PATCH",
      body: JSON.stringify({ widgets: data.widgets ?? activeWidgets }),
    }).catch(() => {});
  }, [activeWidgets, fanTeam]);

  // V9.4: o Modo Torcedor NÃO abre mais as janelas flutuantes de notícias e placar sozinho. Antes elas subiam a
  // cada abertura da central (no dia de jogo o modo liga sozinho), por cima do briefing e da coluna esquerda, que
  // já mostra PARTIDA e NOTÍCIAS. Continuam disponíveis na Central de Widgets; ao desligar o modo, elas fecham.
  useEffect(() => {
    if (!fanModeEnabled) {
      setFloatingWindows((current) => current.filter((item) => item.type !== "fan_news" && item.type !== "fan_score"));
    }
  }, [fanModeEnabled]);

  const handleWidgetLayoutChange = useCallback((widget_layout) => {
    setWidgetLayout(widget_layout);
    api("/api/prefs", {
      method: "PATCH",
      body: JSON.stringify({ widget_layout }),
    }).catch(() => {});
  }, []);

  // Garante o token no PC local para sincronização uniforme
  useEffect(() => {
    if (!hasMemoryToken()) {
      api("/api/auth/token")
        .then((data) => {
          if (data?.token) setJarvisToken(data.token);
        })
        .catch(() => {});
    }
  }, []);

  // ---- WebSocket com reconexão automática (hooks/useJarvisSocket.js) ----
  const handleSocketMessage = (msg) => {
    switch (msg.type) {
      case "response_stream": // V8.13: o texto aparece enquanto a IA escreve
        setStream((cur) => applyStream(cur, msg));
        break;
      case "reset":
        setStream(EMPTY_STREAM);
        setSteps({});
        setResponse("");
        setResponseCards([]);
        setError("");
        break;
      case "pdf_leitura": // V9.6.2: a leitura do PDF avançou (a janela do leitor acompanha)
      case "pdf_resumo": // V9.6.2: resumo com os principais assuntos
        window.dispatchEvent(new CustomEvent("jarvis-pdf-leitura", { detail: msg }));
        break;
      case "pdf_abrir": // V9.6.2: "no livro, como…?" -> abre o livro na página da resposta, com o trecho em destaque
        openBook(msg.livro_id, msg.pagina || 1, msg.trecho || "");
        break;
      case "biblioteca_abrir": // V9.6.2: "quais livros eu tenho?" / "minhas marcações"
        if (pdfWinRef.current) window.dispatchEvent(new CustomEvent("jarvis-biblioteca", { detail: msg }));
        else setPdfWin({ source: { lista: true, aba: msg.aba || "livros" }, at: Date.now() });
        break;
      case "biblioteca_mudou": // V9.6.2: livro guardado/apagado ou marcação nova (a lateral do leitor recarrega)
        window.dispatchEvent(new CustomEvent("jarvis-biblioteca", { detail: msg }));
        break;
      case "pdf_criacao": // V9.6.2: criação nova/mudada com base num livro -> janela CRIAÇÕES
        setCrcWin((cur) => cur || { initial: msg.criacao, at: Date.now() });
        window.dispatchEvent(new CustomEvent("jarvis-criacao", { detail: msg }));
        break;
      case "wake_word": // V9.6.2: antes ninguém tratava; o Modo Desk ficava parado como se não tivesse ouvido
        setWakeUntil(wakeListeningUntil(msg) || 0);
        break;
      case "microfone": // V9.6.3: espera, ouvindo, desligado ou com erro, como o ouvido do PC contou
        setMic((m) => ({ ...m, ...msg }));
        if (msg.estado !== "ouvindo") setWakeUntil(0);
        break;
      case "state":
        setJarvisState(msg.state === "listening" ? "idle" : msg.state); // V9.6.3: "ouvindo" vem do microfone, não daqui
        setMarketStage((s) => reduceMarket(s, msg)); // V9.6.2: no modo "auto" o palco fecha quando a fala acaba
        if (msg.state === "idle") setStream(EMPTY_STREAM);
        if (msg.state !== "processing") setDoing(""); // V9.1.2
        // V8.10.0: falando a resposta não é "ocupado": um pedido novo corta a fala e é atendido (antes era ignorado)
        busyRef.current = msg.state !== "idle" && msg.state !== "speaking" && msg.state !== "listening";
        // Cancelado no meio do briefing: os cards já falados ficam na fileira
        if (msg.state === "idle") {
          setBriefing((b) => (b && b.phase === "running"
            ? (b.cards.length ? { ...b, phase: "done" } : null)
            : b));
        }
        break;
      case "alarm":
        alarmVezRef.current += 1;
        setAlarm(msg.state === "ringing" ? { id: msg.id, hora: msg.hora, rotulo: msg.rotulo, snooze_minutes: msg.snooze_minutes } : null);
        break;
      case "market_stage": // V9.6.2
        setMarketStage((s) => reduceMarket(s, msg));
        break;
      case "telao": // V9.6.8: os cartões do briefing foram para a segunda tela, ou voltaram dela
        if (msg.tipo === "novidade") {
          setVoo((v) => (msg.animado ? { lado: msg.lado, id: (v?.id || 0) + 1 } : v));
          break;
        }
        if (msg.motivo === "fim") setBriefing(null);
        setTelao(msg.na_tela ? msg : msg.motivo === "fechado" ? { ...msg, na_tela: false } : null);
        break;
      case "briefing_start":
        setBriefing({
          phase: "running",
          mode: msg.mode || "morning", // "evening" = fechamento do "boa noite"
          title: msg.title,
          tabs: msg.tabs || [],
          greeting: msg.greeting,
          opening: msg.opening,
          opening_sub: msg.opening_sub,
          speech: msg.text || "",
          index: -1,
          total: msg.total || 0,
          plan: msg.plan || [], // pauta inteira desde a saudação
          current: null,
          cards: [],
        });
        if (msg.text) setResponse(msg.text); // Canal Ativo ao vivo: cada parte entra como mensagem
        break;
      case "briefing_step":
        setBriefing((b) => (b ? {
          ...b,
          index: msg.index,
          total: msg.total,
          activeTab: msg.tab,
          progress: msg.progress,
          speech: msg.text || "",
          current: msg.card,
          cards: [...b.cards, msg.card],
        } : b));
        if (msg.text) setResponse(msg.text);
        break;
      case "briefing_end":
        setBriefing((b) => ({
          ...(b || {}),
          phase: "done",
          cards: msg.cards || [],
          readiness: msg.readiness,
          closing: msg.closing,
        }));
        break;
      case "chat_cleared": // V6.5.16: apagaram a conversa em outro aparelho
        window.dispatchEvent(new CustomEvent("jarvis-chat-clear", { detail: { scope: msg.scope } }));
        break;
      case "browser_choice": // V6.5.11
        setBrowserChoice(Array.isArray(msg.browsers) ? msg.browsers : []);
        break;
      case "browser_choice_done":
        setBrowserChoice(null);
        break;
      case "speech_stop": // V6.5.3: pular/cancelar também cala a voz deste aparelho
        stopSpeech(msg.say_id || null);
        break;
      case "speak_on_device":
        // V5.7: a resposta a um pedido DESTE aparelho: a voz toca aqui (o PC ficou em silêncio)
        if (msg.client_id && msg.client_id === clientId() && msg.text) enqueueHere(msg.text, msg.say_id, Boolean(msg.alto));
        break;
      case "diario_saude": // V9.6.3 (Baymax): o aviso não traz dado nenhum; a janela busca o que mostra
        if (screenRef.current === "main" && abreAqui(msg, clientId(), BACKEND_ON_THIS_PC)) setSaudeAba(msg.aba);
        break;
      case "ingles": // V9.6.3: o microfone ouve em inglês só a resposta do desafio, e volta sozinho ao português
        clearTimeout(englishTimerRef.current);
        micLangRef.current = msg.aberto ? "en-US" : "";
        if (msg.aberto) englishTimerRef.current = setTimeout(() => { micLangRef.current = ""; }, (msg.segundos || 180) * 1000);
        break;
      case "reminder_due": // V9.5.6: lembrete venceu: aviso que fica na tela até OK/ADIAR, com sinal
        if (!msg.mudo) soundManager.playAlert(); // V9.6.3: na partida e na gravação, sem som
        setRemindersDue((list) => [...list.filter((r) => r.id !== msg.id || msg.id == null),
          { key: `${msg.id ?? "x"}-${Date.now()}`, id: msg.id, texto: msg.texto, hora: msg.hora, atrasado: msg.atrasado }].slice(-5));
        break;
      case "update_soon": // V9.4.1: versão nova chegando (aviso com contagem; ADIAR / ATUALIZAR AGORA)
        if (msg.cancelled) {
          setUpdateSoon(null);
          if (msg.error) setNotice(`Atualização automática: ${msg.error}`);
        } else {
          setUpdateSoon({ version: msg.version, until: Date.now() + (msg.in_s || 120) * 1000, notes: msg.notes || [] });
        }
        break;
      case "update_started": // V9.4.1: a atualização automática começou: a central acompanha e volta sozinha
        setUpdateSoon(null);
        if (!IS_JARVIS_APP) followRestartRef.current({ ...msg, status: "restarting" });
        break;
      case "open_panel":
        // V8.11: uma Skill pediu para abrir um painel (ex.: "quais são suas habilidades?" abre a aba ⚡ da Central)
        if (msg.panel === "agents" && (!msg.client_id || msg.client_id === clientId())) {
          window.dispatchEvent(new CustomEvent("jarvis-open-agents", { detail: { agent: msg.agent || "mercado" } }));
        }
        if (msg.panel === "celular" && (msg.client_id ? msg.client_id === clientId() : !TELA_REMOTA)) setShowNetworkQr("passos"); // V9.6.5
        if (msg.panel === "calendario" && (msg.client_id ? msg.client_id === clientId() : !TELA_REMOTA) && screenRef.current === "main") setCalendario({ vista: msg.vista, dia: msg.dia }); // V9.6.5
        if (msg.panel === "security") setSecurity({ initial: null, at: Date.now() }); // V9.3
        if (msg.panel === "spotify" && (!msg.client_id || msg.client_id === clientId())) {
          window.dispatchEvent(new CustomEvent("jarvis-open-spotify", { detail: { view: msg.view } })); // V9.6.2
        }
        break;
      case "agent":
        // V6.8: sub-agente trabalhando ("🧭 Agente de rotas: rota para o trabalho")
        if (msg.label) setNotice(`${msg.icon || "🤖"} ${msg.label}: ${msg.text || ""}`);
        break;
      case "open_url":
        // V6.8: o agente abriu algo (Google Maps, YouTube) para ESTE aparelho
        if (msg.url && msg.client_id && msg.client_id === clientId()) openOnThisDevice(msg.url);
        break;
      case "speak_everywhere":
        // V6.7.1: aviso para todos (timer, lembrete, "avisa em todos os aparelhos"): fala também aqui,
        // nos aparelhos que não são o PC (o PC já falou na caixa de som dele)
        if (msg.text && !BACKEND_ON_THIS_PC && voiceHere()) enqueueHere(msg.text, null, Boolean(msg.alto));
        break;
      case "countdowns":
        setCountdowns(Array.isArray(msg.items) ? msg.items : []); // V5.6: widget de contagem regressiva
        break;
      case "desk_missions": // V8.12.5: missão concluída no PC: o painel da central e o Modo Desk atualizam na hora
        window.dispatchEvent(new CustomEvent("jarvis-desk-missions", { detail: msg.data || null }));
        break;
      case "devices": {
        // V5.5: aparelhos conectados; avisa quando um celular acaba de entrar
        const items = Array.isArray(msg.items) ? msg.items : [];
        const before = new Set((devicesRef.current || []).map((dv) => `${dv.kind}|${dv.ip}|${dv.name}`));
        const fresh = items.filter((dv) => dv.kind !== "pc" && !before.has(`${dv.kind}|${dv.ip}|${dv.name}`));
        if (devicesRef.current !== null && fresh.length && !IS_JARVIS_APP) setNotice(`📱 Conectado: ${fresh[0].name}`);
        devicesRef.current = items;
        setDevices(items);
        break;
      }
      case "familia": // V9.6.3: mudou o que é da casa; a tela busca de novo
        window.dispatchEvent(new Event("jarvis-familia"));
        break;
      case "access_state":
        setAccessInfo(msg);
        break;
      case "face_scan_start":
        setFaceScan({ status: "scanning", phase: "searching", mode: msg.mode, frame: null });
        break;
      case "face_scan_stage": // V9.6.2: etapa real antes do vídeo (preparando o reconhecimento / ligando a câmera)
        setFaceScan((prev) => applyScanStage(prev, msg));
        break;
      case "face_frame":
        setFaceScan((prev) => ({
          ...prev,
          status: prev.status === "idle" ? "scanning" : prev.status,
          frame: msg.jpeg,
          box: msg.box,
          score: msg.score,
          threshold: msg.threshold,
          phase: msg.phase,
          mode: msg.mode,
        }));
        break;
      case "face_card": // V9.6.2: cartão "sobre você" (o PC só manda quando o rosto é o do dono)
        setFaceScan((prev) => (prev.status === "idle" ? prev : { ...prev, me: msg.card || null }));
        if (msg.mode === "recheck" && relockStateRef.current?.recheckOpen) {
          clearTimeout(recheckTimerRef.current); // dá tempo de ler; fechou o painel, o cartão vai junto
          recheckTimerRef.current = setTimeout(() => {
            setRecheckOpen(false);
            setFaceScan({ status: "idle" });
          }, recheckCloseMs({ me: msg.card }));
        }
        break;
      case "face_scan_end":
        setFaceScan((prev) => ({
          ...prev,
          status: msg.verified ? "verified" : "failed",
          phase: msg.verified ? "verified" : "failed",
          error: msg.error ? "Câmera indisponível." : prev.error,
        }));
        break;
      case "sentinel_reply":
        setSentinelReply(msg.text || "");
        if (screenRef.current === "guest") { setGuestReply(msg.text || ""); setGuestCards([]); } // V9.6.3: a resposta ao pedido por voz também aparece
        break;
      case "water_updated":
        // Mantém o texto da resposta igual ao cartão de água (seção 18)
        if (msg.data && responseCardsRef.current.some((c) => c.type === "water")) {
          setResponse(statusSentence(msg.data));
        }
        break;
      case "notice":
        window.dispatchEvent(new CustomEvent("jarvis_notice", { detail: msg.text || "" }));
        break;
      case "step":
        setSteps((prev) => ({ ...prev, [msg.step]: msg.status }));
        break;
      case "doing": // V9.1.2: o que ele está fazendo (aparece embaixo de PROCESSANDO)
        setDoing(msg.text || "");
        break;
      case "response":
        // V8.13: a final substitui o texto ao vivo; se ele já estava todo na tela, não é "digitado" de novo
        if (streamRef.current.text) markStreamed(streamRef.current.text);
        setStream(EMPTY_STREAM);
        if (screenRef.current === "guest") { // V9.6.3: resposta de quem mostrou o rosto: aparece aqui e some sozinha
          setGuestReply(msg.text || "");
          setGuestCards(msg.cards || []);
          break;
        }
        setResponse(msg.text);
        setResponseCards(msg.cards || []);
        if (msg.local) flashOrb("success"); // ação local concluída (timer, água, protocolo...)
        const deepCardWs = (msg.cards || []).find((c) => c.type === "deep_search");
        if (deepCardWs) {
          setDeepSearchData(deepCardWs.data);
        }
        if ((msg.cards || []).some((c) => c.type === "open_logs")) {
          setShowLogReport(true);
        }
        const promptCardWs = (msg.cards || []).find((c) => c.type === "search_mode_prompt");
        if (promptCardWs) {
          setSearchModePromptData(promptCardWs.data);
        }
        if ((msg.cards || []).some((c) => c.type === "water" && c.open_panel)) {
          openWaterPanelRef.current();
        }
        if (scanFromCards(msg.cards)) openPcScan(scanFromCards(msg.cards));
        break;
      case "response_cards": // V7.2: cartões (clima, notícias…) que chegam depois da resposta já falada
        setResponse((current) => {
          if (current === msg.text) setResponseCards(msg.cards || []);
          return current;
        });
        break;
      case "error":
        setStream(EMPTY_STREAM);
        setError(msg.message);
        flashOrb("error");
        break;
      case "alert": // aviso de timer/lembrete
        setUserText("");
        setError("");
        setResponse(msg.text);
        if (Array.isArray(msg.cards)) setResponseCards(msg.cards); // V9.6.3: a sugestão de rotina traz a prévia
        break;
      case "desempenho": // V9.6.3: modo leve ligou ou desligou no PC
        desempenhoDoPc(msg.data);
        break;
      case "prefs_updated":
        // V9.6.2: "só me ouça quando eu chamar Jarvis" / "Jarvis, para de ouvir"
        if (typeof msg.mic_mode === "string") setAppPrefs((p) => ({ ...p, mic_mode: msg.mic_mode }));
        // V9.4: "deixa o clima sempre na tela de bloqueio" / "coloca meu avatar": o bloqueio muda na hora, com animação
        if (Array.isArray(msg.lock_cards)) setAppPrefs((p) => ({ ...p, lock_cards: msg.lock_cards }));
        if (msg.lock_clock_style) setAppPrefs((p) => ({ ...p, lock_clock_style: msg.lock_clock_style }));
        if (typeof msg.lock_avatar_enabled === "boolean") setAppPrefs((p) => ({ ...p, lock_avatar_enabled: msg.lock_avatar_enabled }));
        // V9.6.2: Modo Fã ligado/desligado, sessão nova ou checklist marcado por voz: relógio e bloqueio mudam na hora
        if (msg.modo_fa && typeof msg.modo_fa === "object") setAppPrefs((p) => ({ ...p, modo_fa: msg.modo_fa }));
        if (msg.modo_gamer && typeof msg.modo_gamer === "object") setAppPrefs((p) => ({ ...p, modo_gamer: msg.modo_gamer })); // V9.6.3
        if (msg.festas && typeof msg.festas === "object") setAppPrefs((p) => ({ ...p, festas: msg.festas })); // V9.6.4

        if (msg.fan_mode_enabled !== undefined && (msg.fan_team || !msg.fan_mode_enabled)) {
          const enabled = Boolean(msg.fan_mode_enabled);
          const team = msg.fan_team || fanTeam;
          setFanModeEnabled(enabled);
          setFanTeam(team);
          applyFanMode(enabled, team);
        }
        if (msg.notice) setNotice(msg.notice); // V4.4: "Hoje tem Palmeiras... Modo Torcedor ativado."
        break;
      case "fan_goal": // V4.4: placar ao vivo mudou
        setFanEvent({ kind: msg.kind, text: msg.text, match: msg.match });
        if (msg.kind === "goal") soundManager.playSuccess();
        break;
      case "fan_moment": // V4.4: intervalo e fim de jogo (uma vez cada)
        setFanEvent({ kind: msg.kind, text: msg.text, match: msg.match });
        break;
      case "notifications": // 4.2: central de notificações (experimental)
        setNotifItems(msg.items || []);
        break;
      case "fan_shout":
        setResponse(msg.text || "AVANTE PALESTRA!");
        setFanEvent({ kind: "shout", text: msg.text });
        break;
      default:
        break;
    }
  };
  useJarvisSocket({
    onMessage: handleSocketMessage,
    onConnectedChange: (isConnected) => {
      connectedRef.current = isConnected;
      setConnected(isConnected);
    },
  });

  const autoArmTimerRef = useRef(null);
  const armAuto = useCallback((ms) => {
    clearTimeout(autoArmTimerRef.current);
    setAutoArmed(ms === 0);
    if (ms > 0) autoArmTimerRef.current = setTimeout(() => setAutoArmed(true), ms);
  }, []);
  useEffect(() => () => clearTimeout(autoArmTimerRef.current), []);

  // ---- Verificação facial ----
  // mode "login": tela de bloqueio. mode "recheck": reverificação com a central aberta (seção 16).
  // trigger: "button" | "auto" | "wake" | "key" (só para o registro de tentativas).
  const scanVezRef = useRef(0);
  const recusou = useCallback(({ erro, message }) => { // V9.6.3: a palavra de erro aparece com o teclado do PIN aberto ou fechado
    setPinState((cur) => ({ ...cur, busy: false }));
    if (screenRef.current !== "lock" || entradaRef.current.entrou) return; // já entrou: a recusa atrasada não mexe na tela
    setPinState((cur) => ({ ...cur, erro, message }));
    setLockMotivo({ motivo: erro === "falhou" ? "" : erro, quieto: false });
    setLockMessage(message);
    setLockPhase((p) => (["pin", "scanning", "verified"].includes(p) ? p : "failed"));
  }, []);
  // V9.6.3: quem está tentando entrar agora. lendo: a leitura do rosto que vale; pin: PINs ou digitais esperando resposta;
  // entrou: a entrada valeu; travar: o rosto cancelado confirmou e o PC precisa voltar a bloquear.
  const entradaRef = useRef({ lendo: 0, pin: 0, entrou: false, travar: false, rodando: false, pedido: null });
  const travarDeNovo = useCallback(async () => {
    const e = entradaRef.current;
    if (e.rodando) return;
    e.rodando = true;
    try {
      for (const espera of [0, 500, 1500, 3000]) {
        if (espera) await new Promise((r) => setTimeout(r, espera));
        e.travar = !e.entrou;
        if (e.entrou || e.lendo || e.pin) return; // entrou de verdade: fica aberta. Tentando entrar: resolve quando a resposta chegar
        e.pedido = api("/api/access/lock", { method: "POST", timeout: 5000 });
        const ok = await e.pedido.then((s) => { setAccessInfo(s); return true; }, () => false);
        e.pedido = null;
        if (ok) { e.travar = false; return; }
      }
    } finally {
      e.rodando = false;
    }
    recusou({ erro: "aberta", message: "O PC pode ter ficado aberto. Entre e bloqueie de novo." });
  }, [recusou]);
  /** A resposta de uma tentativa de entrar chegou. `campo`: "lendo" ou "pin". */
  const fechaTentativa = useCallback((campo, valeu) => {
    const e = entradaRef.current;
    e[campo] = campo === "pin" ? Math.max(0, e.pin - 1) : 0;
    if (valeu && !pinResetRef.current) Object.assign(e, { entrou: true, travar: false });
    else if (e.travar) travarDeNovo();
  }, [travarDeNovo]);
  const cancelScan = useCallback(() => { // V9.6.3: câmera travada ou engano: volta a BLOQUEADO na hora, com ou sem PIN
    scanVezRef.current += 1;
    entradaRef.current.lendo = 0;
    setFaceScan({ status: "idle" });
    setLockMessage("");
    setLockPhase("ready");
  }, []);
  const verify = useCallback(async ({ mode = "login", trigger = "button", key = "" } = {}) => {
    // V9.4: com a tecla de acesso ligada, voz, clique e a verificação rápida ao abrir não ligam a câmera
    if (mode === "login" && lockKeyRef.current && trigger !== "key") {
      setScreen("lock");
      setLockPhase((ph) => (ph === "scanning" || ph === "verified" ? ph : "ready"));
      setLockMessage("");
      setKeyShake((n) => n + 1);
      return;
    }
    const body = JSON.stringify({ mode, trigger, key });
    if (mode === "recheck") {
      clearTimeout(recheckTimerRef.current);
      setRecheckOpen(true);
      setFaceScan({ status: "scanning", phase: "searching", mode: "recheck", frame: null });
      try {
        const data = await api("/api/auth/verify", { method: "POST", body });
        setFaceScan((prev) => ({ ...prev, status: data.verified ? "verified" : "failed", phase: data.verified ? "verified" : "failed" }));
      } catch (err) {
        if (err.status === 409) { // ocupado: ignora sem erro na tela
          setRecheckOpen(false);
          setFaceScan({ status: "idle" });
          return;
        }
        setFaceScan((prev) => ({ ...prev, status: "failed", phase: "failed", error: err.message }));
      }
      recheckTimerRef.current = setTimeout(() => {
        setRecheckOpen(false);
        setFaceScan({ status: "idle" });
      }, 3000);
      return;
    }

    if (TELA_REMOTA) { // V9.6.3 (mobile): daqui a câmera da casa não liga; sem PIN, a entrada é no PC
      setScreen("lock");
      setLockPhase("ready");
      setLockMessage(recadoPin(null));
      const st = await api("/api/auth/pin/status").catch(() => null);
      if (st) {
        setHasPin(Boolean(st.has_pin));
        setLockMessage((m) => (m === recadoPin(null) ? recadoPin(Boolean(st.has_pin)) : m)); // não troca um recado mais novo
      }
      return;
    }
    const vez = ++scanVezRef.current;
    entradaRef.current.lendo = vez;
    setScreen("lock");
    setLockPhase("scanning");
    setLockMessage("");
    setFaceScan({ status: "scanning", phase: "searching", mode: "login", frame: null });
    // V9.6.3: a resposta vira estado por regras puras (utils/bloqueio.js). Quem abriu o PIN no meio da leitura continua
    // nele: só o rosto confirmado tira de lá.
    const mostrar = (r) => {
      if (vez !== scanVezRef.current) { // V9.6.3: a pessoa cancelou. Se o rosto confirmar depois, o PC volta a bloquear
        if (r.phase === "verified") travarDeNovo(); // menos se, depois do cancelamento, alguém entrou de verdade
        return;
      }
      const jaEntrou = entradaRef.current.entrou;
      fechaTentativa("lendo", r.phase === "verified");
      if (r.phase !== "verified" && (jaEntrou || lockPhaseRef.current === "pin")) {
        setFaceScan({ status: "idle" });
        return;
      }
      setLockMotivo({ motivo: r.motivo, quieto: trigger === "auto" });
      if (r.phase === "pin") {
        setPinState((cur) => ({ ...cur, busy: false, erro: "", initial: "", message: r.message }));
        setLockMessage("");
      } else setLockMessage(r.message);
      if (r.phase !== "verified") setFaceScan({ status: "idle" });
      setLockPhase(r.phase);
    };
    const apply = (data) => {
      const r = depoisDoRosto(data, { trigger, hasPin: hasPinRef.current, semRosto: semRostoRef.current });
      if (vez !== scanVezRef.current) { mostrar(r); return; }
      semRostoRef.current = r.semRosto;
      if (data.verified) setName(data.name ?? "");
      mostrar(r);
      armAuto(r.rearmar);
    };
    const falhou = (err) => mostrar(depoisDoErro(err, { trigger, hasPin: hasPinRef.current }));
    try {
      await entradaRef.current.pedido?.catch(() => {}); // o bloqueio que está a caminho chega antes desta leitura
      apply(await api("/api/auth/verify", { method: "POST", body }));
    } catch (err) {
      if (vez !== scanVezRef.current) return; // cancelada: não tenta de novo
      if (err.message && err.message.includes("ocupado")) {
        try {
          await api("/api/cancel", { method: "POST" });
          await new Promise((r) => setTimeout(r, 600));
          apply(await api("/api/auth/verify", { method: "POST", body }));
        } catch (retryErr) {
          falhou(retryErr);
        }
        return;
      }
      falhou(err);
    }
  }, [armAuto, fechaTentativa, travarDeNovo]);

  useEffect(() => {
    if (!autoArmed || screen !== "lock") return undefined;
    const go = (e) => {
      setAutoArmed(false);
      if (document.querySelector(".bl-menu")) { armAuto(3000); return; } // V9.6.3: com o ⚙ Mais aberto, a câmera espera (o menu sumia da mão)
      if (mexeuChamaRosto(e, { phase: lockPhaseRef.current, hasPin: hasPinRef.current, keyGate: lockKeyRef.current })) verify({ trigger: "auto" });
    };
    const events = ["pointermove", "keydown"];
    events.forEach((ev) => window.addEventListener(ev, go, { once: true, passive: true }));
    return () => events.forEach((ev) => window.removeEventListener(ev, go));
  }, [autoArmed, screen, verify, armAuto]);

  const loadPinStatus = useCallback(() => api("/api/auth/pin/status")
    .then((d) => {
      setHasPin(Boolean(d.has_pin));
      setPinState((cur) => ({ ...cur, lockedUntil: d.locked_until || null, erro: d.locked_until ? "bloqueado" : cur.erro }));
    })
    .catch(() => {}), []);

  // ---- Ao abrir/atualizar a página (F5): carrega o perfil e verifica ----
  const boot = useCallback(async () => {
    setBootError("");
    const afterUpdate = consumeUpdateReload(); // V9.4.5: consome a marca logo no começo (vale uma abertura só)
    try {
      const profile = await api("/api/profile", { timeout: 10_000 });
      // V8.12.3: guarda se este PC está no "sempre ligado" (a tela de reconectar mostra quando ele cair)
      api("/api/health", { timeout: 5000 }).then((h) => {
        if (typeof h?.always_on === "boolean") rememberAlwaysOn(h.always_on);
        rememberStartup(h?.startup); // V9.4.1: quanto a última subida levou (aparece na tela de reconexão)
      }).catch(() => {});
      setName(profile.name ?? "");
      setHasPhoto(Boolean(profile.has_photo));
      if (profile.access) setAccessInfo(profile.access);
      // V5.2: já entrou aqui há pouco e o JARVIS do PC continua liberado (F5, nova aba, site):
      // reabre direto na central, sem bloqueio nem verificação de novo. O backend é quem decide.
      // V9.6.8: e decide mesmo: o prazo da sessão é contado lá (antes, só aqui). Sem o sim dele, passa pelo bloqueio. Sem resposta
      // nenhuma, não é um "não": tenta de novo pela tela de reconexão, em vez de trancar um PC que está liberado.
      if (profile.has_photo && canResumeSession(profile.access, { nestePc: BACKEND_ON_THIS_PC && !TELA_REMOTA })) {
        const volta = await api("/api/access/retomar", { method: "POST", timeout: 8000 }).catch((e) => { if (!e.status) throw e; return null; });
        if (volta?.access) setAccessInfo(volta.access);
        if (volta?.pode) {
          wakeHandledRef.current = true;
          loadPinStatus();
          enterMainRef.current(undefined, { resume: true, semLeitura: true });
          return;
        }
      }
      if (profile.has_photo) {
        // A tela de bloqueio visível significa central bloqueada também no backend.
        // Só no próprio PC: abrir o painel pelo celular (modo rede) não derruba a sessão do computador.
        // V9.6.8: liberado, quem bloqueia é o próprio PC, ao negar a volta ali em cima
        if (BACKEND_ON_THIS_PC && !TELA_REMOTA && profile.access?.state !== "unlocked") {
          api("/api/access/lock", { method: "POST" }).then(setAccessInfo).catch(() => {});
        }
        loadPinStatus();
        setLockPhase("ready");
        setLockMessage("");
        setScreen("lock");
        // Verificação rápida: ao abrir (pelo site ou no PC), já lê o rosto uma vez.
        // É você: entra direto na sua central. Não é: a tela oferece criar um perfil novo.
        // No app do celular a câmera seria a do PC, então lá continua pelo PIN.
        // V9.4.5: recarregou por atualização: o bloqueio fica pronto, sem ligar a câmera sozinho
        if (afterUpdate) wakeHandledRef.current = true;
        if (!wakeHandledRef.current && !TELA_REMOTA) {
          wakeHandledRef.current = true;
          verify({ trigger: "auto" }); // V9.6.3: "auto" só liga a câmera com alguém mexendo no PC
        }
      }
      else setScreen("enroll");
    } catch (err) {
      setBootError(err.message);
      setBootOffline(!err.status);
      setScreen("boot");
      // V6.6: no celular, PC desligado = modo nuvem direto (no PC, a tela oferece o botão)
      if (!err.status && isPhone()) setCloudMode(true);
    }
  }, [verify, loadPinStatus]);

  useEffect(() => {
    if (bootedRef.current) return; // evita rodar duas vezes no modo de desenvolvimento
    bootedRef.current = true;
    if (cloudRequested()) {
      // aberto pelo app já no modo nuvem: não espera o PC (ele confere o PC por conta própria)
      setBootError("O JARVIS do PC não respondeu.");
      setBootOffline(true);
      return;
    }
    boot();
  }, [boot]);

  // Backend do PC desligado: confere sozinho e, quando ele responder, continua (sem piscar a tela).
  // V5.2: a cada 2 s no começo e a cada 5 s depois de 2 min; confere NA HORA quando a aba volta ao foco,
  // quando a rede volta ou quando o celular/PC acorda (é quando o usuário acabou de ligar o JARVIS).
  const offlineRef = useRef(null); // V8.12.3: { since, attempts } não zeram quando o usuário toca TENTAR AGORA
  useEffect(() => {
    if (screen !== "boot") offlineRef.current = null;
    if (screen !== "boot" || !bootError || !bootOffline) return undefined;
    let alive = true;
    let timer;
    let checking = false;
    if (!offlineRef.current) offlineRef.current = { since: Date.now(), attempts: 0 };
    const offline = offlineRef.current;
    const started = offline.since;
    const check = async () => {
      if (!alive || checking) return;
      checking = true;
      offline.attempts += 1;
      setProbe((p) => ({ ...(p || { since: started }), attempts: offline.attempts, checking: true }));
      try {
        const ctrl = new AbortController();
        const abort = setTimeout(() => ctrl.abort(), 4000);
        const res = await fetch(`${API_URL}/api/health`, { cache: "no-store", signal: ctrl.signal });
        clearTimeout(abort);
        if (res.ok && alive) {
          try {
            const h = await res.json();
            if (typeof h?.always_on === "boolean") rememberAlwaysOn(h.always_on);
            rememberStartup(h?.startup);
          } catch {
            /* resposta sem JSON: entra mesmo assim */
          }
          alive = false;
          clearTimeout(timer);
          setCloudMode(false);
          boot();
          return;
        }
      } catch {
        // ainda desligado
      } finally {
        checking = false;
      }
      if (alive) schedule();
    };
    const schedule = () => {
      clearTimeout(timer);
      const wait = Date.now() - started > 120_000 ? 5000 : 2000;
      const lastAt = Date.now();
      setProbe({ since: started, attempts: offline.attempts, lastAt, nextAt: lastAt + wait, checking: false });
      timer = setTimeout(check, wait);
    };
    const now = () => {
      if (document.visibilityState === "visible") check();
    };
    schedule();
    window.addEventListener("focus", now);
    window.addEventListener("online", now);
    document.addEventListener("visibilitychange", now);
    return () => {
      alive = false;
      clearTimeout(timer);
      window.removeEventListener("focus", now);
      window.removeEventListener("online", now);
      document.removeEventListener("visibilitychange", now);
    };
  }, [screen, bootError, bootOffline, boot]);

  // O navegador não avisa se o atalho jarvis:// existe. Truque: quando ele existe, abre a pergunta
  // "Abrir Iniciar JARVIS?" ou a janela do programa, e esta página perde o foco. Sem isso em ~2,5 s,
  // o atalho não está instalado neste PC e a tela explica como instalar (em vez de "não acontecer nada").
  // V5.2.1: o Chrome novo pergunta "Abrir …?" num quadro DENTRO da página, sem tirar o foco dela.
  // Então não dá para concluir "atalho não instalado" em 2,5 s (a pergunta ainda está esperando o clique).
  // Agora: logo depois do toque, a tela pede para clicar em "Abrir"; se a janela perder o foco, está ligando;
  // só depois de 30 s sem o JARVIS responder aparece a ajuda de instalar o atalho.
  const launchTimerRef = useRef(null);
  // V9.5.3: launchJarvis("atualizar") = ⟳ ATUALIZAR E LIGAR (o PC baixa a versão nova antes de ligar)
  const launchJarvis = useCallback((mode = "") => {
    clearTimeout(launchTimerRef.current);
    setLaunchState("trying");
    let opened = false;
    const onBlur = () => {
      opened = true;
      markLauncherWorks(); // o atalho existe aqui
      setLaunchState("opening");
    };
    window.addEventListener("blur", onBlur, { once: true });
    window.location.href = mode === "atualizar" ? "jarvis://atualizar" : "jarvis://iniciar";
    setTimeout(() => {
      if (!opened) setLaunchState(launcherWorks() ? "opening" : "asked");
    }, 1200);
    launchTimerRef.current = setTimeout(() => {
      window.removeEventListener("blur", onBlur);
      if (screenRef.current === "boot") setLaunchState("missing");
    }, 30_000);
  }, []);
  useEffect(() => () => clearTimeout(launchTimerRef.current), []);

  // V6.7.2: tem versão nova? O PC confere a branch no GitHub (a cada 30 min aqui; ele guarda 15 min) e a
  // central mostra a bolinha com o número no botão ATUALIZAR (bloqueio e topo da central). Só no PC.
  const [updateInfo, setUpdateInfo] = useState(null);
  const canSelfUpdate = BACKEND_ON_THIS_PC && !IS_JARVIS_APP && !cloudActive;
  const updateScreen = screen === "lock" || screen === "main";
  const updateJarvisRef = useRef(null);
  const autoOnOpenRef = useRef(false); // V8.11: a atualização ao abrir roda no máximo uma vez por página aberta
  useEffect(() => {
    if (!canSelfUpdate || !updateScreen) return undefined;
    let alive = true;
    // V8.11: a 1ª conferência ao abrir a central vai até o GitHub na hora (force) e, com versão nova, já atualiza
    const check = (first = false) => api(`/api/system/update/status${first && !autoOnOpenRef.current ? "?force=true" : ""}`, { timeout: 60_000 })
      .then((info) => {
        if (!alive) return;
        setUpdateInfo(info);
        if (info?.notice?.version && info.notice.at) { // V9.4.1: abriu no meio da contagem
          const until = info.notice.at * 1000 + (info.notice.in_s || 120) * 1000;
          if (until > Date.now()) setUpdateSoon({ version: info.notice.version, until, notes: info.notice.notes || [] });
        }
        if (first && !autoOnOpenRef.current && shouldAutoUpdateOnOpen(info, readAutoUpdateAttempt())) {
          autoOnOpenRef.current = true;
          markAutoUpdateAttempt(info);
          updateJarvisRef.current?.(`Versão nova${info.latest ? ` (${info.latest})` : ""} encontrada: atualizando antes de começar…`);
        }
      })
      .catch(() => {});
    check(true);
    const t = setInterval(check, 30 * 60 * 1000);
    // "Verificar atualizações" (Ajustes) atualiza a bolinha na hora
    const onManual = (e) => {
      const d = e.detail || {};
      if (typeof d.updateAvailable === "boolean") {
        setUpdateInfo({ available: d.updateAvailable, count: d.count || 0, latest: d.latestVersion, current: d.currentVersion, notes: (d.notes || "").split("\n").filter(Boolean) });
      }
    };
    window.addEventListener("jarvis-update-check", onManual);
    return () => {
      alive = false;
      clearInterval(t);
      window.removeEventListener("jarvis-update-check", onManual);
    };
  }, [canSelfUpdate, updateScreen]);

  // Botão ATUALIZAR (tela de bloqueio): baixa a versão nova, o JARVIS avisa por voz e reinicia.
  // A tela espera o backend novo subir (boot_id diferente) e recarrega a página com a versão nova.
  // V6.1: barra 0–100% por etapa real: baixar (até 30) -> aviso por voz (até 50) -> reiniciando (até 85)
  // -> versão nova no ar (95) -> recarregando (100)
  const updateJarvis = useCallback(async (firstMessage) => {
    // V8.11: firstMessage = texto da atualização ao abrir (quando vem de um clique, chega o evento: ignora)
    const opening = typeof firstMessage === "string" ? firstMessage : "";
    // V9.4.1: se der errado, volta para a MESMA tela (antes jogava para o bloqueio, e parecia que nada funcionava)
    const backTo = screenRef.current === "boot" ? "lock" : screenRef.current;
    setUpdating({ message: opening || "Baixando a versão mais nova…", stage: "Baixando", target: 30 });
    setScreen("boot");
    let res;
    try {
      res = await api("/api/system/update", { method: "POST", body: JSON.stringify({ confirm: true }), timeout: 150_000 });
    } catch (err) {
      setUpdating(null);
      setScreen(backTo);
      setNotice(`Não consegui atualizar: ${err.message}`);
      if (backTo === "lock") setLockMessage(err.message);
      return;
    }
    if (res.status !== "restarting") {
      setUpdating(null);
      setScreen(backTo);
      setNotice(res.message || "Não consegui atualizar.");
      if (backTo === "lock") {
        setLockPhase("failed");
        setLockMessage(res.message || "Não consegui atualizar.");
      }
      return;
    }
    followRestartRef.current(res);
  }, []);
  const followRestartRef = useRef(() => {});
  // Acompanha o reinício até a versão nova responder e recarrega a página (botão e, V9.4.1, atualização automática)
  followRestartRef.current = (res) => {
    setScreen("boot");
    const base = res.changed ? `Versão nova baixada (${res.after}).` : "Já estava na versão mais nova.";
    // V8.1.7: a tela mostra as etapas de verdade (o PC conta em /api/system/update/progress)
    // V8.12.2: versao_nova e destaques (do CHANGELOG baixado) para a tela mostrar "8.12.1 → 8.12.2" e o que há de novo
    const info = { antes: res.before, depois: res.after, changed: res.changed, notas: [], versao: res.versao_nova || "", destaques: res.destaques || [] };
    setUpdating({ message: `${base} Preparando o reinício…`, stage: "Preparando", target: 45, etapa: "baixado", info });
    const oldBoot = res.boot_id;
    const started = Date.now();
    let wentDown = false;
    const STEP = { baixado: ["Preparando", 45], interface: ["Montando a interface nova", 65], reiniciando: ["Reiniciando", 82] };
    const poll = setInterval(async () => {
      try {
        const r = await fetch(`${API_URL}/api/health`, { cache: "no-store" });
        const h = await r.json();
        if (h.boot_id && h.boot_id !== oldBoot) {
          clearInterval(poll);
          setUpdating((u) => ({ ...u, message: "Versão nova no ar. Carregando a central…", stage: "Pronto", target: 100, etapa: "pronto" }));
          setTimeout(() => reloadAfterUpdate(), 900); // pega também a interface nova
          return;
        }
        if (!wentDown) {
          const p = await api("/api/system/update/progress", { timeout: 4000 }).catch(() => null);
          if (p && STEP[p.etapa]) {
            const [stage, target] = STEP[p.etapa];
            setUpdating((u) => ({ ...u, message: p.detalhe || u.message, stage, target, etapa: p.etapa,
              info: { ...u.info, notas: p.notas?.length ? p.notas : u.info?.notas || [],
                versao: p.versao_nova || u.info?.versao || "", destaques: p.destaques?.length ? p.destaques : u.info?.destaques || [] } }));
          }
        }
      } catch {
        // reiniciando: o backend some por alguns segundos
        if (!wentDown) {
          wentDown = true;
          setUpdating((u) => ({ ...u, message: "Reiniciando os sistemas…", stage: "Reiniciando", target: 88, etapa: "reiniciando" }));
        }
      }
      if (Date.now() - started > 4 * 60 * 1000) {
        clearInterval(poll);
        setUpdating((u) => ({ ...u, message: "Está demorando mais que o normal. Se não voltar, abra o Iniciar-JARVIS.bat no PC.", slow: true, stage: "Demorando", target: 90 }));
      }
    }, 1000);
  };
  updateJarvisRef.current = updateJarvis; // V8.11: a atualização ao abrir chama por aqui
  const updatePct = useCreepingProgress(updating?.target ?? 0, updating?.target === 100); // no fim, salta para 100

  // V5.7.1: botão ATUALIZAR APP (bloqueio, só no app do celular). O app procura versão nova no PC
  // e responde (evento "jarvis-app-update"); app antigo sem esse recurso: recarrega pelo link
  // jarvis://open, que também confere a atualização.
  const [appUpdateNote, setAppUpdateNote] = useState("");
  const [appUpdatePct, setAppUpdatePct] = useState(null); // V6.1: 0–100 durante o download do APK
  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    const onResult = (e) => {
      const d = e.detail || {};
      // V6.5.2: o app já está em dia: o mesmo botão traz a central mais nova (quase toda
      // atualização é só da central, sem APK) — recarrega a tela, sem baixar nada.
      if (d.status === "latest") {
        setAppUpdateNote(`App em dia (${d.version || "ok"}). Carregando a central mais nova…`);
        setAppUpdatePct(null);
        setTimeout(() => reloadAfterUpdate(), 1500);
        return;
      }
      setAppUpdateNote(d.message || "");
      setAppUpdatePct(typeof d.pct === "number" ? d.pct : d.status === "updating" ? 0 : null);
    };
    window.addEventListener("jarvis-app-update", onResult);
    return () => window.removeEventListener("jarvis-app-update", onResult);
  }, []);
  useEffect(() => {
    if (!appUpdateNote || appUpdateNote.endsWith("…")) return undefined;
    const t = setTimeout(() => setAppUpdateNote(""), 8000);
    return () => clearTimeout(t);
  }, [appUpdateNote]);
  const updateApp = useCallback(() => {
    setAppUpdateNote("Procurando atualização no PC…");
    try {
      if (window.JarvisApp?.checkUpdate) {
        window.JarvisApp.checkUpdate();
        return;
      }
    } catch {
      /* app antigo: cai no link abaixo */
    }
    window.location.href = "jarvis://open";
  }, []);

  // V8.12.1: botão ⟳ ATUALIZAR do topo da central (sempre visível). Devolve a frase curta que o botão mostra.
  const checkAndUpdate = useCallback(async () => {
    const action = updateButtonAction({ canSelfUpdate, isApp: IS_JARVIS_APP });
    if (action === "app") {
      updateApp();
      return "Procurando atualização no PC…";
    }
    if (action === "reload") {
      // site/outro aparelho: a central mais nova vem do servidor do site; o PC só se atualiza pedido nele mesmo
      setTimeout(() => reloadAfterUpdate(), 700);
      return "Carregando a central mais nova…";
    }
    let info;
    try {
      info = await api("/api/system/update/status?force=true", { timeout: 60_000 });
    } catch (err) {
      console.warn("Não consegui conferir a versão:", err);
      return "Não consegui conferir agora. Veja a internet e tente de novo.";
    }
    setUpdateInfo(info);
    const outcome = checkOutcome(info);
    if (outcome === "busy") return "Já está atualizando…";
    if (outcome === "latest") return `Tudo em dia: versão ${info.current || APP_VERSION}.`;
    if (window.confirm(`Atualizar o JARVIS para a versão ${info.latest || "nova"}? Ele baixa a versão nova e reinicia (cerca de 1 minuto).`)) {
      updateJarvis();
      return "";
    }
    return `Versão ${info.latest || "nova"} disponível.`;
  }, [canSelfUpdate, updateApp, updateJarvis]);

  // V6.8.3: "Atualizar agora" do menu do perfil
  useEffect(() => {
    const run = () => (IS_JARVIS_APP ? updateApp() : canSelfUpdate ? updateJarvis() : null);
    window.addEventListener("jarvis-run-update", run);
    return () => window.removeEventListener("jarvis-run-update", run);
  }, [updateApp, updateJarvis, canSelfUpdate]);

  // V5.1: alarme. Ao abrir (ou reconectar), confere se já tem um tocando; os botões chamam o backend.
  useEffect(() => {
    if (screen === "boot") return;
    const vez = ++alarmVezRef.current;
    api("/api/alarms/ringing") // V9.6.3: o "não" pedido antes de o alarme tocar chegava depois e tirava o PARAR da tela
      .then((r) => vez === alarmVezRef.current && setAlarm((cur) => (r.ringing ? cur || { hora: r.hora, rotulo: "", snooze_minutes: r.snooze_minutes } : null)))
      .catch(() => {});
  }, [screen]);
  const stopAlarm = useCallback(() => {
    alarmVezRef.current += 1;
    setAlarm(null);
    api("/api/alarms/stop", { method: "POST" }).catch(() => {});
  }, []);
  const snoozeAlarm = useCallback(() => {
    alarmVezRef.current += 1;
    setAlarm(null);
    api("/api/alarms/snooze", { method: "POST" }).catch(() => {});
  }, []);
  // V9.6.3: fora da central, o alarme toca e para, mas não diz para que é
  const alarmeNaTela = useMemo(() => (alarm && screen !== "main" ? { ...alarm, rotulo: "" } : alarm), [alarm, screen]);
  const alarmOverlay = <AlarmOverlay alarm={alarmeNaTela} onStop={stopAlarm} onSnooze={snoozeAlarm} />;

  // ---- Cadastro da foto de perfil ----
  const saveProfile = async (nameValue, photo) => {
    setSaving(true);
    setEnrollError("");
    try {
      await api("/api/profile", { method: "POST", body: JSON.stringify({ name: nameValue, photo }) });
      setName(nameValue);
      setHasPhoto(true);
      setPhotoVersion(Date.now());
      setSaving(false);
      setLockPhase("ready");
      setLockMessage("");
      setScreen("lock");
    } catch (err) {
      setEnrollError(err.message);
      setSaving(false);
    }
  };

  // V9.6.3: bloquear e entrar passam por aqui: a central abre sempre na tela Hoje, sem a aba, a área limpa ou a janela de antes.
  const fecharJanelas = useCallback(() => {
    clearTimeout(recheckTimerRef.current);
    [setShowSettings, setShowBioScan, setRecheckOpen].forEach((fechar) => fechar(false));
    [setDeviceTest, setUpdateSoon].forEach((fechar) => fechar(null)); // o aviso de versão nova que chegou bloqueado também não fica por cima
    [setLogsOpen, setIdeasOpen, setReminderOpen, setReactorOpen, setPaletteOpen, setShowMonitorPanel, setShowLogReport, setShowNetworkQr,
      setShowSideNav, setGodsEyeOpen, setAgentsOpen, setBrandingOpen, setOptimizerOpen, setDiagOpen, setDesktopDl, setShowMicrophoneSelect, setAudioOpen,
      setZenMode, setShowWidgetWorkspace, setShowAudioWidget, setShowOnboarding, setBioOffer, setPhotoDrag].forEach((fechar) => fechar(false));
    [setNotesOpen, setPhotoWin, setPdfWin, setCrcWin, setPcScan, setSecurity, setHolo, setDeepSearchData, setSearchModePromptData, setCameraWin,
      setScreensTab, setMarketStage, setBriefing, setBriefingAsk, setQuickCard, setBrowserChoice, setShareItem, setAgentLink, setFanEvent, setCalendario].forEach((fechar) => fechar(null));
    setSaudeAba("");
    setActiveSection("chat");
    setFloatingWindows([]);
  }, []);

  // ---- Entrar na tela principal ----
  // options.skipSummary: usado quando há um pedido pendente do Modo Sentinela (executa direto).
  // options.resume (V5.2): reabrindo uma sessão ainda liberada — sem "Em que posso ajudar?" nem resumo.
  const semLeituraRef = useRef(false);
  const enterMain = useCallback(async (selectedMicrophoneId = microphoneId, options = {}) => {
    setMicrophoneId(selectedMicrophoneId);
    if (selectedMicrophoneId) localStorage.setItem("jarvis.microphone.id", selectedMicrophoneId);
    if (!options.semLeitura) rememberLogin(); // V9.6.8: reabrir não conta como entrada nova
    semLeituraRef.current = Boolean(options.semLeitura);
    Object.assign(entradaRef.current, { lendo: 0, entrou: true, travar: false });
    // V5.4: em silêncio: a fala da entrada vem do briefing/saudação abaixo (antes saíam duas falas juntas)
    if (!options.resume) api("/api/enter", { method: "POST", body: JSON.stringify({ silent: true }) }).catch(() => {});
    setSteps({});
    setResponse("");
    setError("");
    setUserText("");
    setSessionStartedAt(Date.now());
    setSessionElapsed(0);
    if (options.resume) setFloatingWindows([]); // motivação, clima, relógio e tarefas agora ficam dentro do HUD
    else fecharJanelas();
    setFaceScan({ status: "idle" });
    setSentinelReply("");
    setScreen("main");
    loadPrefs(); // agora com acesso liberado: widgets, layout e demais preferências
    api("/api/countdowns").then((r) => setCountdowns(r.items || [])).catch(() => {}); // V5.6
    api("/api/network-access").then((data) => setNetworkAccessUrl(data.url ?? "")).catch(() => {});

    const prefsNow = appPrefsRef.current || {};
    const speak = (text) => api("/api/speak", {
      method: "POST",
      body: JSON.stringify({ text }),
    });
    const startIntroMusic = () => {
      if (!prefsNow.silent_mode) api("/api/lock/intro-music", { method: "POST" }).catch(() => {});
    };
    if (options.skipSummary || options.resume) return;

    const timeNow = new Date();
    const todayStr = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(timeNow);

    const lastAccessDate = localStorage.getItem("jarvis_last_access_date");
    const isFirstAccessOfDay = lastAccessDate !== todayStr;
    localStorage.setItem("jarvis_last_access_date", todayStr);

    // V5.4: quem decide é o PC (vale para site, PC e app juntos): 1ª entrada do dia = briefing;
    // 2ª = pergunta UMA vez se repete; depois, só uma saudação curta (sempre diferente). Antes cada
    // navegador tinha a própria memória e o briefing se repetia em cada aparelho.
    const summaryMode = prefsNow.lock_daily_summary || "first_login";
    if (summaryMode !== "off") {
      let decision = null;
      try {
        decision = await api("/api/briefing/entry", { method: "POST", timeout: 8000 });
      } catch {
        decision = null; // PC antigo ou sem resposta: segue sem falar nada
      }
      // V9.6.2: entrar na central nunca começa (nem oferece) o briefing; ele só vem quando o senhor pede
      // ("bom dia", "boa noite"...) ou numa rotina marcada. Antes, "briefing" aqui rodava o "boa noite" inteiro
      // logo depois do rosto. Um PC antigo que ainda mande "briefing"/"ask" é ignorado.
      const greetText = entryGreetingText(decision, { silent: prefsNow.silent_mode });
      if (greetText) {
        speak(greetText).catch(() => {});
        startIntroMusic();
      }
      return;
    }

    // Resumo do dia (seção 17.3): "off" | "first_login" (padrão, como antes) | "always"
    if (!shouldSpeakSummary(prefsNow.lock_daily_summary || "first_login", isFirstAccessOfDay)) {
      const quickWelcomes = [
        "Sistemas restabelecidos, senhor. Ao seu dispor.",
        "Bem-vindo de volta, senhor. Todos os subsistemas operacionais e prontos.",
        "Reconectado com sucesso, senhor. Aguardando seus comandos.",
        "Painel tático ativo, senhor. Como posso ajudar agora?",
      ];
      const quickReply = quickWelcomes[Math.floor(Math.random() * quickWelcomes.length)];
      // V7.2: a saudação vem só de vez em quando (1ª do dia ou depois de 3 h), não a cada entrada
      const greetMode = prefsNow.lock_unlock_greeting || "sometimes";
      let lastGreet = 0;
      try {
        lastGreet = Number(localStorage.getItem("jarvis_last_quick_greet")) || 0;
      } catch {
        /* sem armazenamento */
      }
      const due = greetMode === "always" || (greetMode === "sometimes" && (isFirstAccessOfDay || Date.now() - lastGreet > 3 * 3600_000));
      if (due) {
        try {
          localStorage.setItem("jarvis_last_quick_greet", String(Date.now()));
        } catch {
          /* sem armazenamento */
        }
        speak(quickReply).catch(() => {});
        startIntroMusic();
      }
      return;
    }

    const time = new Intl.DateTimeFormat("pt-BR", {
      timeZone: "America/Sao_Paulo",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).format(timeNow);
    const [hour, minute] = time.split(":").map(Number);
    const motivation = getMotivationMessage(timeNow);
    const [weatherResult, tasksResult, extraResult] = await Promise.allSettled([
      api("/api/weather"),
      api("/api/tasks?include_completed=false"),
      api("/api/lock/summary-data"),
    ]);
    const weather = weatherResult.status === "fulfilled" ? weatherResult.value : null;
    const tasks = tasksResult.status === "fulfilled" ? (tasksResult.value.tasks ?? []) : [];
    const extra = extraResult.status === "fulfilled" ? extraResult.value : {};
    const summary = buildDailySummary({
      hour,
      minute,
      weather,
      tasks,
      fanMatch: prefsNow.fan_mode_enabled ? extra.fan_match : null,
      waterYesterday: extra.water_yesterday,
      motivation,
    });
    const welcome = "Seja muito bem-vindo ao J.A.R.V.I.S., senhor. "
      + "Todos os sistemas operacionais foram inicializados.";
    setResponse(summary.text);
    setSummaryActive(true);
    speak(welcome)
      .then(() => speak(summary.text))
      .then(startIntroMusic)
      .catch(() => {});
  }, [microphoneId, loadPrefs]);
  enterMainRef.current = enterMain;

  useEffect(() => {
    if (!sessionStartedAt) return undefined;
    const update = () => setSessionElapsed(Math.max(0, Date.now() - sessionStartedAt));
    update();
    return subscribeNow(update); // relógio central, parado com a aba oculta
  }, [sessionStartedAt]);

  const handleLockContinue = useCallback(() => {
    // V4.5: no app do celular o rosto usaria a webcam do PC, então a entrada é pelo PIN
    if (TELA_REMOTA && hasPin && (lockPhase === "ready" || lockPhase === "failed")) {
      loadPinStatus();
      setPinState((cur) => ({ ...cur, message: "", busy: false }));
      setLockPhase("pin");
      return;
    }
    if (lockKeyRef.current && (lockPhase === "ready" || lockPhase === "failed")) {
      setKeyShake((n) => n + 1); // V9.4: espaço/clique não abrem a câmera; o aviso da tecla treme
      return;
    }
    if (lockPhase === "ready") verify();
    else if (lockPhase === "failed") verify();
  }, [lockPhase, verify, hasPin, loadPinStatus]);

  // V9.6.8: confirmado (rosto, PIN ou digital), abre na hora. Antes mostrava RECONHECIDO parado por meio segundo. A espera curta é só o
  // tempo de os bytes chegarem à placa de vídeo: daí eles andam sozinhos enquanto a central é montada. Não use requestAnimationFrame
  // aqui: com a janela escondida ele não roda, e a central não abriria.
  useEffect(() => {
    if (screen !== "lock" || lockPhase !== "verified") return undefined;
    if (pinResetRef.current) return undefined; // "Esqueci o PIN": espera o PIN novo antes de entrar
    const pending = pendingRequestRef.current;
    const t = setTimeout(() => {
      setPendingRequest(null);
      if (pending) setPendingToRun(pending);
      enterMain(microphoneId, { skipSummary: Boolean(pending) });
    }, 34);
    return () => clearTimeout(t);
  }, [screen, lockPhase, enterMain, microphoneId]);
  useEffect(() => { if (screen === "main") animar("aberto"); }, [screen]);

  // PIN de reserva (seção 17.1)
  const openPin = useCallback((digito = "") => {
    loadPinStatus();
    setPinState((cur) => ({ ...cur, message: "", erro: "", busy: false, initial: digito }));
    setLockPhase("pin");
  }, [loadPinStatus]);

  // V5.1 "Esqueci o PIN" na tela de bloqueio: lê o rosto; se for a pessoa, pede o PIN novo duas vezes,
  // salva (rota /api/auth/pin/reset, que só aceita logo depois do rosto confirmado) e entra.
  // pinReset: null | { step: "scan" } | { step: "new" } | { step: "confirm", first }
  const [pinReset, setPinReset] = useState(null);
  const pinResetRef = useRef(null);
  pinResetRef.current = pinReset;
  const forgotPin = useCallback(() => {
    setPinReset({ step: "scan" });
    setPinState((cur) => ({ ...cur, message: "", erro: "", initial: "", busy: false }));
    setLockPhase("ready");
    verify();
  }, [verify]);
  useEffect(() => {
    if (pinReset?.step !== "scan") return;
    if (lockPhase === "verified") {
      setPinReset({ step: "new" });
      setPinState({ busy: false, message: "Rosto confirmado. Digite o PIN novo (4 a 8 números).", lockedUntil: null });
      setLockPhase("pin");
    } else if (lockPhase !== "scanning") {
      setPinReset(null); // V9.6.3: não confirmou (nem viu ninguém): o teclado que abrir é o do PIN de sempre
    }
  }, [pinReset, lockPhase]);
  const submitNewPin = useCallback(async (pin) => {
    const flow = pinResetRef.current;
    if (!flow) return;
    if (!/^\d{4,8}$/.test(pin)) {
      setPinState((cur) => ({ ...cur, message: "O PIN tem de 4 a 8 números." }));
      return;
    }
    if (flow.step === "new") {
      setPinReset({ step: "confirm", first: pin });
      setPinState((cur) => ({ ...cur, message: "Digite o PIN novo mais uma vez para confirmar." }));
      return;
    }
    if (pin !== flow.first) {
      setPinReset({ step: "new" });
      setPinState((cur) => ({ ...cur, message: "Os dois não bateram. Digite o PIN novo de novo." }));
      return;
    }
    setPinState((cur) => ({ ...cur, busy: true }));
    try {
      const res = await api("/api/auth/pin/reset", { method: "POST", body: JSON.stringify({ new_pin: pin }) });
      setPinReset(null);
      Object.assign(entradaRef.current, { entrou: true, travar: false });
      setPinState({ busy: false, message: "", erro: "", lockedUntil: null, initial: "" });
      setLockMessage(res.weak ? "PIN novo salvo. Dica: evite PINs fáceis como 1234." : "PIN novo salvo.");
      setLockPhase("verified");
    } catch (err) {
      setPinReset(null);
      setPinState({ busy: false, lockedUntil: null, ...erroDaEntrada(err) });
      travarDeNovo(); // o rosto já tinha aberto o PC para trocar o PIN
    }
  }, [travarDeNovo]);

  const pinEnteredRef = useRef(false);
  const submitPin = useCallback(async (pin) => {
    setPinState((cur) => ({ ...cur, busy: true, message: "", erro: "" }));
    entradaRef.current.pin += 1;
    let valeu = false;
    try {
      await entradaRef.current.pedido?.catch(() => {});
      const data = await api("/api/auth/pin", { method: "POST", body: JSON.stringify({ pin }) });
      if (data.verified) {
        valeu = true;
        if (IS_JARVIS_APP) pinEnteredRef.current = true; // V6.0: oferece ativar a digital depois de entrar
        setPinState({ busy: false, message: "", erro: "", lockedUntil: null, initial: "" });
        setName(data.name ?? "");
        setLockMessage(data.message ?? "");
        setLockPhase("verified");
      } else {
        setPinState({ busy: false, message: data.message, erro: data.locked_until ? "bloqueado" : "incorreto", lockedUntil: data.locked_until || null, initial: "" });
      }
    } catch (err) {
      setPinState((cur) => ({ ...cur, busy: false, ...erroDaEntrada(err) }));
    } finally {
      fechaTentativa("pin", valeu);
    }
  }, [fechaTentativa]);

  const pinLiberado = useCallback(() => setPinState((cur) => ({ ...cur, message: "", erro: "", lockedUntil: null })), []);

  // Modo visitante (seção 17.6)
  const enterGuest = useCallback(async () => {
    try {
      const snap = await api("/api/guest/enter", { method: "POST" });
      setAccessInfo(snap);
      setGuestReply("Modo visitante ativo. Pergunte as horas, o clima ou controle a música.");
      setScreen("guest");
      setTimeout(() => animar("volta", intensidadeAgora(appPrefsRef.current?.lock_motion, appPrefsRef.current?.modo_gamer?.ativo))); // V9.6.8: visita não abre a central: os bytes recuam
    } catch (err) {
      setLockMessage(err.message);
    }
  }, []);

  const exitGuest = useCallback(async () => {
    try {
      const snap = await api("/api/guest/exit", { method: "POST" });
      setAccessInfo(snap);
    } catch { /* volta ao bloqueio mesmo assim */ }
    setGuestReply("");
    setLockPhase("ready");
    setLockMessage("");
    setScreen("lock");
  }, []);

  const guestSend = useCallback(async (text, voz) => {
    if (!text?.trim()) return;
    setGuestReply("...");
    try {
      const data = await api("/api/chat", { method: "POST", body: JSON.stringify({ message: text, voz }) });
      setGuestReply(data.response || "");
    } catch (err) {
      setGuestReply(err.message);
    }
  }, []);

  const openFocusPomodoro = useCallback(() => {
    setFloatingWindows((current) => {
      const exists = current.find((item) => item.type === "focus" || item.type === "pomodoro");
      if (exists) {
        return current.map((item) => (item.id === exists.id ? { ...item, minimized: false } : item));
      }
      return [
        ...current,
        {
          id: `focus-${Date.now()}`,
          type: "focus",
          monitor: 1,
          minimized: false,
          maximized: false,
          left: Math.max(20, Math.floor(window.innerWidth / 2 - 220)),
          top: 90,
          width: 440,
          height: 420,
        },
      ];
    });
  }, []);

  // ---- Enviar mensagem (digitada ou falada) ----
  // V9.6.3: `voz` = como o microfone ouviu; um "sim" mal ouvido não confirma nada (core/confirm.py)
  const send = useCallback(async (text, endpoint = "/api/chat", voz) => {
    if (busyRef.current) { // V9.0: pensando em outro pedido: espera a vez na fila (antes era ignorado)
      pendingRef.current = enqueue(pendingRef.current, { text, endpoint, voz });
      setQueued(pendingRef.current.map((p) => p.text));
      return;
    }
    const normalized = text
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "");
    // V4.5: resposta falada \u00e0 pergunta "repetir o briefing ou pular?"
    const ask = briefingAskRef.current;
    if (ask) {
      if (/\b(repet|repita|sim|quero|pode|manda|bora)/.test(normalized)) { answerBriefingRef.current(true); return; }
      if (/\b(pul|pula|nao|dispens|depois|agora nao|deixa)/.test(normalized)) { answerBriefingRef.current(false); return; }
      setBriefingAsk(null); // outro pedido: segue normalmente
    }
    const speakLocal = (message) => api("/api/speak", {
      method: "POST",
      body: JSON.stringify({ text: message }),
    }).catch(() => {});

    // Função auxiliar para manter o HUD limpo ao executar uma ação solicitada:
    // Fecha popups, modais, painéis e janelas auxiliares abertas anteriormente
    const keepHubClean = () => {
      setShowSideNav(false);
      setShowWidgetWorkspace(false);
      setShowLogReport(false);
      setShowSettings(false);
      setShowNetworkQr(false);
      setShowMonitorPanel(false);
      setShowAudioWidget(false);
      setShowBioScan(false);
      setDeepSearchData(null);
      setSearchModePromptData(null);
      setDeviceTest(null);
      setScreensTab(null);
    };
    if (/\b(abrir|abra|abre|ativar|ativa|mostrar|mostra|iniciar|inicia)\b.*\bolho\s+de\s+deus\b/.test(normalized)
      || /\bolho\s+de\s+deus\b.*\b(abrir|abra|abre|ativar|ativa|mostrar|mostra|iniciar|inicia)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setGodsEyeLayer(null);
      setGodsEyeOpen(true);
      soundManager.playSuccess();
      speakLocal("Olho de Deus ativado. Monitorando o planeta.");
      return;
    }
    // V7.11: "mostra os voos agora", "tem terremoto hoje?", "tem queimada perto?", "quando a estação espacial passa?"
    const world = worldIntent(normalized);
    if (world) {
      keepHubClean();
      setUserText(text);
      setGodsEyeLayer(world.layer);
      setGodsEyeOpen(true);
      soundManager.playSuccess();
      askWorld(api, world.layer).then((reply) => {
        setResponse(reply);
        speakLocal(reply);
      });
      return;
    }
    // V6.9: "mostra o trânsito" / "como está o trânsito?" abre o Olho de Deus no mapa ao vivo
    if (/\b(mostra|mostre|mostrar|abre|abra|abrir|ver|veja|como (esta|ta)|como que (esta|ta))\b.*\b(transito|engarrafamento|congestionamento)\b/.test(normalized)
      && !/\b(para|pra|pro|ate)\b\s+\S/.test(normalized.split(/transito|engarrafamento|congestionamento/)[1] || "")) {
      keepHubClean();
      setUserText(text);
      setGodsEyeLayer(null);
      setGodsEyeOpen(true);
      soundManager.playSuccess();
      speakLocal("Mostrando o trânsito ao vivo da sua cidade, senhor.");
      return;
    }
    if (/\b(fechar|feche|fecha|sair|saia|desativar|desativa)\b.*\bolho\s+de\s+deus\b/.test(normalized)
      || /\bolho\s+de\s+deus\b.*\b(fechar|feche|fecha|sair|saia|desativar|desativa)\b/.test(normalized)) {
      setUserText(text);
      setGodsEyeOpen(false);
      speakLocal("Olho de Deus fechado. O orbe permanece em espera.");
      return;
    }
    const isSpotifyOpen = /\b(?:abrir|abra|abre|iniciar|inicie|acessar|acesse|mostrar|mostre)\b.*\bspotify\b/.test(normalized)
      || /\bspotify\b.*\b(?:abrir|abra|abre|iniciar|inicie|acessar|acesse|mostrar|mostre)\b/.test(normalized);
    if (isSpotifyOpen) {
      openSearchIndicator("JARVIS · abrindo Spotify");
    }
    if (isSpotifyOpen) {
      setUserText(text);
      openSpotifyWindow();
      api("/api/chat", { method: "POST", body: JSON.stringify({ message: text }) })
        .then((data) => setResponse(data.response ?? "Spotify aberto no aplicativo do computador, senhor."))
        .catch((err) => setError(err.message));
      return;
    }
    const isDeviceTest = /\b(testar|teste|verificar|verifique|checar|checagem)\b/.test(normalized);
    const wantsMicrophoneTest = /\b(microfone|mic)\b/.test(normalized);
    const wantsCameraTest = /\b(câmera|camera|webcams?)\b/.test(normalized);
    if (isDeviceTest && wantsMicrophoneTest) {
      keepHubClean();
      setUserText(text);
      setDeviceTest("microphone");
      return;
    }
    if (isDeviceTest && wantsCameraTest) {
      keepHubClean();
      setUserText(text);
      setDeviceTest("camera");
      return;
    }
    // V6.8.2: câmera do aparelho, como na Alexa ("abre a câmera", "tira uma foto")
    if (/\b(abre|abra|abrir|liga|ligue|ligar|mostra|mostre|ativa|ative)\b.*\b(camera|cameras)\b/.test(normalized)
      && !/\b(seguranca|casa|pc|computador|notebook)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      // V6.9: "abre a câmera e analisa esse item": abre, espera focar e já faz o diagnóstico
      const analyze = /\b(analisa|analise|analisar|diagnostico|identifica|identifique|identificar|reconhece|reconheca|o que e)\b/.test(normalized);
      setCameraWin({ auto: false, ask: analyze ? text : "" });
      setResponse(analyze
        ? "Câmera aberta, senhor. Segure o item na frente dela, vou analisar em instantes."
        : "Câmera aberta, senhor. Para perguntar sobre algo, aponte e toque em O QUE É ISSO.");
      return;
    }
    if (/\b(tira|tire|tirar|bate|bata|bater)\b.*\b(foto|selfie|fotografia)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setCameraWin({ auto: true });
      setResponse("Sorria, senhor. Em três, dois, um…");
      return;
    }
    // "o que é isso?" com a câmera aberta: pergunta sobre o que ela está vendo
    if (cameraWinRef.current && /\b(analisa|analise|analisar|diagnostico|identifica|identifique|o que e isso|o que e isto|que (planta|bicho|animal|coisa|objeto|produto|prato|lugar) e (esse|essa|este|esta)|o que (voce|vc) (ve|esta vendo)|isso e o que|le (isso|o que esta escrito))\b/.test(normalized)) {
      setUserText(text);
      window.dispatchEvent(new CustomEvent("jarvis-camera-ask", { detail: text }));
      return;
    }
    // V7.4: "roda um diagnóstico", "faz um check-up"
    if (/\b(diagnostico|check up|checkup|autoteste|auto teste)\b/.test(normalized) && !/\b(copiar|copia)\b/.test(normalized)) {
      setUserText(text);
      setDiagOpen(true);
      setResponse("Rodando o diagnóstico completo, senhor.");
      return;
    }
    // V7.3: "o que mudou?", "novidades", "notas da versão"
    if (/\b(notas da versao|notas de versao|novidades|o que mudou|o que tem de novo|historico de versoes|changelog)\b/.test(normalized)) {
      setUserText(text);
      setNotesOpen({ highlight: "" });
      setResponse("Aqui estão as notas de cada versão, senhor.");
      return;
    }
    // V7.2: "abre o branding book" / "otimiza o jarvis"
    if (/\b(branding|brand book|manual da marca|identidade visual)\b/.test(normalized) && /\b(abre|abra|abrir|mostra|mostre|ver)\b/.test(normalized)) {
      setUserText(text);
      setBrandingOpen(true);
      setResponse("Abrindo o Branding Book, senhor.");
      return;
    }
    if (/\b(otimiza|otimize|otimizar|deixa mais rapido|acelera|acelerar)\b/.test(normalized) && /\b(jarvis|sistema|site|central|app|aplicativo|voce)\b/.test(normalized)) {
      setUserText(text);
      setOptimizerOpen(true);
      setResponse("Otimizando, senhor.");
      return;
    }
    // V7.9: "@mercado …", "agente mercado, …", "pergunta pro agente de finanças …": fala direto com o agente
    const mention = parseAgentMention(text);
    if (mention) {
      setUserText(text);
      setError("");
      setResponseCards([]);
      setResponse(`${mention.info.icon} ${mention.info.label} está pensando…`);
      api("/api/agents/chat", { method: "POST", body: JSON.stringify({ agent: mention.agent, message: mention.message }), timeout: 60_000 })
        .then((r) => {
          const extra = (r.done || []).length ? `\n${r.done.join("\n")}` : "";
          const ask = (r.pending || []).length ? "\n(Abri a Central de Agentes para você confirmar.)" : "";
          setResponse(`${r.icon} ${r.label}: ${r.reply}${extra}${ask}`);
          window.dispatchEvent(new CustomEvent("jarvis-agent-reply", { detail: { agent: r.agent } }));
          if ((r.pending || []).length) setAgentsOpen({ agent: r.agent });
          if (r.holo) setHolo({ kind: "apresentacao", query: r.holo, at: Date.now() });
        })
        .catch((err) => {
          setResponse("");
          setError(err.message);
        });
      return;
    }
    // V7.1: com o holograma aberto, "próximo passo", "repete", "pausa", "fecha" controlam a tela
    if (holoRef.current) {
      const cmd = holoCommand(text);
      if (cmd) {
        setUserText(text);
        window.dispatchEvent(new CustomEvent("jarvis-holo-cmd", { detail: cmd }));
        if (cmd === "close") setHolo(null);
        return;
      }
      // V7.14: resposta do quiz ("letra b") e pergunta no meio da apresentação ("espera, o que é…?")
      const letter = quizLetter(text);
      if (letter >= 0) {
        setUserText(text);
        window.dispatchEvent(new CustomEvent("jarvis-holo-cmd", { detail: { type: "quiz", letter } }));
        return;
      }
      if (holoQuestion(text)) {
        setUserText(text);
        window.dispatchEvent(new CustomEvent("jarvis-holo-cmd", { detail: { type: "ask", text } }));
        return;
      }
    }
    // V7.14: "hologramas salvos" abre a lista para rever
    if (savedHoloIntent(text)) {
      keepHubClean();
      setUserText(text);
      setHolo({ library: true, at: Date.now() });
      setResponse("Seus hologramas salvos, senhor.");
      return;
    }
    // V7.1: "receita de bolo", "me explica como funciona…", "pesquisa sobre…" viram holograma
    const holoAsk = holoIntent(text);
    if (holoAsk) {
      keepHubClean();
      setUserText(text);
      setResponseCards([]); // V7.5: não deixa o cartão da resposta anterior (ex.: clima) junto do holograma
      setHolo({ ...holoAsk, at: Date.now() });
      setResponse(holoAsk.kind === "receita" ? "Montando a receita na tela, senhor." : "Preparando o holograma, senhor.");
      return;
    }
    if (/\b(abrir|abra|mostrar|mostre)\b.*\b(celular|telemóvel|telefone)\b|\b(celular|telemóvel|telefone)\b.*\b(abrir|acessar|mostrar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setShowNetworkQr(true);
      return;
    }
    if (/\b(abrir|abra|mostrar|mostre)\b.*\b(clima|tempo|previsão)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setFloatingWindows((current) => current.some((item) => item.type === "weather")
        ? current
        : [...current, { id: `weather-${Date.now()}`, type: "weather", monitor: 1, minimized: false, maximized: false, left: 32, top: 96 }]);
      return;
    }
    if (/\b(abrir|abra|mostrar|mostre|detectar|listar)\b.*\b(monitores?|telas?)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setShowMonitorPanel(true);
      api("/api/speak", {
        method: "POST",
        body: JSON.stringify({ text: "Vou verificar as telas disponíveis, senhor." }),
      }).catch(() => {});
      return;
    }
    if (/\b(abrir|abra|mostrar|mostre|exibir|acessar)\b.*\b(relogio|hora)\b/.test(normalized)
      || /\b(relogio|hora)\b.*\b(abrir|abra|mostrar|mostre|exibir|acessar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setFloatingWindows((current) => current.some((item) => item.type === "clock")
        ? current
        : [...current, { id: `clock-${Date.now()}`, type: "clock", monitor: 1, minimized: false, maximized: false, left: 32, top: 96 }]);
      const now = new Date();
      const time = new Intl.DateTimeFormat("pt-BR", {
        timeZone: "America/Sao_Paulo",
        hour: "2-digit",
        minute: "2-digit",
        hour12: false,
      }).format(now);
      const [hour, minute] = time.split(":").map(Number);
      const spokenTime = minute === 0
        ? `${hour === 0 ? "meia-noite" : hour === 12 ? "meio-dia" : `${hour} horas`} em ponto`
        : `${hour === 0 ? "meia-noite" : hour === 1 ? "uma hora" : `${hour} horas`} e ${minute} minuto${minute === 1 ? "" : "s"}`;
      const date = new Intl.DateTimeFormat("pt-BR", {
        timeZone: "America/Sao_Paulo",
        weekday: "long",
        day: "numeric",
        month: "long",
      }).format(now);
      speakLocal(`Relógio digital aberto, senhor. Agora são ${spokenTime}, no horário de Brasília. Hoje é ${date}. Um ótimo momento para manter o ritmo; estou à disposição.`);
      return;
    }
    if (/\b(fechar|feche|encerre|encerrar)\b.*\b(relogio|hora)\b/.test(normalized)) {
      setUserText(text);
      setFloatingWindows((current) => current.filter((item) => item.type !== "clock"));
      speakLocal("Relógio digital fechado, senhor. A central permanece limpa e pronta para o próximo comando.");
      return;
    }
    if (/\b(fechar|feche|encerre|encerrar)\b.*\b(clima|tempo|previsao)\b/.test(normalized)) {
      setUserText(text);
      setFloatingWindows((current) => current.filter((item) => item.type !== "weather"));
      speakLocal("Janela do clima fechada, senhor. Tudo organizado.");
      return;
    }
    if (/\b(ativar|abrir|ligar|iniciar)\b.*\b(monitor\s+secundario|segundo\s+monitor|tela\s+secundaria|segunda\s+tela)\b/.test(normalized)) {
      setUserText(text);
      window.open(
        `${window.location.origin}${import.meta.env.BASE_URL}?display=secondary`,
        "jarvis-secondary-display",
        "width=1280,height=720,left=1920,top=0"
      );
      localStorage.setItem("jarvis_display_secondary_tab", "command");
      window.dispatchEvent(new StorageEvent("storage", { key: "jarvis_display_secondary_tab", newValue: "command" }));
      speakLocal("Monitor secundário ativado com sucesso, senhor. Interface tática carregada.");
      return;
    }
    if (/\b(limpar)\b.*\b(monitor\s+secundario|segundo\s+monitor|tela\s+secundaria|segunda\s+tela)\b/.test(normalized)) {
      setUserText(text);
      localStorage.setItem("jarvis_display_secondary_tab", "blank");
      window.dispatchEvent(new StorageEvent("storage", { key: "jarvis_display_secondary_tab", newValue: "blank" }));
      speakLocal("Monitor secundário limpo, senhor. Apenas plano de fundo tático em espera.");
      return;
    }
    if (/\b(mover|enviar|jogar|passar)\b.*\b(monitor\s+secundario|segundo\s+monitor|tela\s+secundaria|segunda\s+tela)\b/.test(normalized)
      || /\b(monitor\s+secundario|segundo\s+monitor)\b.*\b(clima|noticia|tarefa|financeiro|cotacao)\b/.test(normalized)) {
      setUserText(text);
      let targetTab = "command";
      if (/noticia/.test(normalized)) targetTab = "news";
      else if (/financeiro|cotacao|dolar/.test(normalized)) targetTab = "finance";
      else if (/tarefa/.test(normalized)) targetTab = "tasks";
      else if (/filme|serie|cinema|streaming/.test(normalized)) targetTab = "media";

      localStorage.setItem("jarvis_display_secondary_tab", targetTab);
      window.dispatchEvent(new StorageEvent("storage", { key: "jarvis_display_secondary_tab", newValue: targetTab }));
      speakLocal(`Enviado para o monitor secundário na central de ${targetTab}.`);
      return;
    }
    if (/\b(bio[\s-]?scan|saude|saúde|sinais\s+vitais|biometria|batimentos)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setShowBioScan(true);
      speakLocal("Iniciando bio-scan ao vivo com análise de sinais vitais, senhor.");
      return;
    }
    if (/\b(abrir|mostrar|exibir)\b.*\bbriefing\b|\bbriefing\b.*\b(abrir|mostrar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setScreensTab("briefing");
      speakLocal("Abrindo tela de briefing tático, senhor.");
      return;
    }
    if (/\b(abrir|mostrar|exibir)\b.*\bfinanceiro\b|\bfinanceiro\b.*\b(abrir|mostrar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setScreensTab("finance");
      speakLocal("Abrindo painel financeiro e mercado, senhor.");
      return;
    }
    if (/\b(abrir|mostrar|exibir)\b.*\bfontes\b|\bfontes\b.*\b(abrir|mostrar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setScreensTab("datasources");
      speakLocal("Abrindo as fontes de dados, senhor.");
      return;
    }
    if (/\b(?:abr(?:ir|e|a)|mostr(?:ar|a|e))\s+(?:a\s+)?(?:pagina\s+(?:de\s+|da\s+)?|tela\s+(?:de\s+|da\s+)?)?(?:sua\s+)?memoria$/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setScreensTab("memory");
      speakLocal("Abrindo a memória, senhor.");
      return;
    }
    if (/\b(abrir|mostrar|exibir)\b.*\bmonitoramento\b|\bmonitoramento\b.*\b(abrir|mostrar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setScreensTab("system");
      speakLocal("Abrindo monitoramento do núcleo do sistema, senhor.");
      return;
    }
    if (/\b(abrir|mostrar|exibir)\b.*\bmenu\b|\bmenu\b.*\b(abrir|mostrar)\b/.test(normalized)) {
      setUserText(text);
      setShowSideNav(true);
      speakLocal("Menu de navegação aberto, senhor.");
      return;
    }
    if (/\b(fechar|feche|esconder)\b.*\bmenu\b|\bmenu\b.*\b(fechar|feche|esconder)\b/.test(normalized)) {
      setUserText(text);
      setShowSideNav(false);
      speakLocal("Menu fechado.");
      return;
    }
    if (/\b(limpar|limpe|manter|mantenha|deixar|deixe|modo)\b.*\b(area|área|limpa)\b|\b(area|área)\s+limpa\b/.test(normalized)) {
      setUserText("");
      setResponse("");
      setResponseCards([]);
      setError("");
      setFloatingWindows([]);
      setShowLogReport(false);
      setShowWidgetWorkspace(false);
      setShowMonitorPanel(false);
      setShowAudioWidget(false);
      setScreensTab(null);
      setZenMode(true);
      speakLocal("Área limpa ativada, senhor. Cabeçalho e orbe mantidos ao seu comando.");
      return;
    }
    if (/\b(restaurar|restaure|mostrar|mostre|exibir|voltar)\b.*\b(area|área|paineis|painéis|widgets|central)\b|\b(sair\s+do\s+zen|desfazer\s+zen)\b/.test(normalized)) {
      setUserText(text);
      setZenMode(false);
      speakLocal("Painéis do HUD restaurados na central, senhor.");
      return;
    }
    if (/\b(fechar|feche|encerre|encerrar)\b.*\b(todas?|janelas?|telas?)\b/.test(normalized)
      || /\b(limpar|limpe)\b.*\b(janelas?|telas?|central|hub|area)\b/.test(normalized)) {
      setUserText(text);
      setFloatingWindows([]);
      setShowLogReport(false);
      setShowWidgetWorkspace(false);
      setShowMonitorPanel(false);
      setShowAudioWidget(false);
      speakLocal("Ok, hub principal limpa. O que deseja, senhor?");
      return;
    }
    if (/\b(abrir|abra|mostrar|mostre|exibir|acessar)\b.*\b(painel\s+de\s+)?widgets?\b/.test(normalized)
      || /\bwidgets?\b.*\b(abrir|abra|mostrar|mostre|exibir|acessar)\b/.test(normalized)) {
      keepHubClean();
      setUserText(text);
      setShowWidgetWorkspace(true);
      return;
    }
    if (
      /\b(logs?|log\s+de\s+erros?|relat[oó]rios?(\s+de)?\s+logs?|relat[oó]rios?(\s+de)?\s+erros?|hist[oó]rico\s+de\s+erros?)\b/i.test(normalized) ||
      (/\b(abrir|abra|ver|veja|mostrar|mostre|exibir|gerar|consultar)\b/i.test(normalized) && /\b(logs?|erros?|registro|relat[oó]rio)\b/i.test(normalized)) ||
      /\b(cade\s+o\s+log|onde\s+esta\s+o\s+log|cade\s+os\s+logs)\b/i.test(normalized)
    ) {
      keepHubClean();
      setUserText(text);
      setShowLogReport(true);
      speakLocal("Abrindo o painel de registros e relatório de logs do sistema, senhor.");
      return;
    }
    if (/\b(modo\s+foco|foco\s+total|modo\s+trabalho|pomodoro|abrir\s+pomodoro|iniciar\s+pomodoro)\b/.test(normalized)) {
      openFocusPomodoro();
    }

    // Se a pergunta de modo de pesquisa estiver ativa e o usuário responder por voz/texto
    if (searchModePromptDataRef.current) {
      if (/\b(api|gemini)\b/i.test(normalized)) {
        handleSelectSearchMode("api", /\b(lembr|sempre|salv)\b/i.test(normalized));
        return;
      }
      if (/\b(navegador|browser|local)\b/i.test(normalized)) {
        handleSelectSearchMode("browser", /\b(lembr|sempre|salv)\b/i.test(normalized));
        return;
      }
    }

    // Quando uma ação ou pergunta geral for enviada, limpa popups temporários
    keepHubClean();
    setSummaryActive(false);
    busyRef.current = true;
    setUserText(text);
    setError("");
    setResponse("");
    setResponseCards([]);
    setSteps({});
    setJarvisState("processing");
    const mySeq = ++sendSeqRef.current;

    try {
      const data = await api(endpoint, { method: "POST", body: JSON.stringify({ message: text, voz }) });
      if (data.status === "canceled") {
        // você cancelou: descarta a resposta. V8.11.1: e solta a tela; antes ela podia ficar em "PROCESSANDO"
        // para sempre quando o "processando" do PC chegava depois do cancelar (sem nenhum "em espera" depois).
        if (sendSeqRef.current === mySeq) {
          setJarvisState("idle");
          busyRef.current = false;
        }
        return;
      }
      if (streamRef.current.text) markStreamed(streamRef.current.text); // V8.13
      setStream(EMPTY_STREAM);
      setResponse(data.response);
      // V7.14: pergunta rápida ganha um cartão animado no canto (placar, número com mini-gráfico, foto, lista)
      if (quickQuestion(text) && data.response) {
        api("/api/quickcard", { method: "POST", body: JSON.stringify({ pergunta: text, resposta: data.response }), timeout: 30_000 })
          .then((r) => r?.card && setQuickCard({ ...r.card, pergunta: text, at: Date.now() }))
          .catch(() => {});
      }
      if (data.cards) {
        setResponseCards(data.cards);
        const deepCardHttp = (data.cards || []).find((c) => c.type === "deep_search");
        if (deepCardHttp) {
          setDeepSearchData(deepCardHttp.data);
        }
        if ((data.cards || []).some((c) => c.type === "open_logs")) {
          setShowLogReport(true);
        }
        const promptCardHttp = (data.cards || []).find((c) => c.type === "search_mode_prompt");
        if (promptCardHttp) {
          setSearchModePromptData(promptCardHttp.data);
        }
        if ((data.cards || []).some((c) => c.type === "water" && c.open_panel)) {
          openWaterPanelRef.current();
        }
        if (scanFromCards(data.cards)) openPcScan(scanFromCards(data.cards));
      }
      if (!connectedRef.current) {
        setJarvisState("idle"); // sem WebSocket não chegam eventos de voz
        busyRef.current = false;
      }
    } catch (err) {
      setError(err.message);
      setJarvisState("idle");
      busyRef.current = false;
    }
  }, [openSearchIndicator, openSpotifyWindow]);

  const handleSelectSearchMode = useCallback(async (mode, remember) => {
    const prompt = searchModePromptDataRef.current;
    setSearchModePromptData(null);
    if (!prompt) return;

    setUserText(`Pesquisar por "${prompt.query}" (${mode === "browser" ? "Navegador local" : "API do Gemini"})...`);
    setJarvisState("processing");
    busyRef.current = true;
    setError("");

    try {
      const data = await api("/api/search/execute", {
        method: "POST",
        body: JSON.stringify({
          query: prompt.query,
          mode,
          remember: Boolean(remember),
        }),
      });
      if (data.status === "canceled") return;
      setResponse(data.response);
      if (data.cards) {
        setResponseCards(data.cards);
        const deepCard = (data.cards || []).find((c) => c.type === "deep_search");
        if (deepCard) {
          setDeepSearchData(deepCard.data);
        }
      }
      if (!connectedRef.current) {
        setJarvisState("idle");
        busyRef.current = false;
      }
    } catch (err) {
      setError(err.message);
      setJarvisState("idle");
      busyRef.current = false;
    }
  }, []);

  const openWeatherWindow = useCallback((monitor = 1) => {
    setShowMonitorPanel(false);
    setFloatingWindows((current) => [
      ...current.filter((item) => item.type !== "weather"),
      { id: `weather-${Date.now()}`, type: "weather", monitor, minimized: false, maximized: false, left: 32, top: 96 },
    ]);
  }, []);

  const openWaterPanel = useCallback(() => {
    setFloatingWindows((current) => {
      const existing = current.find((item) => item.type === "water");
      if (existing) {
        return current.map((item) => (item.id === existing.id ? { ...item, minimized: false, touchedAt: Date.now() } : item));
      }
      return [...current, {
        id: `water-${Date.now()}`, type: "water", monitor: 1, minimized: false, maximized: false,
        left: Math.max(16, window.innerWidth - 420), top: 96, width: 380, height: 420, pinned: false, touchedAt: Date.now(),
      }];
    });
  }, []);
  openWaterPanelRef.current = openWaterPanel;

  const closeFloatingWindow = useCallback((id) => {
    setFloatingWindows((current) => current.filter((item) => item.id !== id));
  }, []);

  const updateFloatingWindow = useCallback((id, changes) => {
    setFloatingWindows((current) => current.map((item) => (
      item.id === id ? { ...item, ...changes } : item
    )));
  }, []);

  const announceWeather = useCallback((weather) => {
    const rain = weather.rain_probability == null
      ? ""
      : ` A chance de chuva é de ${weather.rain_probability} por cento.`;
    const suggestion = weather.rain_probability >= 60
      ? " Melhor levar um guarda-chuva, senhor; o céu parece estar tramando alguma coisa."
      : weather.temperature >= 30
        ? " Um copo de água seria uma excelente ideia antes de sair."
        : " Clima razoável para seguir o dia sem grandes dramas meteorológicos.";
    const text = `Em ${weather.place}, agora faz ${weather.temperature} graus, com ${weather.description}. `
      + `A sensação térmica é de ${weather.apparent_temperature} graus. `
      + `A máxima de hoje é ${weather.maximum} e a mínima é ${weather.minimum} graus.${rain}${suggestion} `
      + "Se quiser, consulto outra cidade ou verifico a previsão de amanhã.";
    api("/api/speak", {
      method: "POST",
      body: JSON.stringify({ text }),
    }).catch(() => {});
  }, []);

  // ---- Microfone (barra de espaço liga/desliga) ----
  const lockVoiceRef = useRef(null); // o que fazer com o pedido falado no bloqueio
  const { listening, opening, interim, start, stop, cancel: cancelMic, supported } = useSpeechRecognition({
    noPc: BACKEND_ON_THIS_PC && !IS_JARVIS_APP,
    onFinal: (text, voz) => {
      if (screenRef.current === "lock") return lockVoiceRef.current?.(text, voz);
      return screenRef.current === "guest" ? guestSend(text, voz) : send(text, undefined, voz);
    },
    onError: setError,
    deviceId: microphoneId,
    langRef: micLangRef,
  });

  // Mantém a transcrição disponível por um minuto após a última interação,
  // sem limpar uma resposta enquanto o JARVIS ainda estiver trabalhando.
  useEffect(() => {
    if (!userText && !response && !error) return undefined;
    const timer = setTimeout(() => {
      if (jarvisState === "idle" && !listening) {
        setUserText("");
        setResponse("");
        setError("");
        setSteps({});
      }
    }, 60_000);
    return () => clearTimeout(timer);
  }, [userText, response, error, jarvisState, listening]);

  const returnToWaiting = useCallback(async (notifyBackend = true) => {
    // V7.14.1: no modo nuvem (celular fora de casa) não existe o rosto do PC: bloquear = pedir o PIN da nuvem de novo
    if (cloudActive) {
      setCloudToken("");
      window.location.reload();
      return;
    }
    cancelMic();
    busyRef.current = false;
    fecharJanelas();
    Object.assign(entradaRef.current, { lendo: 0, entrou: false, travar: false });
    setAlarm((a) => a && { ...a, rotulo: "" }); // continua na tela com PARAR, sem dizer para que é (antes sumia se o PC não respondesse)
    semRostoRef.current = 0;
    setFaceScan({ status: "idle" });
    setRelockWarning(null);
    setSummaryActive(false);
    setPendingToRun(null);
    // V8.13.1: a tela troca NA HORA. Antes ela esperava o PC responder o /api/cancel (pelo site, uma ida e volta
    // inteira na rede) e só então mostrava o bloqueio. Bloqueio pedido pela tela: avisa o PC e cala a voz em
    // paralelo. Bloqueio que veio do PC ("Jarvis, bloquear", reverificação): o PC já bloqueou e não precisa de
    // cancelar (antes o cancelar cortava o "Até logo" no meio).
    if (notifyBackend) {
      api("/api/access/lock", { method: "POST" }).then(setAccessInfo).catch(() => {});
      api("/api/cancel", { method: "POST" }).catch(() => {
        // backend fora do ar: a tela volta ao bloqueio mesmo assim
      });
    }
    loadPinStatus();
    setJarvisState("idle");
    setSteps({});
    setResponse("");
    setError("");
    setUserText("");
    setLockPhase("ready");
    setLockMessage("");
    setSessionStartedAt(null);
    setSessionElapsed(0);
    setScreen("lock");
  }, [cancelMic, cloudActive, loadPinStatus]);

  const toggleMic = useCallback(() => {
    if (!supported) {
      setError("Seu navegador não suporta reconhecimento de voz. Use o Chrome ou o Edge.");
      return;
    }
    if (listening) {
      stop();
      return;
    }
    if (opening) { // ainda abrindo: o segundo toque desiste
      cancelMic();
      return;
    }
    if (busyRef.current) return;
    setError("");
    start();
  }, [supported, listening, opening, start, stop, cancelMic]);

  // ---- Cancelar: corta a voz, descarta a resposta e para de ouvir ----
  const handleCancel = useCallback(async () => {
    pendingRef.current = []; // V9.0: cancelar esvazia a fila
    setQueued([]);
    setSummaryActive(false);
    cancelMic();
    busyRef.current = false;
    setJarvisState("idle");
    setSteps({});
    setError("");
    setResponse("Ação cancelada.");
    stopSpeech(); // V6.5.3: cala a voz aqui na hora (sem esperar o PC responder)
    try {
      await api("/api/cancel", { method: "POST" });
    } catch {
      /* backend fora do ar: nada a cancelar */
    }
  }, [cancelMic]);

  useEffect(() => startMood(), []); // V9.0: clima da central pela hora do dia

  // V9.3: ao entrar na central, se alguém tentou entrar (ou houve pendrive/otimização), o relatório abre sozinho
  useEffect(() => {
    if (screen !== "main") return undefined;
    let alive = true;
    const t = setTimeout(() => {
      api("/api/security/report", { timeout: 10000 })
        .then((r) => {
          if (!alive || !shouldAutoOpen(r)) return;
          setSecurity({ initial: r, at: Date.now(), auto: true }); // V9.6.2: fecha sozinho
          api("/api/security/opened", { method: "POST", body: JSON.stringify({ ids: r.new_ids || null }) }).catch(() => {}); // V9.6.3: uma vez por novidade
        })
        .catch(() => {}); // PC antigo ou sem resposta: segue sem o relatório
    }, 2500); // deixa a saudação/briefing começar
    return () => { alive = false; clearTimeout(t); };
  }, [screen]);

  // ---- V9.0: paleta de comandos (Ctrl+K / ⌘K) ----
  const paletteActions = useMemo(() => [
    { id: "settings", icon: "⚙️", label: "Abrir configurações", keywords: "preferencias ajustes voz tema" },
    { id: "skills", icon: "⚡", label: "Ver habilidades", keywords: "skills central de agentes o que voce faz" },
    { id: "agents", icon: "🤖", label: "Central de Agentes", keywords: "agentes mercado" },
    { id: "desk", icon: "🖥️", label: "Modo Desk", keywords: "mesa trabalho tela" },
    { id: "briefing", icon: "☀️", label: "Briefing do dia", keywords: "bom dia resumo noticias" },
    { id: "finance", icon: "💰", label: "Finanças", keywords: "dinheiro gastos cotacao" },
    { id: "system", icon: "🛡️", label: "Sistema do PC", keywords: "cpu memoria disco processos" },
    { id: "memory", icon: "🧠", label: "Memória", keywords: "o que voce sabe de mim fatos esquecer corrigir" },
    { id: "datasources", icon: "🔌", label: "Fontes de dados", keywords: "integracoes agenda" },
    { id: "water", icon: "💧", label: "Água", keywords: "hidratacao beber" },
    { id: "logs", icon: "📜", label: "Relatório de logs", keywords: "erros eventos diagnostico" },
    { id: "security", icon: "🛡️", label: "Relatório de segurança", keywords: "intruso camera vigia pendrive quem tentou entrar" },
    { id: "qr", icon: "📱", label: "Conectar celular (QR)", keywords: "celular rede qr code parear aplicativo mobile" },
    { id: "zen", icon: "🧘", label: "Modo zen", keywords: "foco limpar tela" },
    { id: "mic", icon: "🎙️", label: "Falar com o JARVIS", keywords: "microfone ouvir voz" },
    { id: "lock", icon: "🔒", label: "Bloquear a central", keywords: "trancar sentinela sair" },
  ].filter((a) => !TELA_REMOTA || !["memory", "datasources", "logs"].includes(a.id)) // V9.6.3 (mobile): só no PC
    .map((a) => ({ ...a, kind: "acao", run: { type: "action", id: a.id } })), []);

  const runPaletteAction = useCallback((id) => {
    const tabs = { briefing: "briefing", finance: "finance", system: "system", datasources: "datasources", memory: "memory" };
    if (tabs[id]) { setScreensTab(tabs[id]); return; }
    ({
      settings: () => setShowSettings(true),
      skills: () => setAgentsOpen({ agent: "habilidades" }),
      agents: () => setAgentsOpen({ agent: "mercado" }),
      desk: () => window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: true })),
      water: () => openWaterPanelRef.current(),
      logs: () => setShowLogReport(true),
      security: () => setSecurity({ initial: null, at: Date.now() }),
      qr: () => setShowNetworkQr("passos"),
      microphone: () => (BACKEND_ON_THIS_PC && !IS_JARVIS_APP ? setShowSettings("microfone") : setShowMicrophoneSelect(true)), // V9.6.3: neste PC, a aba Microfone
      monitors: () => setShowMonitorPanel(true),
      zen: () => setZenMode((z) => !z),
      mic: () => toggleMic(),
      lock: () => returnToWaiting(),
    }[id] || (() => {}))();
  }, [toggleMic, returnToWaiting]);

  // V9.6.3: executa um item do menu por intenção (utils/menu.js); usado pelo menu lateral e pelo menu do perfil
  const runMenu = (item) => {
    // V9.6.3: menu por intenção (utils/menu.js)
    const { type, id, text } = item.run;
    if (type !== "nav") {
      setShowSideNav(false);
      setScreensTab(null); // V9.6.3: a resposta ou o botão agiam por trás da tela que continuava aberta
      if (type === "send") send(text);
      else if (type === "view") { window.dispatchEvent(new CustomEvent("jarvis-view", { detail: id })); }
      else if (id === "controls") window.dispatchEvent(new CustomEvent("jarvis-open-controls"));
      else if (type === "control") window.dispatchEvent(new CustomEvent("jarvis-control", { detail: id }));
      else if (id === "godseye") openGodsEye();
      else runPaletteAction(id);
      return;
    }
    const section = id;
    setActiveSection(section);
    const narrations = {
      chat: "Canal principal de comando ativado.",
      hud: "Projetando interface de widgets e telemetria.",
      water: "Acessando controle de hidratação.",
      briefing: "Carregando briefing diário e notícias.",
      memoria: "Abrindo a memória.",
      fontes: "Abrindo fontes de dados e conexões.",
      financeiro: "Acessando painel do mercado financeiro.",
      monitoramento: "Telemetria de sensores e diagnóstico.",
      logs: "Abrindo registros de eventos e auditoria.",
      configuracoes: "Acessando configurações do sistema.",
      onboarding: "Abrindo os primeiros passos.",
    };
    if (narrations[section]) {
      api("/api/speak", { method: "POST", body: JSON.stringify({ text: narrations[section] }) }).catch(() => {});
    }

    if (section === "chat") {
      setShowSideNav(false);
      setScreensTab(null);
      window.dispatchEvent(new CustomEvent("jarvis-open-chat"));
    } else if (section === "hud") {
      setShowSideNav(false);
      setShowWidgetWorkspace(true);
    } else if (section === "water") {
      setShowSideNav(false);
      send("índice de água");
    } else if (section === "briefing") {
      setShowSideNav(false);
      setScreensTab("briefing");
    } else if (section === "calendario") {
      setShowSideNav(false);
      setCalendario({ vista: "mes", dia: "" }); // V9.6.5
    } else if (section === "fontes") {
      setShowSideNav(false);
      setScreensTab("datasources");
    } else if (section === "memoria") {
      setShowSideNav(false);
      setScreensTab("memory");
    } else if (section === "financeiro") {
      setShowSideNav(false);
      setScreensTab("finance");
    } else if (section === "monitoramento") {
      setShowSideNav(false);
      setScreensTab("system");
    } else if (section === "logs") {
      setShowSideNav(false);
      setShowLogReport(true);
    } else if (section === "configuracoes") {
      setShowSideNav(false);
      setShowSettings(true);
    } else if (section === "onboarding") {
      setShowSideNav(false);
      setShowOnboarding(true);
    }
  };

  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.code === "KeyK" && screen === "main") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [screen]);

  // V9.4: estado da tecla de acesso (a tela bloqueada só sabe SE está ligada, nunca qual é)
  useEffect(() => {
    if (screen !== "lock" && screen !== "main") return undefined;
    const load = () => api("/api/auth/lock-key").then((d) => setLockKeyOn(Boolean(d.enabled))).catch(() => {});
    load();
    window.addEventListener("jarvis-lock-key-changed", load);
    return () => window.removeEventListener("jarvis-lock-key-changed", load);
  }, [screen]);
  // V9.4: Ctrl+V com uma imagem na central abre a análise da foto (como arrastar a imagem)
  useEffect(() => {
    if (screen !== "main") return undefined;
    const onPaste = (e) => {
      const file = pastedImage(e.clipboardData?.items);
      if (!file) return; // texto colado segue normal (inclusive nos campos)
      e.preventDefault();
      openPhotoFile(file);
    };
    window.addEventListener("paste", onPaste);
    return () => window.removeEventListener("paste", onPaste);
  }, [screen, openPhotoFile]);

  // ---- Atalhos: barra de espaço (falar) e Esc (cancelar) ----
  useEffect(() => {
    const onKey = (e) => {
      if (paletteOpen) return; // V9.0: a paleta cuida das próprias teclas
      if (e.code === "Escape") {
        if (showSettings) { setShowSettings(false); return; }
        if (screen === "main") handleCancel();
        return;
      }
      if (screen === "lock" && document.querySelector('[aria-modal="true"]')) return; // V9.6.3: o Diagnóstico aberto cuida das próprias teclas
      if (alarmRef.current) return; // alarme tocando: ENTER/ESC/S ficam com o cartão do alarme
      // V9.4: TECLA DE ACESSO. O PC confere a tecla antes de ligar a câmera; a certa começa o rosto e entra sozinho
      if (screen === "lock" && lockKeyRef.current && (lockPhaseRef.current === "ready" || lockPhaseRef.current === "failed")) {
        const code = lockKeyPress(e);
        if (code) {
          e.preventDefault();
          api("/api/auth/lock-key/check", { method: "POST", body: JSON.stringify({ code }), timeout: 5000 })
            .then((r) => {
              if (r.ok) {
                verify({ trigger: "key", key: code });
                return;
              }
              setKeyShake((n) => n + 1);
              if (r.blocked) setLockMessage("Muitas teclas erradas. Espere 2 minutos ou entre com o PIN.");
            })
            .catch(() => setKeyShake((n) => n + 1));
          return;
        }
      }
      if (screen === "lock") { // V9.6.3: digitar um número já abre o PIN com ele
        const digito = digitoAbrePin(e, { phase: lockPhaseRef.current, hasPin: hasPinRef.current, keyGate: lockKeyRef.current });
        if (digito) {
          e.preventDefault();
          openPin(digito);
          return;
        }
      }
      if (e.code !== "Space" || e.repeat) return;
      const tag = e.target?.tagName;
      if (screen === "lock" && tag === "BUTTON") return; // chegou no botão com o Tab: o espaço aperta o botão
      if (tag === "INPUT" || tag === "TEXTAREA") return; // deixa digitar espaços normalmente
      if (tag === "BUTTON") e.target.blur(); // evita o botão focado disparar um clique extra
      if (screen === "lock") {
        e.preventDefault();
        handleLockContinue();
      } else if ((screen === "main" || screen === "guest") && e.code === "Space") {
        e.preventDefault();
        toggleMic();
      }

    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [screen, handleLockContinue, toggleMic, handleCancel, showSettings, paletteOpen, verify, openPin]);

  // V4.2.2: sons por estado (volume, modo e silêncio vêm das preferências)
  useEffect(() => {
    soundManager.configure({ volume: appPrefs.sfx_volume, mode: appPrefs.sfx_mode, silent: appPrefs.silent_mode });
  }, [appPrefs.sfx_volume, appPrefs.sfx_mode, appPrefs.silent_mode]);
  // V9.6.2: Modo Fã ligado = brilho verde de "central de comando" em volta da central (modo-fa.css)
  const modoFaOn = modoFaLigado(appPrefs);
  const [modoDeAgora, setModoDeAgora] = useState(""); // V9.6.4: Foco, Estúdio, partida...: com eles, o tema de festas espera
  const festa = useFesta(appPrefs, modoDeAgora);
  useEffect(() => {
    applyModoFa(modoFaOn);
    return () => applyModoFa(false);
  }, [modoFaOn]);
  useEffect(() => {
    const onReady = () => soundManager.playListening();
    window.addEventListener("jarvis-mic-ready", onReady);
    return () => window.removeEventListener("jarvis-mic-ready", onReady);
  }, []);
  const prevOrbRef = useRef({ state: "idle", listening: false });
  useEffect(() => {
    const prev = prevOrbRef.current;
    if (screen === "main") {
      // V6.5.17: no navegador, o bipe toca quando o microfone DE FATO começou a ouvir (evento jarvis-mic-ready)
      if (listening && !prev.listening && IS_JARVIS_APP) soundManager.playListening();
      else if (!listening && jarvisState === "idle" && (prev.state === "speaking" || prev.state === "processing")) {
        soundManager.playIdle();
      }
    }
    prevOrbRef.current = { state: jarvisState, listening };
  }, [jarvisState, listening, screen]);

  // V4.2.2: estado do orbe no título da aba (ex.: "● Ouvindo · J.A.R.V.I.S.")
  useEffect(() => {
    document.title = tabTitle({ name: aiName, screen, state: jarvisState, listening, connected });
  }, [aiName, screen, jarvisState, listening, connected]);

  // V9.6.2: a central pega a interface nova sozinha (antes só o Modo Desk e a ilha; ela ficava com a versão antiga
  // até alguém apertar F5). Recarrega só quando não atrapalha (utils/newBuild.js: canReloadCentral).
  const reloadCalmRef = useRef({});
  reloadCalmRef.current = {
    state: jarvisState,
    listening,
    windowOpen: Boolean(pdfWin || crcWin || photoWin || holo || showSettings || agentsOpen || paletteOpen || ideasOpen || notesOpen || saudeAba || calendario),
  };
  useEffect(() => {
    let lastInput = Date.now();
    const touched = () => { lastInput = Date.now(); };
    const events = ["pointerdown", "keydown", "wheel", "touchstart"];
    events.forEach((e) => window.addEventListener(e, touched, { passive: true }));
    const stopWatch = watchNewBuild(() => {
      const el = document.activeElement;
      const typing = Boolean(el && /^(INPUT|TEXTAREA)$/.test(el.tagName) && el.value);
      return canReloadCentral({ ...reloadCalmRef.current, hidden: document.hidden, typing, idleMs: Date.now() - lastInput });
    });
    return () => {
      stopWatch();
      events.forEach((e) => window.removeEventListener(e, touched));
    };
  }, []);

  // V9.6.3: estado do microfone ao abrir e ao reconectar (depois disso, o aviso "microfone" mantém em dia)
  useEffect(() => {
    if (!connected) return undefined;
    let vivo = true;
    api("/api/voice/mic", { timeout: 8000 }).then((m) => vivo && setMic(m)).catch(() => vivo && setMic(null));
    return () => { vivo = false; };
  }, [connected]);

  // ================= Modo Sentinela =================
  const wakeWords = useMemo(
    () => effectiveWakeWords(appPrefs.sentinel_wake_words, aiName),
    [appPrefs.sentinel_wake_words, aiName],
  );
  const unlockTimerRef = useRef(null);

  const askSentinel = useCallback(async (text, voz) => {
    if (!text) return;
    setSentinelReply("Um instante."); // V9.6.3: o pedido pode ser pessoal: não é escrito na tela bloqueada
    try {
      const data = await api("/api/chat", { method: "POST", body: JSON.stringify({ message: text, voz }) });
      setSentinelReply(data.response || "");
      if (data.action === "unlock_only") {
        // Pedido só de liberar (digitado ou sem o reconhecimento local): escaneia sem pedido pendente
        if (screenRef.current === "lock" && (lockPhaseRef.current === "ready" || lockPhaseRef.current === "failed")) {
          verify({ trigger: "wake" });
        }
      } else if (data.action === "unlock" || data.requires_unlock) {
        // Guarda o pedido e, quando a fala terminar, abre a câmera para o escaneamento
        setPendingRequest(text);
        const started = Date.now();
        clearInterval(unlockTimerRef.current);
        unlockTimerRef.current = setInterval(() => {
          const elapsed = Date.now() - started;
          if ((elapsed > 900 && !busyRef.current) || elapsed > 9000) {
            clearInterval(unlockTimerRef.current);
            if (screenRef.current === "lock" && (lockPhaseRef.current === "ready" || lockPhaseRef.current === "failed")) {
              verify({ trigger: "button" });
            }
          }
        }, 300);
      }
    } catch (err) {
      setSentinelReply(err.status === 409 ? "" : err.message);
    }
  }, [verify]);

  useEffect(() => () => clearInterval(unlockTimerRef.current), []);

  // V4.2.2: "abrir central" / "liberar" no Sentinela: vai direto para o escaneamento (sem IA e sem pedido pendente)
  const unlockByVoice = useCallback(() => {
    if (screenRef.current !== "lock") return;
    if (lockPhaseRef.current !== "ready" && lockPhaseRef.current !== "failed") return;
    setPendingRequest(null);
    setSentinelReply("Escaneando, senhor.");
    verify({ trigger: "wake" });
  }, [verify]);

  lockVoiceRef.current = (dito, voz) => {
    if (lockPhaseRef.current !== "ready" && lockPhaseRef.current !== "failed") return undefined;
    return matchUnlock(dito, wakeWords) ? unlockByVoice() : askSentinel(stripWake(dito, wakeWords), voz);
  };

  // Rosto não reconhecido no Sentinela: nega, descarta o pedido e volta a dormir
  useEffect(() => {
    if (screen !== "lock" || lockPhase !== "failed") return undefined;
    if (pendingRequestRef.current) setPendingRequest(null);
    if (!appPrefs.sentinel_enabled) return undefined;
    const t = setTimeout(() => {
      if (lockPhaseRef.current === "failed") setLockPhase("ready");
    }, 4000);
    return () => clearTimeout(t);
  }, [screen, lockPhase, appPrefs.sentinel_enabled]);

  // Legenda da Sentinela some sozinha
  useEffect(() => {
    if (!sentinelReply) return undefined;
    const t = setTimeout(() => setSentinelReply(""), tempoDaLegenda(sentinelReply));
    return () => clearTimeout(t);
  }, [sentinelReply]);

  // Pedido pendente do Sentinela: executa assim que a central abrir e o JARVIS ficar livre
  useEffect(() => {
    if (!pendingToRun || screen !== "main" || jarvisState !== "idle") return undefined;
    const t = setTimeout(() => {
      const text = pendingToRun;
      setPendingToRun(null);
      send(text);
    }, 700);
    return () => clearTimeout(t);
  }, [pendingToRun, screen, jarvisState, send]);

  // V9.6.8: a central diz por que abriu, uma vez por entrada
  const motivoDitoRef = useRef(false);
  useEffect(() => {
    if (screen !== "main") { motivoDitoRef.current = false; return; }
    if (motivoDitoRef.current) return;
    motivoDitoRef.current = true;
    api("/api/access/abertura").then((r) => {
      const texto = screenRef.current === "main" ? porQueAbriu(r?.abertura, { semLeitura: semLeituraRef.current }) : "";
      if (texto) setNotice(texto);
    }).catch(() => {}); // sem a resposta, só não diz o motivo
  }, [screen]);

  // ================= Estado de acesso vindo do backend =================
  useEffect(() => {
    if (!accessInfo) return;
    if (accessInfo.effective === "locked" && screenRef.current === "main") {
      returnToWaiting(false); // ex.: "Jarvis, bloquear", reverificação falhou ou backend reiniciou
    }
    // V9.6.3: "modo família" pela voz troca a tela; o rosto conferido (sem ser só para um pedido) entra na central
    const naVisita = screenRef.current === "guest";
    if (accessInfo.familia === "ligada" && ["main", "lock"].includes(screenRef.current)) {
      Promise.resolve(returnToWaiting(false)).then(() => {
        setGuestReply("");
        setScreen("guest");
      });
    } else if (naVisita && accessInfo.effective === "unlocked" && !accessInfo.familia) {
      enterMainRef.current(undefined, { resume: true, semLeitura: true }); // V9.6.8: aqui ninguém olhou para a câmera desta tela
    } else if (naVisita && accessInfo.effective === "locked") {
      setScreen("lock");
    }
  }, [accessInfo, screen, returnToWaiting]); // screen: recarregar a página com o modo família ligado volta para ele

  useEffect(() => {
    const onDenied = (e) => {
      if (e.detail?.code === "locked" && screenRef.current === "main") returnToWaiting(false);
    };
    window.addEventListener("jarvis_access_denied", onDenied);
    return () => window.removeEventListener("jarvis_access_denied", onDenied);
  }, [returnToWaiting]);

  useEffect(() => { if (screen !== "main") { setSaudeAba(""); setCalendario(null); } }, [screen]); // V9.6.3: bloqueou ou chegou visita: o diário fecha e não reabre sozinho

  // ================= Seção 17.5: bloqueio por ausência =================
  const lastActivityRef = useRef(Date.now());
  const relockCheckingRef = useRef(false);
  const relockStateRef = useRef({});
  relockStateRef.current = { jarvisState, listening, recheckOpen, scanning: faceScan.status === "scanning", relockWarning };
  useEffect(() => {
    const minutes = Number(appPrefs.lock_auto_relock_minutes) || 0;
    if (screen !== "main" || !minutes || !hasPhoto) {
      setRelockWarning(null);
      return undefined;
    }
    lastActivityRef.current = Date.now();
    const bump = () => {
      lastActivityRef.current = Date.now();
      if (relockStateRef.current.relockWarning != null) setRelockWarning(null);
    };
    const events = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"];
    events.forEach((ev) => window.addEventListener(ev, bump, { passive: true }));
    const timer = setInterval(async () => {
      const st = relockStateRef.current;
      if (st.jarvisState !== "idle" || st.listening || st.recheckOpen || st.scanning) {
        lastActivityRef.current = Date.now(); // falando, ouvindo ou verificando: não bloqueia
        return;
      }
      if (st.relockWarning != null || relockCheckingRef.current) return;
      if (Date.now() - lastActivityRef.current < minutes * 60_000) return;
      if (appPrefsRef.current.lock_presence_check && !TELA_REMOTA) {
        relockCheckingRef.current = true;
        const seen = async () => {
          try { return Boolean((await api("/api/face/present")).face_seen); } catch { return false; }
        };
        const first = await seen();
        const second = first ? true : await new Promise((r) => setTimeout(async () => r(await seen()), 10_000));
        relockCheckingRef.current = false;
        if (first || second) {
          lastActivityRef.current = Date.now();
          return;
        }
      }
      setRelockWarning(RELOCK_WARNING_S);
    }, 2000); // V8.13.1: confere a cada 2 s (antes 5 s: até 5 s a mais para começar o aviso)
    return () => {
      clearInterval(timer);
      events.forEach((ev) => window.removeEventListener(ev, bump));
    };
  }, [screen, appPrefs.lock_auto_relock_minutes, hasPhoto]);

  useEffect(() => {
    if (relockWarning == null) return undefined;
    if (relockWarning <= 0) {
      setRelockWarning(null);
      returnToWaiting(true);
      return undefined;
    }
    const t = setTimeout(() => setRelockWarning((n) => (n == null ? null : n - 1)), 1000);
    return () => clearTimeout(t);
  }, [relockWarning, returnToWaiting]);

  // Aviso discreto (ex.: playlist de abertura indisponível)
  useEffect(() => {
    const onNotice = (e) => setNotice(e.detail || "");
    window.addEventListener("jarvis_notice", onNotice);
    return () => window.removeEventListener("jarvis_notice", onNotice);
  }, []);
  useEffect(() => {
    if (!notice) return undefined;
    const t = setTimeout(() => setNotice(""), notice.startsWith("Aberta ") ? 8000 : 5000);
    return () => clearTimeout(t);
  }, [notice]);

  useEffect(() => {
    if (!summaryActive) return undefined;
    const t = setTimeout(() => setSummaryActive(false), 25_000);
    return () => clearTimeout(t);
  }, [summaryActive]);

  // Botão "Modo Sentinela" do menu de controles: liga o layout Sentinela e bloqueia a central
  const enterSentinelMode = useCallback(async () => {
    try {
      // Sempre grava: a cópia local das preferências pode estar desatualizada
      const updated = await api("/api/prefs", { method: "PATCH", body: JSON.stringify({ sentinel_enabled: true }) });
      handlePrefsChange(updated);
    } catch (err) {
      setError(err.message);
      return;
    }
    if (!hasPhoto) {
      setError("Cadastre uma foto de perfil para usar o Modo Sentinela.");
      return;
    }
    returnToWaiting(true);
  }, [handlePrefsChange, hasPhoto, returnToWaiting]);

  // ================= V6.0: app do celular — atalhos, compartilhar e digital =================
  const [shareItem, setShareItem] = useState(null); // { text, subject } vindo do "Compartilhar -> JARVIS"
  const [bioOffer, setBioOffer] = useState(false);
  const queuedAppCmd = useRef(null); // { listen } | { say } esperando entrar na central
  // "Jarvis" ouvido (ou outra tela falando): só com o microfone aberto de verdade
  const heardAwake = !listening && jarvisState === "idle" && connected && (mic?.estado === "ouvindo" || (wakeUntil > 0 && mic?.estado !== "desligado"));
  const sendRef = useRef(send);
  sendRef.current = send;
  // V9.0: voltou a "em espera": manda o próximo da fila
  useEffect(() => {
    if (!canDrain(jarvisState, busyRef.current, pendingRef.current)) return undefined;
    const t = setTimeout(() => {
      if (!canDrain(jarvisState, busyRef.current, pendingRef.current)) return;
      const next = pendingRef.current.shift();
      setQueued(pendingRef.current.map((p) => p.text));
      sendRef.current(next.text, next.endpoint, next.voz);
    }, 250);
    return () => clearTimeout(t);
  }, [jarvisState, queued]);
  const toggleMicRef = useRef(toggleMic);
  toggleMicRef.current = toggleMic;
  const listeningRef = useRef(listening);
  listeningRef.current = listening;

  const runAppCmd = useCallback((cmd) => {
    if (!cmd) return;
    if (cmd.listen && !listeningRef.current) toggleMicRef.current();
    if (cmd.say) sendRef.current(cmd.say);
  }, []);

  const unlockWithDevice = useCallback(async (secret) => {
    setPinState((cur) => ({ ...cur, busy: true, message: "", erro: "" }));
    entradaRef.current.pin += 1;
    let valeu = false;
    try {
      await entradaRef.current.pedido?.catch(() => {});
      const data = await api("/api/auth/device/unlock", { method: "POST", body: JSON.stringify({ secret }) });
      if (data.verified) {
        valeu = true;
        setPinState({ busy: false, message: "", erro: "", lockedUntil: null, initial: "" });
        setName(data.name ?? "");
        setLockMessage(data.message ?? "");
        setLockPhase("verified");
      } else {
        try { window.JarvisApp?.forgetBiometric?.(); } catch { /* app antigo */ }
        recusou({ erro: "digital", message: data.message ?? "" });
      }
    } catch (err) {
      recusou(erroDaEntrada(err));
    } finally {
      fechaTentativa("pin", valeu);
    }
  }, [recusou, fechaTentativa]);

  useEffect(() => {
    if (!IS_JARVIS_APP) return undefined;
    const onListen = () => {
      if (screenRef.current === "main") runAppCmd({ listen: true });
      else queuedAppCmd.current = { listen: true };
    };
    const onSay = (e) => {
      const text = String(e.detail?.text || "").trim();
      if (!text) return;
      if (screenRef.current === "main") runAppCmd({ say: text });
      else queuedAppCmd.current = { say: text };
    };
    const onShare = (e) => {
      const text = String(e.detail?.text || "").trim();
      if (text) setShareItem({ text: text.slice(0, 2000), subject: String(e.detail?.subject || "") });
    };
    const onBio = (e) => {
      const d = e.detail || {};
      if (d.action === "unlock" && d.secret) unlockWithDevice(d.secret);
      else if (d.action === "saved") setNotice(d.message || "Digital ativada.");
      else if (d.action === "error" && d.message) {
        if (screenRef.current === "lock") recusou({ erro: "digital", message: d.message });
        else setPinState((cur) => ({ ...cur, message: d.message }));
      }
    };
    window.addEventListener("jarvis-app-listen", onListen);
    window.addEventListener("jarvis-app-say", onSay);
    window.addEventListener("jarvis-app-share", onShare);
    window.addEventListener("jarvis-app-biometric", onBio);
    return () => {
      window.removeEventListener("jarvis-app-listen", onListen);
      window.removeEventListener("jarvis-app-say", onSay);
      window.removeEventListener("jarvis-app-share", onShare);
      window.removeEventListener("jarvis-app-biometric", onBio);
    };
  }, [runAppCmd, unlockWithDevice, recusou]);

  // Entrou na central: roda o atalho que estava esperando e, se entrou pelo PIN no app, oferece a digital
  useEffect(() => {
    if (screen !== "main") return undefined;
    const t = setTimeout(() => {
      const cmd = queuedAppCmd.current;
      queuedAppCmd.current = null;
      runAppCmd(cmd);
    }, 1200);
    if (IS_JARVIS_APP && pinEnteredRef.current) {
      pinEnteredRef.current = false;
      let asked = false;
      try { asked = localStorage.getItem("jarvis.bio.asked") === "1"; } catch { /* sem armazenamento */ }
      try {
        if (!asked && window.JarvisApp?.canUseBiometric?.() && !window.JarvisApp?.hasBiometric?.()) setBioOffer(true);
      } catch { /* app antigo, sem digital */ }
    }
    return () => clearTimeout(t);
  }, [screen, runAppCmd]);

  // Bloqueio no app com a digital ativada: já pede a digital ao abrir (cancelar = usar o PIN)
  useEffect(() => {
    if (!IS_JARVIS_APP || screen !== "lock") return undefined;
    let has = false;
    try { has = Boolean(window.JarvisApp?.hasBiometric?.()); } catch { has = false; }
    if (!has) return undefined;
    const t = setTimeout(() => { try { window.JarvisApp.biometricUnlock(); } catch { /* sem digital */ } }, 700);
    return () => clearTimeout(t);
  }, [screen]);

  const enableBiometric = useCallback(async () => {
    setBioOffer(false);
    try { localStorage.setItem("jarvis.bio.asked", "1"); } catch { /* sem armazenamento */ }
    try {
      const key = await api("/api/auth/device/enroll", { method: "POST", body: JSON.stringify({ name: "Celular" }) });
      window.JarvisApp?.saveDeviceSecret?.(key.secret);
    } catch (err) {
      setNotice(`Não consegui ativar a digital: ${err.message}`);
    }
  }, []);

  const shareActions = shareItem ? [
    { icon: "✦", label: "Resumir", say: `Resuma em poucas frases: ${shareItem.text}` },
    { icon: "✎", label: "Anotar", say: `anota: ${shareItem.text.slice(0, 280)}` },
    { icon: "⏰", label: "Lembrar amanhã", say: `me lembra amanhã às 9 de ver ${shareItem.subject || shareItem.text.slice(0, 120)}` },
    { icon: "🛒", label: "Lista de compras", say: `coloca ${shareItem.text.slice(0, 120)} na lista` },
  ] : [];

  // ================= Telas =================
  if (cloudMode && !cloudActive && CLOUD_AVAILABLE && screen === "boot") {
    return (
      <CloudMode
        onReady={(info) => {
          // V6.6.5: a central de sempre, com a nuvem no lugar do PC
          installCloudShim(info);
          rememberLogin();
          setShowOnboarding(false); // quem usa a nuvem já conhece o JARVIS
          setCloudActive(true);
          setTimeout(() => boot(), 0);
        }}
        onBack={cloudRequested() ? null : () => setCloudMode(false)}
      />
    );
  }

  if (screen === "boot") {
    const returningUser = hasLoggedBefore();
    return (
      <div className="ls-container">
        <div className="ls-bracket ls-bracket-tl" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-tr" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-bl" aria-hidden="true" />
        <div className="ls-bracket ls-bracket-br" aria-hidden="true" />

        <div className="ls-header">
          <div className="ls-status-pill">
            <span className="ls-dot" />
            <span>SEQUÊNCIA DE INICIALIZAÇÃO NEURAL</span>
          </div>
        </div>

        {/* V4.2.2: boas-vindas com o logo Núcleo animado e o nome desenhado em traço */}
        <div className="ls-orb-wrapper" style={{ padding: "20px" }}>
          <WelcomeLogo name={aiName} />
        </div>
        <p className="ls-subbrand" style={{ textAlign: "center" }}>CENTRAL PESSOAL · v{APP_VERSION}</p>

        <div className="ls-status-box">
          {updating ? (
            <>
              <UpdateSteps updating={updating} pct={updatePct} current={APP_VERSION} />
            </>
          ) : bootError && bootOffline && BACKEND_ON_THIS_PC && !IS_JARVIS_APP && returningUser ? (
            <>
              {/* V5.2: quem já usa o JARVIS aqui não vê o manual: só "reconectando", e entra sozinho.
                  V8.12.3: com o estado ao vivo (procurando há quanto tempo, tentativas, sempre ligado) */}
              <BootReconnect
                probe={probe}
                launchState={launchState}
                onLaunch={() => launchJarvis()}
                onUpdate={() => launchJarvis("atualizar")}
                onRetry={boot}
                onCloud={CLOUD_AVAILABLE ? () => setCloudMode(true) : null}
              />
            </>
          ) : bootError && bootOffline && BACKEND_ON_THIS_PC && !IS_JARVIS_APP ? (
            <>
              {/* Primeira vez neste navegador: passo a passo curto para ligar o JARVIS do PC */}
              <div className="ls-title is-amber">VAMOS LIGAR O SEU JARVIS</div>
              <ol className="ls-boot-steps">
                <li><span><b>Toque em LIGAR O JARVIS</b> e permita abrir o programa.</span></li>
                <li><span><b>Deixe esta página aberta.</b> Quando ele responder, eu verifico seu rosto e abro a central.</span></li>
                <li><span><b>Da próxima vez</b> eu já reconheço este navegador e entro sozinho.</span></li>
              </ol>
              <div className="ls-boot-actions">
                <button type="button" onClick={launchJarvis} disabled={launchState === "trying"} className="ls-btn-main">
                  <span>{launchState === "trying" ? "ABRINDO…" : "LIGAR O JARVIS"}</span>
                </button>
                <button type="button" onClick={boot} className="ls-chip">TENTAR AGORA</button>
                {CLOUD_AVAILABLE && <button type="button" onClick={() => setCloudMode(true)} className="ls-chip">USAR PELA NUVEM</button>}
              </div>
              {launchState === "missing" ? (
                <div className="ls-launch-missing" role="alert">
                  <b>O JARVIS ainda não respondeu.</b>
                  <span>Se o Chrome não perguntou nada ao tocar em LIGAR, o botão não está ativado neste PC: na pasta do JARVIS, dê duplo clique em <b>Instalar-Botao-Ligar.bat</b> (só uma vez) e toque de novo. Ou ligue pelo <b>Iniciar-JARVIS.bat</b>: esta página entra sozinha.</span>
                </div>
              ) : (
                <p className="ls-hint ls-boot-wait" style={{ marginTop: "4px" }}>
                  {launchState === "opening" ? "Ligando o JARVIS… pode levar 1 ou 2 minutos." : launchState === "asked" ? "O Chrome perguntou se pode abrir o programa? Clique em Abrir (e marque para sempre permitir)." : "Aguardando o JARVIS responder…"}
                </p>
              )}
              <details className="ls-boot-help">
                <summary>Já está ligado e não entra?</summary>
                <p>O Chrome precisa permitir o <b>acesso à rede local</b> para este site: clique no ícone ao lado do endereço › Acesso à rede local › Permitir, e recarregue.</p>
              </details>
            </>
          ) : bootError ? (
            <>
              <div className="ls-title is-failed">FALHA NA CONEXÃO COM O BACKEND</div>
              <p className="max-w-md text-sm text-red-300" style={{ margin: "8px 0" }}>{bootError}</p>
              <button
                type="button"
                onClick={boot}
                className="ls-btn-main"
                style={{ marginTop: "12px" }}
              >
                <span>TENTAR NOVAMENTE</span>
              </button>
              {bootOffline && CLOUD_AVAILABLE && (
                <button type="button" onClick={() => setCloudMode(true)} className="ls-chip" style={{ marginTop: "10px" }}>USAR PELA NUVEM</button>
              )}
            </>
          ) : (
            <>
              <div className="ls-title">ESTABELECENDO ENLACE NEURAL...</div>
              <div className="ls-hint">Carregando módulos cognitivos e verificando serviços locais</div>
            </>
          )}
        </div>

        {showLogReport && <LogReportWidget api={api} onClose={() => setShowLogReport(false)} />}

        <footer className="ls-footer">
          <span>PORTA 8000 · WEBSOCKET LOCALHOST · MODO TÁTICO</span>
        </footer>
        <BlueprintStamp sheet="INICIALIZAÇÃO" />
      </div>
    );
  }

  if (screen === "newprofile") {
    return (
      <NewProfileScreen
        api={api}
        onCancel={() => { setLockPhase("ready"); setScreen("lock"); }}
        onCreated={(res) => {
          setName(res.name || "");
          setHasPhoto(true);
          setPhotoVersion(Date.now());
          if (res.access) setAccessInfo(res.access);
          setWelcomeName(res.name || "");
          enterMain(microphoneId, { skipSummary: true });
        }}
      />
    );
  }

  if (screen === "enroll") {
    return (
      <EnrollScreen
        initialName={name}
        onSave={saveProfile}
        onSkip={() => {
          if (hasPhoto) {
            setLockPhase("ready");
            setScreen("lock");
          } else {
            enterMain();
          }
        }}
        saving={saving}
        error={enrollError}
      />
    );
  }

  if (screen === "lock") {
    return (
      <>
        {alarmOverlay}
        <LockScreen
          api={api}
          prefs={appPrefs}
          festa={festa}
          phase={lockPhase}
          motivo={lockMotivo.motivo}
          quieto={lockMotivo.quieto}
          message={lockMessage}
          abrindo={!pinReset}
          hasPin={hasPin}
          onFace={handleLockContinue}
          onPin={openPin}
          onCancelScan={cancelScan}
          pin={pinReset ? {
            title: pinReset.step === "confirm" ? "Repita o PIN novo" : "PIN novo",
            onSubmit: submitNewPin,
            onCancel: () => { setPinReset(null); setLockPhase("ready"); travarDeNovo(); }, // o rosto já tinha aberto o PC
            busy: pinState.busy,
            message: pinState.message,
          } : {
            onSubmit: submitPin,
            onCancel: cancelScan, // Voltar cancela também a leitura do rosto que estiver por trás
            onUnlock: pinLiberado,
            onIdle: () => { if (lockPhaseRef.current === "pin") cancelScan(); },
            busy: pinState.busy,
            message: pinState.message,
            erro: pinState.erro,
            lockedUntil: pinState.lockedUntil,
            initial: pinState.initial,
            onForgot: BACKEND_ON_THIS_PC && !IS_JARVIS_APP ? forgotPin : null,
          }}
          liveScan={faceScan.mode === "recheck" ? null : faceScan}
          phoneApp={TELA_REMOTA}
          onBiometric={IS_JARVIS_APP && (() => { try { return window.JarvisApp?.hasBiometric?.(); } catch { return false; } })()
            ? () => window.JarvisApp.biometricUnlock() : null}
          lockKeyOn={lockKeyOn && !TELA_REMOTA}
          keyShake={keyShake}
          connected={connected}
          jarvisState={jarvisState}
          listening={listening || heardAwake}
          caption={sentinelReply}
          micStatus={IS_JARVIS_APP ? null : <MicStatus mic={mic} connected={connected} listening={listening} remoto={TELA_REMOTA} soVer />}
          onGuest={appPrefs.lock_guest_enabled ? enterGuest : null}
          onNewProfile={TELA_REMOTA || !hasPin ? null : () => setScreen("newprofile")} // sem PIN do dono, só com a central aberta
          onUpdate={IS_JARVIS_APP ? updateApp : BACKEND_ON_THIS_PC ? updateJarvis : null}
          updateCount={updateInfo?.available ? updateInfo.count : 0}
          updateNote={appUpdateNote}
          updateProgress={appUpdatePct}
          deskOn={deskMode}
          silent={Boolean(appPrefs.silent_mode)}
        />
        {diagOpen && <DiagnosticPanel api={api} connected={connected} onClose={() => setDiagOpen(false)} />}
      </>
    );
  }

  if (screen === "guest") {
    return (
      <GuestScreen
        api={api}
        jarvisState={jarvisState}
        listening={listening}
        interim={interim}
        onToggleMic={toggleMic}
        onExit={exitGuest}
        onAsk={guestSend}
        reply={guestReply}
        cards={guestCards}
        onCardsDone={() => { setGuestCards([]); setGuestReply(""); }}
        familia={accessInfo?.familia || ""}
      />
    );
  }

  const busy = jarvisState !== "idle";
  const openGodsEye = () => {
    setGodsEyeOpen(true);
    soundManager.playSuccess();
  };
  const stateLabel = listening || heardAwake ? "Ouvindo" : STATE_LABEL[jarvisState];
  // V6.5.18: na Área Limpa, a janelinha do chat ficava aberta para sempre depois da primeira resposta.
  // Agora some sozinha 45 s depois da última conversa (ou do último toque nela).
  const showConversation = listening || busy || jarvisState === "speaking" || chatFresh;
  const sessionSeconds = Math.floor(sessionElapsed / 1000);
  const sessionClock = [Math.floor(sessionSeconds / 3600), Math.floor((sessionSeconds % 3600) / 60), sessionSeconds % 60]
    .map((value) => String(value).padStart(2, "0"))
    .join(":");

  return (
    <>
      <OfflineBanner connected={connected} />
      {alarmOverlay}
      {showOnboarding && (
        <Onboarding
          aiName={aiName}
          api={api}
          onDone={() => setShowOnboarding(false)}
        />
      )}
      {showBioScan && (
        <BioScanModal
          api={api}
          operatorName={name || "Patrick"}
          onClose={() => setShowBioScan(false)}
        />
      )}
      {deepSearchData && (
        <DeepSearchModal
          data={deepSearchData}
          holdOpen={jarvisState === "speaking"} // V6.5.6: não fecha sozinha enquanto o JARVIS lê a resposta
          onClose={() => setDeepSearchData(null)}
          onDeepSearch={(query) => {
            setDeepSearchData(null);
            api("/api/search/execute", {
              method: "POST",
              body: JSON.stringify({ query, mode: "deep" }),
            })
              .then((data) => {
                if (data?.cards) {
                  setResponseCards(data.cards);
                  const deepCard = data.cards.find((c) => c.type === "deep_search");
                  if (deepCard) setDeepSearchData(deepCard.data);
                }
              })
              .catch((err) => {
                setError(err.message);
              });
          }}
        />
      )}
      {searchModePromptData && (
        <SearchModePromptModal
          data={searchModePromptData}
          onSelect={handleSelectSearchMode}
          onClose={() => setSearchModePromptData(null)}
        />
      )}
      {deviceTest && <DeviceTestModal device={deviceTest} onClose={() => setDeviceTest(null)} />}
      {recheckOpen && (
        <FaceRecheckPanel
          scan={faceScan}
          onClose={() => {
            clearTimeout(recheckTimerRef.current);
            setRecheckOpen(false);
          }}
        />
      )}
      {notice && <div className="notice-toast" role="status">{notice}</div>}
      {brandingOpen && <BrandingBook onClose={() => setBrandingOpen(false)} />}
      {optimizerOpen && <OptimizerPanel api={api} onClose={() => setOptimizerOpen(false)} />}
      {notesOpen && <ReleaseNotes highlight={notesOpen.highlight} onClose={() => setNotesOpen(null)} />}
      {diagOpen && <DiagnosticPanel api={api} connected={connected} onClose={() => setDiagOpen(false)} />}
        {pcScan && <PcScanPanel key={pcScan.at} api={api} initial={pcScan.data} onClose={() => setPcScan(null)} />}
      <RecordingBadge onStop={(t) => send(t)} /* V9.4: ⏺ GRAVANDO do modo gravar */ />
      <MissionCard onCommand={(t) => send(t)} /* V9.6.2: passos e progresso da Missão */ />
      {audioOpen && <AudioSettingsModal api={api} onClose={() => setAudioOpen(false)} onMicChange={setMicrophoneId} />}
      {updateSoon && <UpdateSoon api={api} soon={updateSoon} onClose={() => setUpdateSoon(null)} /* V9.4.1 */ />}
      <ReminderDue api={api} items={remindersDue} onDone={doneReminder} /* V9.5.6 */ />
      {logsOpen && <LogsWindow api={api} onClose={() => setLogsOpen(false)} />}
      {ideasOpen && <IdeasPad api={api} onClose={() => setIdeasOpen(false)} /* V9.5.6 */ />}
      {saudeAba && <DiarioSaude api={api} aba={saudeAba} onClose={() => setSaudeAba("")} /* V9.6.3 (Baymax) */ />}
      {reactorOpen && <ReactorStudio onClose={() => setReactorOpen(false)} />}
      {reminderOpen && (
        <ReminderModal api={api} onClose={() => setReminderOpen(false)}
          onSaved={() => { window.dispatchEvent(new CustomEvent("jarvis-reminders-changed")); setNotice("Lembrete criado. Ele está na central."); }} />
      )}
      {photoDrag && <div className="ph-drop" aria-hidden="true"><div>🖼 SOLTE A IMAGEM OU O PDF AQUI<small>Imagem: o JARVIS analisa, lê, pesquisa ou explica. PDF: ele abre e lê em voz alta. Nada é guardado.</small></div></div>}
      {photoWin && (
        <PhotoPanel
          key={photoWin.at}
          api={api}
          photo={photoWin.dataUrl}
          onClose={() => setPhotoWin(null)}
          onSpeak={(t, speed) => api("/api/speak", { method: "POST", body: JSON.stringify({ text: t, speed }) }).catch(() => {})}
          onOpenHolo={(topic, photo) => {
            setPhotoWin(null);
            setResponseCards([]);
            setHolo({ kind: "apresentacao", query: topic, photo, at: Date.now() });
          }}
        />
      )}
      {desktopDl && <DesktopDownload api={api} onClose={() => setDesktopDl(false)} />}
      <TimerPill api={api} variant={deskMode ? "desk" : "hud"} controls />{/* V9.6.2: timer sempre à vista */}
      {deskMode && (
        <DeskApp
          api={api}
          aiName={aiName === "J.A.R.V.I.S." ? "JARVIS" : aiName}
          userName={name}
          jarvisState={jarvisState}
          mic={mic}
          connected={connected}
          opening={opening}
          listening={listening || heardAwake}
          interim={heardAwake ? "Pode falar, senhor…" : interim}
          userText={userText}
          response={response}
          responseCards={responseCards}
          error={error}
          streamText={stream.text}
          onStop={stopTurn}
          send={(t) => send(t)}
          onToggleMic={toggleMic}
          onClassic={() => window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: false }))}
          onLock={returnToWaiting}
          onOpenSettings={() => setShowSettings(true)}
          onOpenQr={() => setShowNetworkQr(true)}
          updateInfo={updateInfo?.available ? updateInfo : null}
          onUpdate={canSelfUpdate ? updateJarvis : null}
          onRename={(n) => api("/api/prefs", { method: "PATCH", body: JSON.stringify({ ai_name: n.trim() }) })
            .then((d) => setAiName(d.ai_name ? d.ai_name.toUpperCase() : "J.A.R.V.I.S.")).catch(() => {})}
        />
      )}
      {pdfWin && (
        <PdfReader key={pdfWin.at} api={api} source={pdfWin.source} onClose={() => setPdfWin(null)} onOpenBook={openBook}
          onBook={(id) => setPdfWin((w) => (w && w.livroId !== id ? { ...w, livroId: id } : w))} />
      )}
      {crcWin && (
        <CriacoesWindow key={crcWin.at} api={api} initial={crcWin.initial} onClose={() => setCrcWin(null)} onOpenBook={openBook} />
      )}
      {security && screen === "main" && (
        <SecurityReport key={security.at} api={api} initial={security.initial} autoClose={Boolean(security.auto)} onClose={() => setSecurity(null)} />
      )}
      {paletteOpen && screen === "main" && (
        <CommandPalette api={api} actions={paletteActions} onClose={() => setPaletteOpen(false)}
          onSend={(t) => send(t)} onAction={runPaletteAction} />
      )}
      {queued.length > 0 && (
        <div className="turn-queue" role="status" aria-live="polite">
          <span className="turn-queue-tag">NA FILA</span>
          {queued.map((q, i) => <span key={q} className="turn-queue-item">{i + 1}. {q.length > 60 ? `${q.slice(0, 57)}…` : q}</span>)}
          <button type="button" className="turn-queue-clear" title="Esvaziar a fila"
            onClick={() => { pendingRef.current = []; setQueued([]); }}>×</button>
        </div>
      )}
            {quickCard && !holo && (
        <QuickCard key={quickCard.at} card={quickCard} onClose={() => setQuickCard(null)}
          onHolo={() => { setQuickCard(null); setHolo({ kind: "apresentacao", query: quickCard.pergunta, at: Date.now() }); }} />
      )}
      {holo && (
        <HoloStage
          api={api}
          request={holo}
          onClose={() => setHolo(null)}
          onSend={(t) => send(t)}
          onSpeak={(t, speed) => api("/api/speak", { method: "POST", body: JSON.stringify({ text: t, speed }) }).catch(() => {})}
          onStop={() => api("/api/cancel", { method: "POST" }).catch(() => {})}
          onPrefetch={(texts, speed) => api("/api/tts/prefetch", { method: "POST", body: JSON.stringify({ texts, speed }) }).catch(() => {})}
        />
      )}
      {agentsOpen && (
        <AgentsHub
          api={api}
          initialAgent={agentsOpen.agent || "mercado"}
          onClose={() => setAgentsOpen(false)}
          onSend={(t) => { setAgentsOpen(false); send(t); }}
          onOpenHolo={(tema) => { setAgentsOpen(false); setResponseCards([]); setHolo({ kind: "apresentacao", query: tema, at: Date.now() }); }}
        />
      )}
      {cameraWin && (
        <CameraWindow
          api={api}
          autoShot={cameraWin.auto}
          autoAsk={cameraWin.ask || ""}
          onClose={() => setCameraWin(null)}
          onAnswer={(t) => {
            if (!t) return;
            setResponse(t);
            api("/api/speak", { method: "POST", body: JSON.stringify({ text: t }) }).catch(() => {});
          }}
        />
      )}
      {agentLink && (
        <a className="notice-toast agent-link" href={agentLink.url} target="_blank" rel="noreferrer" onClick={() => setAgentLink(null)}>
          {agentLink.label} ›
        </a>
      )}
      {/* V6.0: "Compartilhar -> JARVIS" */}
      <AvisosDoCelular pronto={screen === "main"} onPedir={send} />
      {shareItem && createPortal(
        <div className="ld-overlay" role="dialog" aria-modal="true" aria-label="Compartilhado com o JARVIS" onClick={(e) => { if (e.target === e.currentTarget) setShareItem(null); }}>
          <section className="ld-card app-share">
            <header className="ld-head">
              <span className="lc-label">COMPARTILHADO COM O JARVIS</span>
              <button type="button" className="ld-x" onClick={() => setShareItem(null)} aria-label="Fechar">✕</button>
            </header>
            <p className="app-share-text">{shareItem.subject ? <b>{shareItem.subject}<br /></b> : null}{shareItem.text.slice(0, 300)}{shareItem.text.length > 300 ? "…" : ""}</p>
            <div className="app-share-actions">
              {shareActions.map((a) => (
                <button key={a.label} type="button" className="hl-quick-btn" onClick={() => { setShareItem(null); send(a.say); }}>
                  <i aria-hidden="true">{a.icon}</i>{a.label}
                </button>
              ))}
            </div>
          </section>
        </div>,
        document.body,
      )}
      {/* V6.0: depois de entrar pelo PIN no app, oferece a digital */}
      {bioOffer && createPortal(
        <div className="ld-overlay" role="dialog" aria-modal="true" aria-label="Entrar com a digital">
          <section className="ld-card app-bio">
            <header className="ld-head"><span className="lc-label">ENTRAR COM A DIGITAL</span></header>
            <p className="ld-text" style={{ textTransform: "none" }}>Quer entrar no JARVIS só encostando o dedo, sem digitar o PIN? Dá para desligar quando quiser.</p>
            <div className="app-share-actions">
              <button type="button" className="hl-quick-btn" onClick={enableBiometric}><i aria-hidden="true">👆</i>Ativar a digital</button>
              <button type="button" className="hl-quick-btn" onClick={() => { setBioOffer(false); try { localStorage.setItem("jarvis.bio.asked", "1"); } catch { /* ok */ } }}>Agora não</button>
            </div>
          </section>
        </div>,
        document.body,
      )}
      {fanModeEnabled && <FanGoalOverlay event={fanEvent} onDone={clearFanEvent} />}
      {briefingAsk && (
        <div className="bask-root" role="dialog" aria-modal="false" aria-labelledby="bask-title">
          <span className="bask-eyebrow">BRIEFING DE HOJE</span>
          <strong id="bask-title">Quer que eu repita o briefing?</strong>
          <p>Você já viu o {briefingAsk.command === "boa noite" ? "fechamento" : "briefing"} de hoje. Diga “repetir” ou “pular”.</p>
          <div className="bask-actions">
            <button type="button" className="np-btn" onClick={() => answerBriefingRef.current(true)}>↻ REPETIR <small>ENTER</small></button>
            <button type="button" className="np-btn np-alt" onClick={() => answerBriefingRef.current(false)}>PULAR <small>ESC</small></button>
          </div>
        </div>
      )}
      {welcomeName !== null && (
        <ProfileWelcome
          api={api}
          name={welcomeName}
          onDone={(prefsNow) => {
            handlePrefsChange(prefsNow);
            const who = welcomeName;
            setWelcomeName(null);
            api("/api/speak", { method: "POST", body: JSON.stringify({ text: `Perfil pronto${who ? `, ${who}` : ""}. Em que posso ajudar?` }) }).catch(() => {});
          }}
        />
      )}
      {relockWarning != null && (
        <div className="relock-toast" role="alert" aria-live="assertive">
          <strong>Bloqueando em {relockWarning} s.</strong> Mexa o mouse para cancelar.
        </div>
      )}
      {summaryActive && jarvisState === "speaking" && (
        <button type="button" className="summary-skip" onClick={handleCancel}>
          Resumo do dia · clique ou Esc para pular
        </button>
      )}
      {calendario && <Calendario api={api} pedido={calendario} onAbrir={openOnThisDevice} onClose={() => setCalendario(null)} />}
      {showNetworkQr && (
        <NetworkQrModal
          api={api}
          initialUrl={networkAccessUrl}
          passoAPasso={showNetworkQr === "passos"}
          onClose={() => setShowNetworkQr(false)}
        />
      )}
      {showWidgetWorkspace && (
        <WidgetWorkspace
          activeWidgets={activeWidgets}
          layout={widgetLayout}
          onLayoutChange={handleWidgetLayoutChange}
          onClose={() => setShowWidgetWorkspace(false)}
          onSend={send}
          api={api}
          apiWithBase={apiWithBase}
          steps={steps}
          connected={connected}
          services={{ ...services, microphone: supported }}
        />
      )}
      {showMonitorPanel && (
        <MonitorPanel
          onClose={() => setShowMonitorPanel(false)}
          onOpenWindow={openWeatherWindow}
          onOpenSpotifyWindow={openSpotifyWindow}
        />
      )}
      {/* V9.4: durante o briefing nada flutua por cima do palco (as janelas voltam quando ele termina) */}
      {!(briefing && briefing.phase === "running") && floatingWindows.filter((item) => item.type === "spotify").map((item) => (
        <SpotifyWindow
          key={item.id}
          api={apiWithBase}
          onSend={send}
          initialView={item.view}
          monitor={item.monitor}
          onMoveMonitor={() => setShowMonitorPanel(true)}
          onClose={() => closeFloatingWindow(item.id)}
        />
      ))}
      {!(briefing && briefing.phase === "running") && floatingWindows.filter((item) => item.type !== "spotify").map((item) => (
        <div
          key={item.id}
          id={item.id}
          className={`jarvis-floating-window fixed z-50 ${item.maximized ? "inset-4 w-auto" : ""}`}
          style={!item.maximized ? { left: `${item.left ?? 32}px`, top: `${item.top ?? 96}px`, width: `${item.width ?? 384}px`, minHeight: `${item.height ?? 220}px` } : undefined}
        >
          <div
            className="widget-workspace-toolbar hud-panel"
            onPointerDown={(event) => {
              // V9.6.0: janela flutuante só anda com o mouse (no dedo o gesto é rolagem)
              if (!canDrag(event) || event.target.closest("button") || item.maximized) return;
              const element = document.getElementById(item.id);
              const rect = element?.getBoundingClientRect();
              if (!rect) return;
              const move = (moveEvent) => updateFloatingWindow(item.id, {
                left: Math.max(8, Math.min(window.innerWidth - rect.width - 8, rect.left + moveEvent.clientX - event.clientX)),
                top: Math.max(8, Math.min(window.innerHeight - rect.height - 8, rect.top + moveEvent.clientY - event.clientY)),
              });
              const up = () => {
                window.removeEventListener("pointermove", move);
                window.removeEventListener("pointerup", up);
                document.body.style.userSelect = "";
              };
              document.body.style.userSelect = "none";
              window.addEventListener("pointermove", move);
              window.addEventListener("pointerup", up);
            }}
          >
            <span>
              {item.type === "weather"
                ? `Clima · Monitor ${item.monitor}`
                : item.type === "clock"
                  ? "Relógio digital · Brasília"
                  : item.type === "motivation"
                    ? "Mensagem do dia"
                    : item.type === "tasks"
                      ? "Minhas tarefas"
                  : item.type === "spotify"
                    ? `Spotify · Monitor ${item.monitor}`
                  : item.type === "focus" || item.type === "pomodoro"
                    ? "Modo Foco · Pomodoro Tático"
                  : item.type === "fan_news"
                    ? "⚽ Notícias do Palmeiras · GE"
                  : item.type === "fan_score"
                    ? "🏆 Placar & Partida · Palmeiras"
                  : item.type === "water"
                    ? "💧 Índice de Hidratação Diária"
                  : "JARVIS"}
            </span>
            <div className="flex gap-1">
              {item.type === "water" && (
                <button
                  type="button"
                  onClick={() => updateFloatingWindow(item.id, { pinned: !item.pinned })}
                  aria-label={item.pinned ? "Desafixar painel" : "Fixar painel"}
                  title={item.pinned ? "Desafixar (fecha sozinho)" : "Fixar (não fecha sozinho)"}
                >
                  {item.pinned ? "📌" : "📍"}
                </button>
              )}
              <button type="button" onClick={() => setShowMonitorPanel(true)} aria-label="Mover janela para outro monitor" title="Mover para monitor">▦</button>
              <button
                type="button"
                onClick={() => updateFloatingWindow(item.id, { minimized: !item.minimized })}
                aria-label={item.minimized ? "Restaurar janela" : "Minimizar janela"}
                title={item.minimized ? "Restaurar" : "Minimizar"}
              >
                {item.minimized ? "▢" : "—"}
              </button>
              <button
                type="button"
                onClick={async () => {
                  const element = document.getElementById(item.id);
                  if (document.fullscreenElement) await document.exitFullscreen?.();
                  else await element?.requestFullscreen?.();
                  updateFloatingWindow(item.id, { maximized: !item.maximized });
                }}
                aria-label={item.maximized ? "Restaurar tamanho da janela" : "Colocar em tela cheia"}
                title={item.maximized ? "Restaurar" : "Tela cheia"}
              >
                {item.maximized ? "❐" : "□"}
              </button>
              <button type="button" onClick={() => closeFloatingWindow(item.id)} aria-label="Fechar janela" title="Fechar">×</button>
            </div>
          </div>
          {!item.minimized && item.type === "weather" && (
            <WeatherWidget api={api} onWeatherLoaded={item.startup ? undefined : announceWeather} />
          )}
          {!item.minimized && item.type === "clock" && <DigitalClockWidget />}
          {!item.minimized && item.type === "motivation" && <MotivationWidget />}
          {!item.minimized && item.type === "tasks" && <TodoWidget api={api} onSend={send} />}
          {!item.minimized && (item.type === "focus" || item.type === "pomodoro") && (
            <FocusWidget api={api} onSend={send} />
          )}
          {!item.minimized && item.type === "fan_news" && (
            <div className="p-3 bg-black/75 rounded-b-xl overflow-hidden h-[340px]">
              <FanNewsWidget api={api} onSend={send} />
            </div>
          )}
          {!item.minimized && item.type === "fan_score" && (
            <div className="p-3 bg-black/75 rounded-b-xl overflow-hidden">
              <FanScoreWidget api={api} onSend={send} />
            </div>
          )}
          {!item.minimized && item.type === "water" && (
            <WaterAutoClose
              key={item.touchedAt || item.id}
              pinned={item.pinned}
              onTimeout={() => closeFloatingWindow(item.id)}
            >
              {(touch) => (
                <div className="p-3 bg-black/75 rounded-b-xl overflow-hidden">
                  <WaterWidget api={api} onInteract={touch} />
                </div>
              )}
            </WaterAutoClose>
          )}
          {!item.maximized && (
            <div
              className="absolute bottom-0 right-0 h-4 w-4 cursor-se-resize"
              onPointerDown={(event) => {
                if (!canDrag(event)) return; // V9.6.0: redimensionar só com o mouse
                event.stopPropagation();
                const element = document.getElementById(item.id);
                const rect = element?.getBoundingClientRect();
                if (!rect) return;
                const move = (moveEvent) => updateFloatingWindow(item.id, {
                  width: Math.max(300, rect.width + moveEvent.clientX - event.clientX),
                  height: Math.max(180, rect.height + moveEvent.clientY - event.clientY),
                });
                const up = () => {
                  window.removeEventListener("pointermove", move);
                  window.removeEventListener("pointerup", up);
                };
                window.addEventListener("pointermove", move);
                window.addEventListener("pointerup", up);
              }}
              aria-label="Redimensionar janela"
            />
          )}
        </div>
      ))}
      {showAudioWidget && (
        <AudioWaveformWidget
          api={api}
          jarvisState={jarvisState}
          listening={listening}
          onClose={() => setShowAudioWidget(false)}
        />
      )}

      {/* Modal de configurações */}
      {showSettings && (
        <SettingsPanel
          api={api}
          onClose={() => setShowSettings(false)}
          onPrefsChange={handlePrefsChange}
          initialTab={typeof showSettings === "string" ? showSettings : undefined}
          onOpenMicrophone={BACKEND_ON_THIS_PC && !IS_JARVIS_APP ? null : () => setShowMicrophoneSelect(true)}
        />
      )}

      {/* Modal de seleção de microfone (quando aberto pelo Perfil ou Configurações) */}
      {browserChoice && <BrowserChooser api={api} browsers={browserChoice} onClose={closeBrowserChoice} />}
      {showMicrophoneSelect && (
        <MicrophoneSelectModal
          onConfirm={(selectedId) => {
            setShowMicrophoneSelect(false);
            setMicrophoneId(selectedId);
            localStorage.setItem("jarvis.microphone.id", selectedId);
          }}
          onClose={() => setShowMicrophoneSelect(false)}
        />
      )}

      {/* Menu Lateral de Navegação (SideNav) */}
      {showSideNav && (
        <SideNav
          activeSection={activeSection}
          onRun={runMenu}
          onClose={() => setShowSideNav(false)}
        />
      )}

      {fanModeEnabled && <FanModeBackground />}

      {appPrefs.notifications_enabled && (
        <NotificationTray
          items={notifItems}
          onDismiss={() => {
            setNotifItems([]);
            api("/api/notifications", { method: "DELETE" }).catch(() => {});
          }}
        />
      )}

      {voo && <Voo key={voo.id} lado={voo.lado} n={1} />}
      <HudLayout
        userName={name}
        updateInfo={updateInfo?.available ? updateInfo : null}
        onUpdate={canSelfUpdate ? updateJarvis : null}
        onOpenPalette={() => setPaletteOpen(true)}
        onCheckUpdate={checkAndUpdate}
        onChatActivity={pokeChat}
        devices={devices}
        countdowns={countdowns}
        modoFa={appPrefs.modo_fa}
        festa={festa}
        onModo={setModoDeAgora}
        onFestaOff={appPrefs.cloud ? null : () => {
          // V9.6.4: sai na hora e salva; vale só para a festa de agora. Se não salvar, volta.
          const antes = appPrefsRef.current?.festas;
          const festas = { ...antes, desligado: temaDe(antes).chave };
          setAppPrefs((p) => ({ ...p, festas }));
          api("/api/prefs", { method: "PATCH", body: JSON.stringify({ festas }) })
            .then((r) => r?.festas && setAppPrefs((p) => ({ ...p, festas: r.festas }))) // uma leitura atrasada trazia o tema de volta
            .catch(() => setAppPrefs((p) => ({ ...p, festas: antes })));
        }}
        gamerOn={Boolean(appPrefs.modo_gamer?.ativo)}
        heardAwake={heardAwake}
        mic={mic}
        micOpening={opening}
        remoto={TELA_REMOTA}
        silent={Boolean(appPrefs.silent_mode)}
        onModoFaPatch={(patch) => {
          // V9.6.2: checklist e ✕ do relógio da missão. Muda na hora e salva; se falhar, volta.
          const before = appPrefsRef.current?.modo_fa;
          const next = { ...(before || {}), ...patch };
          setAppPrefs((p) => ({ ...p, modo_fa: next }));
          api("/api/prefs", { method: "PATCH", body: JSON.stringify({ modo_fa: next }) })
            .then((r) => r?.modo_fa && setAppPrefs((p) => ({ ...p, modo_fa: r.modo_fa })))
            .catch(() => setAppPrefs((p) => ({ ...p, modo_fa: before })));
        }}
        onRemoveCountdown={(id) => api(`/api/countdowns/${id}`, { method: "DELETE" }).then((r) => setCountdowns(r.items || [])).catch(() => {})}
        fanModeEnabled={fanModeEnabled}
        fanTeam={fanTeam}
        aiName={aiName}
        stateLabel={stateLabel}
        jarvisState={jarvisState}
        listening={listening}
        interim={interim}
        connected={connected}
        services={{ ...services, microphone: supported }}
        sessionClock={sessionClock}
        busy={busy}
        api={api}
        userText={userText}
        response={response}
        responseCards={responseCards}
        streamText={stream.text}
        onStop={stopTurn}
        briefing={briefing}
        onCloseBriefing={() => { setBriefing(null); setTelao(null); }}
        telao={telao}
        onTrazerBriefing={() => { setTelao(null); api("/api/telao/trazer", { method: "POST" }).catch(() => {}); }}
        onSkipBriefing={() => api("/api/briefing/skip", { method: "POST" }).catch(() => {})}
        marketStage={marketStage}
        onClearMarket={clearMarket}
        photoUrl={photoUrl}
        error={error}
        audioVisible={showAudioWidget}
        onToggleAudio={() => setShowAudioWidget((current) => !current)}
        onOpenSpotify={() => openSpotifyWindow()} /* V9.1: abre a janela de vidro do Spotify (antes, a Central de Widgets) */
        onOpenWidgets={() => setShowWidgetWorkspace(true)}
        onOpenMonitors={() => setShowMonitorPanel(true)}
        onOpenSideNav={() => setShowSideNav((current) => !current)}
        screensTab={screensTab}
        onOpenScreens={(tab) => setScreensTab(tab)}
        onCloseScreens={() => setScreensTab(null)}
        onExit={returnToWaiting}
        onCancel={handleCancel}
        doing={doing}
        onToggleMic={toggleMic}
        onCancelMic={cancelMic}
        zenMode={zenMode}
        onToggleZen={() => setZenMode((prev) => !prev)}
        onOpenSettings={() => setShowSettings(true)}
        onOpenGodsEye={openGodsEye}
        onOpenAgents={() => setAgentsOpen({ agent: "mercado" })}
        onCommand={(cmd) => {
          if (cmd === "modo sentinela") {
            enterSentinelMode();
            return;
          }
          if (cmd === "modo trabalho" || cmd === "modo foco" || cmd === "pomodoro") {
            openFocusPomodoro();
          }
          send(cmd);
        }}
        showConversation={showConversation}
        profileSlot={(
          <ProfileMenu
            photoUrl={photoUrl}
            name={name}
            onRun={runMenu}
            api={api}
          />
        )}
        orbSlot={
          fanModeEnabled ? (
            <ArcReactorHUD
              state={listening || heardAwake ? "speaking" : jarvisState}
              fanMode={true}
              fanShieldUrl={publicUrl("/fan/palmeiras/palmeiras_shield.png")}
            />
          ) : (
            <ReactorOrb state={listening || heardAwake ? "listening" : jarvisState} flash={orbFlash} /* V9.4.2: forma/cor de 🎨 REATOR */
              colorOverride={modoFaOn ? "#34e89e" : null /* V9.6.2: tema Doomsday: reator em energia esmeralda */} />
          )
        }
        commandSlot={<CommandBar onSend={(text) => send(text)} disabled={busy} listening={listening} onToggleMic={toggleMic} />}
        tasksSlot={<TodoWidget api={api} onSend={send} />}
      />
      {godsEyeOpen && <GodsEye key={godsEyeLayer || "olho"} api={api} initialLayer={godsEyeLayer} onClose={() => { setGodsEyeOpen(false); setGodsEyeLayer(null); }} />}
    </>
  );
}
