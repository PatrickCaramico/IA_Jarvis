import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./index.css";
import "./fan-mode.css";
import "./lock-extras.css";
import "./modo-fa.css"; // V9.6.2: Modo Fã
import "./brand.css";
import "./feedback.css";
import "./briefing.css";
import "./blueprint.css";
import "./profiles.css";
import "./accessibility.css";
import "./alarm.css";
import "./v9.css";
import "./glass.css"; // V9.1: vidro em toda a interface
import "./v94.css"; // V9.4: avatar holográfico, clima animado, ⏺ GRAVANDO e tecla de acesso
import "./lock-look.css"; // V9.6.2: aparência da tela de bloqueio (cor, fundo, relógio, frase, animação)
import "./mission.css"; // V9.6.2: cartão MISSÃO
import "./saude.css"; // V9.6.2: aba 🩺 SAÚDE da Central de Agentes
import lazyComponent, { PieceBoundary } from "./utils/lazyComponent.jsx";
import { initialAccessibility, initialBackground } from "./utils/theme.js";
import { IS_JARVIS_APP, markDevice } from "./utils/device.js";
import { startSlowSpin } from "./utils/slowSpin.js";
import { startFrameWatch } from "./utils/frameWatch.js";
import NetworkNotice from "./components/NetworkNotice.jsx";
import CloudStatus from "./components/CloudStatus.jsx";
import Desbloqueio from "./components/Desbloqueio.jsx"; // V9.6.8
import SecurityLayer from "./components/SecurityLayer.jsx";
import "./mobile.css";
import "./cloud.css";
import "./briefing-video.css"; // V9.6.2: briefing no modelo do vídeo (foco, fileira, Leitura JARVIS)
import "./telas.css"; // V9.6.3: moldura e cabeçalho iguais em todas as janelas (por último)

initialBackground(); // V4.4: fundo blueprint/clássico antes do primeiro desenho
initialAccessibility(); // V4.5: texto maior, alto contraste e menos movimento já na primeira tela
startSlowSpin(); // V9.1.2: modo econômico das animações (10 quadros/s), só se o PC não acompanhar
startFrameWatch(); // V9.1.2: mede se as animações estão lisas e liga o modo econômico se precisar
markDevice(); // V4.5: <html data-app="android"> dentro do app do celular
// V6.5.12: no site do Netlify aparece o selo "Powered by Netlify" no canto inferior direito;
// os botões do rodapé do bloqueio se afastam dele (ver blueprint.css)
if (/\.netlify\.app$/i.test(window.location.hostname)) document.documentElement.dataset.netlify = "1";

// Carregados sob demanda (otimização 4.2: pacote inicial menor)
const ScreensPopout = lazyComponent(() => import("./components/ScreensPopout.jsx"));

const isPopout = window.location.pathname.endsWith("/display") || window.location.search.includes("display=secondary");
// V8.0: a ilha do JARVIS.exe (barrinha no topo da tela) é uma página só dela, leve
const isIsland = new URLSearchParams(window.location.search).get("ilha") === "1";
const IslandApp = lazyComponent(() => import("./components/IslandApp.jsx"));
// V8.6.0: o avatar que corre atrás do mouse (modo Pac-Man do app do Windows)
const isPacman = new URLSearchParams(window.location.search).get("pacman") === "1";
const PacmanApp = lazyComponent(() => import("./components/PacmanApp.jsx"));
// V9.6.8: os cartões na segunda tela (janela do app do Windows, sem teclado)
const isTelao = new URLSearchParams(window.location.search).has("telao");
const TelaoApp = lazyComponent(() => import("./components/TelaoApp.jsx"));

ReactDOM.createRoot(document.getElementById("root")).render(isTelao ? <TelaoApp /> : isPacman ? <PacmanApp /> : isIsland ? <IslandApp /> : (
  <React.StrictMode>
    {/* V6.7.6: um erro na tela vira um aviso com RECARREGAR, nunca mais a tela preta */}
    <PieceBoundary fullscreen>{isPopout ? <ScreensPopout /> : <App />}</PieceBoundary>
    {!isPopout && <Desbloqueio />}
    {IS_JARVIS_APP && !isPopout && <NetworkNotice />}
    {/* V7.6: chave por aparelho e aprovação de aparelho novo, por cima de qualquer tela */}
    {!isPopout && <SecurityLayer />}
    {!isPopout && <CloudStatus />}
  </React.StrictMode>
));
