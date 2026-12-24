// Demo da tela de bloqueio (só dev, ver lock-demo.html): confere o visual sem backend.
// V9.6.3: ?phase=ready|scanning|verified|failed|pin  &motivo=rosto|semrosto|camera  &pinerro=incorreto|bloqueado
//         &pin=0 (sem PIN) &app=1 (celular) &key=1 &bg=grade|estrelas|liso &accent=roxo &motion=forte|leve &clock=compacto
//         &clima=0 &mic=espera|desligado &off=1 (sem conexão) &fala=texto &vivo=1 (os botões mudam de estado)
//         &screen=newprofile|welcome  &alarme=texto
import React from "react";
import ReactDOM from "react-dom/client";
import LockScreen from "../components/LockScreen.jsx";
import NewProfileScreen from "../components/NewProfileScreen.jsx";
import ProfileWelcome from "../components/ProfileWelcome.jsx";
import AlarmOverlay from "../components/AlarmOverlay.jsx";
import "../index.css";
import "../lock-extras.css";
import "../brand.css";
import "../feedback.css";
import "../blueprint.css";
import "../profiles.css";
import "../accessibility.css";
import "../alarm.css";
import "../v94.css";
import "../mobile.css";
import { initialAccessibility } from "../utils/theme.js";
import MicStatus from "../components/MicStatus.jsx";

initialAccessibility();

const q = new URLSearchParams(window.location.search);
document.documentElement.dataset.bg = "blueprint";
if (q.get("leve") === "1") document.documentElement.classList.add("is-leve");
const api = (path) => (path === "/api/weather"
  ? Promise.resolve({ place: "Cidade de teste", temperature: 19, description: "Parcialmente nublado" })
  : path === "/api/profiles/lock-info" ? Promise.resolve({ count: 1, can_create: true, owner_pin_required: true })
    : Promise.reject(new Error("demo")));

function Demo() {
  const [phase, setPhase] = React.useState(q.get("phase") || "ready");
  const [erro, setErro] = React.useState(q.get("pinerro") || "");
  const [ate] = React.useState(() => (q.get("pinerro") === "bloqueado" ? Date.now() / 1000 + 300 : null));
  const vivo = q.get("vivo") === "1";
  if (q.get("screen") === "newprofile") return <NewProfileScreen api={api} onCancel={() => {}} onCreated={() => {}} />;
  if (q.get("screen") === "welcome") return <ProfileWelcome api={api} name="Maria" onDone={() => {}} />;
  const app = q.get("app") === "1";
  const nada = () => {};
  return (
    <>
      {q.has("alarme") && <AlarmOverlay alarm={{ hora: "07:00", rotulo: q.get("alarme") || "", snooze_minutes: 9 }} onStop={nada} onSnooze={nada} />}
      <LockScreen
        api={api}
        prefs={{ lock_background: q.get("bg") || "padrao", lock_accent: q.get("accent") || "ciano", lock_motion: q.get("motion") || "normal",
          lock_clock_style: q.get("clock") || "grande", lock_cards: q.get("clima") === "0" ? [] : ["weather"], sentinel_enabled: q.get("noite") === "1" }}
        phase={phase}
        motivo={q.get("motivo") || (phase === "failed" ? "rosto" : "")}
        name="Patrick"
        message={phase === "failed" ? "Tente de novo ou digite o PIN." : ""}
        hasPin={q.get("pin") !== "0"}
        onFace={() => vivo && setPhase("scanning")}
        onPin={() => vivo && setPhase("pin")}
        pin={{ onSubmit: () => setErro("incorreto"), onCancel: () => setPhase("ready"), onForgot: nada, erro, lockedUntil: ate, initial: q.get("digito") || "",
          message: erro === "incorreto" ? "PIN incorreto. Tente de novo." : "" }}
        phoneApp={app}
        onBiometric={app && q.get("bio") !== "0" ? nada : null}
        lockKeyOn={q.get("key") === "1"}
        connected={q.get("off") !== "1"}
        caption={q.get("fala") || ""}
        micStatus={app ? null : <MicStatus mic={{ estado: q.get("mic") || "espera", espera_ligada: q.get("mic") !== "desligado" }} connected listening={false} soVer />}
        onGuest={nada} onNewProfile={app ? null : nada} onChangePhoto={app ? null : nada} onAudio={nada} onUpdate={nada} updateCount={2}
        silent
      />
    </>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<Demo />);
