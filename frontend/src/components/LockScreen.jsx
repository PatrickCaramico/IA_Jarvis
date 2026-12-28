import { useEffect, useRef, useState } from "react";
import PinPad from "./PinPad.jsx";
import PowerOffButton from "./PowerOffButton.jsx";
import ProgressBar from "./ProgressBar.jsx";
import { soundManager } from "../utils/soundEffects.js";
import { BACKEND_ON_THIS_PC } from "../utils/api.js";
import { startPolling } from "../utils/polling.js";
import { lockSleeping } from "../utils/lockLook.js";
import { lockLook, lockLookProps } from "../utils/lockAppearance.js";
import { ateOProximoMinuto, climaGeral, dicaDoEstado, estadoDoJarvis, estadoDoNucleo, paradaEm } from "../utils/bloqueio.js";
import { animar, faseDaMudanca, intensidadeAgora } from "../utils/desbloqueio.js";
import { Cenario, Estrela, Neve } from "./Festa.jsx"; // V9.6.4
import "../bloqueio.css";

// V9.6.3: a tela de bloqueio, uma só (antes eram quatro: Clássica, Orbe, Sentinela e Robô, com cartões, jogo, música e
// avatar). Bloqueada, mostra só relógio, data, clima geral (se ligado) e o estado do Jarvis. Nada aqui abre o microfone.
// phase: "ready" | "scanning" | "verified" | "failed" | "pin"

/** O relógio anda na virada do minuto (antes a tela inteira redesenhava a cada segundo) e acerta ao voltar para a aba. */
function useMinuto() {
  const [agora, setAgora] = useState(() => new Date());
  useEffect(() => {
    let t = null;
    const marcar = () => {
      setAgora(new Date());
      clearTimeout(t);
      if (!document.hidden) t = setTimeout(marcar, ateOProximoMinuto());
    };
    t = setTimeout(marcar, ateOProximoMinuto());
    document.addEventListener("visibilitychange", marcar);
    return () => {
      clearTimeout(t);
      document.removeEventListener("visibilitychange", marcar);
    };
  }, []);
  return agora;
}

/** Sem ninguém mexer por um tempo, as animações param. Um relógio só, armado uma vez: mexer o mouse não redesenha nada. */
function useParada(phase, ms, agora) {
  const [parada, setParada] = useState(ms === 0);
  const ultimaRef = useRef(Date.now());
  useEffect(() => {
    let t = null;
    const conferir = () => {
      const falta = ultimaRef.current + ms - Date.now();
      if (falta > 0) t = setTimeout(conferir, falta);
      else { t = null; setParada(true); }
    };
    const mexeu = () => {
      ultimaRef.current = Date.now();
      document.documentElement.classList.remove("lock-sleep");
      if (t || !ms) return;
      setParada(false);
      t = setTimeout(conferir, ms);
    };
    const eventos = ["pointermove", "pointerdown", "keydown", "wheel", "touchstart"];
    eventos.forEach((ev) => window.addEventListener(ev, mexeu, { passive: true }));
    if (ms) mexeu();
    else setParada(true);
    return () => {
      clearTimeout(t);
      eventos.forEach((ev) => window.removeEventListener(ev, mexeu));
      document.documentElement.classList.remove("lock-sleep");
    };
  }, [ms]);
  // de madrugada, 2 min sem ninguém: a tela também escurece (conferido na virada do minuto)
  useEffect(() => {
    const dorme = lockSleeping({ hour: agora.getHours(), idleMs: Date.now() - ultimaRef.current, phase });
    document.documentElement.classList.toggle("lock-sleep", dorme);
  }, [agora, phase]);
  return !ms || (parada && phase !== "scanning" && phase !== "verified"); // leve (0): nunca se move, nem reconhecendo
}

/** Clima geral: uma consulta ao abrir e outra a cada 30 min. Sem resposta, a linha não aparece. */
function useClima(api, ligado) {
  const [clima, setClima] = useState("");
  useEffect(() => {
    if (!ligado || !api) { setClima(""); return undefined; }
    let vivo = true;
    const parar = startPolling(() => api("/api/weather", { timeout: 15_000 }).then((w) => vivo && setClima(climaGeral(w))).catch(() => {}), 30 * 60_000);
    return () => { vivo = false; parar(); };
  }, [api, ligado]);
  return clima;
}

const ICONE = {
  bloqueado: "M8 11V8a4 4 0 0 1 8 0v3M6 11h12v9H6z",
  reconhecendo: "M4 8V5h3M17 5h3v3M20 16v3h-3M7 19H4v-3M9 10v1M15 10v1M9 15c2 1.4 4 1.4 6 0",
  reconhecido: "M5 12.5l4.5 4.5L19 7.5",
  pin: "M6 6h.01M12 6h.01M18 6h.01M6 12h.01M12 12h.01M18 12h.01M6 18h.01M12 18h.01M18 18h.01",
  erro: "M7 7l10 10M17 7L7 17",
};

/** O desenho do estado, igual no núcleo e no botão que leva a ele. */
const Icone = ({ id }) => (
  <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth={id === "pin" ? 3 : 1.7} strokeLinecap="round" strokeLinejoin="round"><path d={ICONE[id]} /></svg>
);

function Nucleo({ estado, frame, estrela = false }) {
  return (
    <div className="bl-nucleo" aria-hidden="true">
      <i className="bl-halo" />
      <i className="bl-aro" />
      <i className="bl-arco" />
      {estrela && <Estrela />}
      <span className="bl-centro">
        {frame
          ? <img src={`data:image/jpeg;base64,${frame}`} alt="" />
          : <Icone id={estado.id} />}
      </span>
    </div>
  );
}

function Mais({ children, aviso = 0 }) {
  const [aberto, setAberto] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!aberto) return undefined;
    ref.current?.querySelector(".bl-menu button")?.focus();
    const fora = (e) => { if (!ref.current?.contains(e.target)) setAberto(false); };
    const tecla = (e) => {
      if (document.querySelector('[aria-modal="true"]')) return; // alarme ou Diagnóstico por cima: as teclas são da janela
      if (e.key === "Tab") { // o foco fica no menu: do último volta ao primeiro
        const botoes = [...ref.current.querySelectorAll("button:not(:disabled)")];
        const i = botoes.indexOf(document.activeElement);
        e.preventDefault();
        botoes[(i + (e.shiftKey ? -1 : 1) + botoes.length) % botoes.length]?.focus();
        return;
      }
      if (e.key !== "Escape") return;
      e.stopPropagation();
      setAberto(false);
      ref.current?.querySelector(".bl-abre")?.focus();
    };
    document.addEventListener("pointerdown", fora, true);
    window.addEventListener("keydown", tecla, true);
    return () => {
      document.removeEventListener("pointerdown", fora, true);
      window.removeEventListener("keydown", tecla, true);
    };
  }, [aberto]);
  return (
    <div className="bl-mais" ref={ref}>
      <button type="button" className="bl-btn is-quieto bl-abre" aria-expanded={aberto} aria-haspopup="true" onClick={() => setAberto((v) => !v)}>
        ⚙ Mais{aviso > 0 && <b className="bl-conta" aria-label={`${aviso} ${aviso === 1 ? "atualização disponível" : "atualizações disponíveis"}`}>{aviso}</b>}
      </button>
      {aberto && <div className="bl-menu" role="group" aria-label="Mais opções">{children}</div>}
    </div>
  );
}

export default function LockScreen({
  api = null, prefs = {}, phase = "ready", motivo = "", quieto = false, message = "", abrindo = true,
  hasPin = false, onFace = null, onPin = null, pin = null, liveScan = null,
  phoneApp = false, onBiometric = null, // no celular não há câmera do PC: digital ou PIN
  lockKeyOn = false, keyShake = 0, // tecla de acesso ligada: a câmera só começa depois da tecla certa
  connected = true, jarvisState = "idle", listening = false, caption = "", micStatus = null,
  onCancelScan = null, onGuest = null, onNewProfile = null, onUpdate = null, updateCount = 0, updateNote = "", updateProgress = null,
  deskOn = false, silent = false, extra = null, festa = "",
}) {
  const look = lockLook(prefs);
  const agora = useMinuto();
  const parada = useParada(phase, paradaEm(look.motion), agora);
  const clima = useClima(api, (prefs.lock_cards || []).includes("weather"));
  const estado = estadoDoNucleo({ phase, motivo, pinErro: pin?.erro });
  const jarvis = estadoDoJarvis({ connected, jarvisState, listening });
  const parado = phase === "ready" || phase === "failed";
  const keyGate = lockKeyOn && !phoneApp && parado;
  const dica = dicaDoEstado({ phase, message, hasPin, phone: phoneApp, digital: Boolean(onBiometric), keyGate });
  const hora = agora.getHours();
  const noite = Boolean(prefs.sentinel_enabled) && prefs.sentinel_night_dim !== false && (hora >= 22 || hora < 7);
  const introSound = prefs.lock_intro_sound || "default";

  useEffect(() => {
    if (silent) return;
    if (phase === "verified" && introSound === "custom") {
      // som do usuário em frontend/public/sounds/intro.mp3 (sem o arquivo, o som padrão)
      new Audio(`${import.meta.env.BASE_URL}sounds/intro.mp3`).play().catch(() => soundManager.playSuccess());
    } else if (phase === "verified" && introSound !== "off") soundManager.playSuccess();
    else if (phase === "failed" && !quieto) soundManager.playAlert(); // tentativa que ninguém pediu não faz barulho
  }, [phase, introSound, silent, quieto]);

  // V9.6.8: os bytes acompanham o estado do núcleo. Quem abre a central é o App, sem esperar por eles.
  const estadoAntes = useRef("");
  const gamer = Boolean(prefs.modo_gamer?.ativo);
  useEffect(() => {
    animar(faseDaMudanca(estadoAntes.current, estado.id, abrindo), intensidadeAgora(look.motion, gamer));
    estadoAntes.current = estado.id;
  }, [estado.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => { if (estadoAntes.current !== "reconhecido") animar("fim"); }, []); // saiu do bloqueio de outro jeito

  // V9.6.3: saiu do PIN ou cancelou o rosto: o foco volta ao botão de entrar, em vez de se perder no alto da página
  const acoesRef = useRef(null);
  const faseAntes = useRef(phase);
  const cancelouRef = useRef(false);
  useEffect(() => {
    const veio = faseAntes.current === "pin" || (faseAntes.current === "scanning" && cancelouRef.current);
    faseAntes.current = phase;
    if (phase === "scanning") cancelouRef.current = false;
    else if (veio && (phase === "ready" || phase === "failed")) {
      const solto = !document.activeElement || document.activeElement === document.body; // quem já está em outro lugar (alarme, ⚙ Mais) fica lá
      if (solto) (acoesRef.current?.querySelector(".is-forte") || acoesRef.current?.querySelector("button"))?.focus();
    }
  }, [phase]);
  useEffect(() => {
    if (phase !== "scanning" || !onCancelScan) return undefined;
    const esc = (e) => {
      if (e.key !== "Escape" || document.querySelector('[aria-modal="true"]')) return;
      e.stopPropagation();
      cancelouRef.current = true;
      onCancelScan();
    };
    window.addEventListener("keydown", esc, true);
    return () => window.removeEventListener("keydown", esc, true);
  }, [phase, onCancelScan]);

  const props = lockLookProps(prefs);
  const alerta = estado.id === "erro" && !(phase === "failed" && quieto); // a falha que ninguém pediu não interrompe o leitor de tela
  return (
    <main {...props} className={`bl-root is-${estado.id}${parada ? " is-parada" : ""}${noite ? " is-noite" : ""}`}
      style={{ ...props.style, "--bl": estado.id === "bloqueado" ? props.style["--lk-nucleo"] : estado.cor }}>
      {/* V9.6.4: no bloqueio, a festa é só enfeite: sem texto, contagem nem saudação */}
      {festa && <Cenario festa={festa} />}
      {festa === "natal" && phase !== "scanning" && <Neve parada={parada} />}
      <header className="bl-topo">
        <span className="bl-jarvis" data-j={jarvis.id} role="status"><i aria-hidden="true" />{jarvis.texto}</span>
        {micStatus}
      </header>

      {look.clock !== "escondido" && (
        <div className="bl-relogio">
          <time>{agora.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}</time>
          <p>{agora.toLocaleDateString("pt-BR", { weekday: "long", day: "numeric", month: "long" })}{clima && <span className="bl-clima"> · {clima}</span>}</p>
        </div>
      )}
      {look.clock === "escondido" && clima && <div className="bl-relogio"><p>{clima}</p></div>}

      <section className="bl-meio">
        <Nucleo estado={estado} frame={phase === "scanning" || phase === "verified" ? liveScan?.frame : null} estrela={Boolean(festa) && estado.id === "bloqueado"} />
        <div key={alerta ? "alerta" : "estado"} className="bl-estado" role={alerta ? "alert" : "status"}>
          <h1>{estado.palavra}</h1>
          {dica && <p>{dica}</p>}
        </div>
        {phase === "pin" && pin && <PinPad {...pin} />}
        {keyGate && <span key={keyShake} className={`bl-tecla${keyShake ? " is-errada" : ""}`}>⌨ Tecla de acesso</span>}
        {(parado || phase === "scanning") && (
          <div className="bl-acoes" ref={acoesRef}>
            {parado && phoneApp && onBiometric && <button type="button" className="bl-btn is-forte" onClick={onBiometric}>👆 Entrar com a digital</button>}
            {parado && !phoneApp && !keyGate && onFace && (
              <button type="button" className="bl-btn is-forte" onClick={onFace}><Icone id="reconhecendo" />{phase === "failed" ? "Tentar de novo" : "Entrar com o rosto"} <kbd>Espaço</kbd></button>
            )}
            {hasPin && onPin && <button type="button" className={`bl-btn${phoneApp && !onBiometric ? " is-forte" : ""}`} onClick={() => onPin()}><Icone id="pin" />Digitar o PIN</button>}
            {phase === "scanning" && onCancelScan && (
              <button type="button" className="bl-btn is-quieto" onClick={() => { cancelouRef.current = true; onCancelScan(); }}>Cancelar <kbd>Esc</kbd></button>
            )}
            {phase === "failed" && motivo === "rosto" && onNewProfile && (
              <button type="button" className="bl-btn is-quieto" onClick={onNewProfile}>Sou novo aqui</button>
            )}
          </div>
        )}
        {updateProgress != null && <ProgressBar pct={updateProgress} label="Atualizando o app" />}
        {updateNote && <p className="bl-nota" role="status">{updateNote}</p>}
      </section>

      <footer className="bl-pe">
        <p className="bl-fala" aria-live="polite">{caption}</p>
        {extra}
        {parado && !extra && (
          <Mais aviso={phoneApp ? 0 : updateCount}>
            {onGuest && <button type="button" className="bl-btn" onClick={onGuest}>Modo visitante</button>}
            {onNewProfile && <button type="button" className="bl-btn" onClick={onNewProfile}>Nova pessoa</button>}
            {onUpdate && <button type="button" className="bl-btn" onClick={onUpdate}>{phoneApp ? "Atualizar o app" : "Atualizar"}{!phoneApp && updateCount > 0 ? ` (${updateCount})` : ""}</button>}
            <button type="button" className="bl-btn" aria-pressed={deskOn}
              onClick={() => window.dispatchEvent(new CustomEvent("jarvis-desk-toggle", { detail: !deskOn }))}>Modo Desk: {deskOn ? "ligado" : "desligado"}</button>
            <button type="button" className="bl-btn" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-diagnostic"))}>Diagnóstico</button>
            {!phoneApp && BACKEND_ON_THIS_PC && <PowerOffButton className="bl-btn" />}
          </Mais>
        )}
      </footer>
    </main>
  );
}
