/**
 * V4.3: demo do briefing "bom dia" sem backend e sem desbloqueio.
 * Abre a central real (HudLayout + orbe) e toca a mesma sequência de eventos que
 * core/briefing_flow.py envia pelo WebSocket. Uso: npm run dev e abra /briefing-demo.html.
 */
import React, { useEffect, useState } from "react";
import ReactDOM from "react-dom/client";
import HudLayout from "../components/HudLayout.jsx";
import WireOrb from "../components/WireOrb.jsx";
import "../index.css";
import "../brand.css";
import "../feedback.css";
import "../briefing.css";
import "../blueprint.css";
import "../mobile.css"; // V5.8: mostra também o layout do celular
import "../v94.css"; // V9.4: pauta em etiquetas, cascata e cartões com cor por assunto
import "../glass.css"; // V9.6.2: o vidro da central real (--g-*), para os chips e o balanço saírem iguais
import "../briefing-video.css"; // V9.6.2: foco, fileira, notícia com imagem e Leitura JARVIS

// V9.6.2: prévias de página FICTÍCIAS (o backend manda a og:image da matéria de verdade; aqui é só demonstração)
import shotTech from "./assets/noticia-tecnologia.svg?url";
import shotIa from "./assets/noticia-ia.svg?url";

const abs = (u) => (typeof window !== "undefined" ? new URL(u, window.location.origin).href : u);

const TABS = [
  { id: "clima", label: "Clima" },
  { id: "agenda", label: "Agenda" },
  { id: "tarefas", label: "Tarefas" },
  { id: "jogo", label: "Jogo" },
  { id: "email", label: "E-mails" },
  { id: "noticias", label: "Notícias" },
  { id: "saude", label: "Prioridades" },
  { id: "leitura", label: "Leitura" }, // V9.6.2
];

const SEGMENTS = [
  { tab: "clima", progress: "Lendo o clima de hoje...", speech: "Em Maragogi, 27 graus e predomínio de sol, com mínima de 23 e máxima de 28. A chance de chuva é de 62 por cento. Vale levar um guarda-chuva.",
    card: { kind: "weather", label: "PANORAMA · CLIMA", icon: "☂", tip: "Vale levar um guarda-chuva.", title: "Maragogi", temperature: 26.7, description: "chuva fraca", minimum: 23.3, maximum: 27.5, apparent: 30, rain_probability: 62, wind: 18.3, footer: "Open-Meteo · 07:42" } },
  { tab: "agenda", progress: "Conferindo a agenda de hoje...", speech: "Você tem 2 compromissos hoje. O primeiro é Reunião com o time, às 09:30, daqui a 45 minutos. Depois, Dentista às 15:00.",
    card: { kind: "agenda", label: "AGENDA · HOJE", title: "2 compromissos", next_in: 45, items: [{ time: "09:30", title: "Reunião com o time", location: "Google Meet" }, { time: "15:00", title: "Dentista", location: "Lembrete" }], more: 0, footer: "Google Agenda + lembretes" } },
  { tab: "tarefas", progress: "Montando as prioridades do dia...", speech: "Você tem 4 tarefas pendentes. Sugiro começar por Pagar a luz, e depois Revisar o contrato.",
    card: { kind: "tasks", label: "PRIORIDADES · HOJE", title: "Comece por: Pagar a luz", items: [{ text: "Pagar a luz" }, { text: "Revisar o contrato" }, { text: "Ligar para o banco" }], more: 1, total: 4, footer: "As mais antigas primeiro · diga \"concluir tarefa\" ao terminar" } },
  { tab: "noticias", progress: "Buscando as notícias de Marvel...", speech: "Em Marvel, as três principais. Primeira: Marvel escala brasileira para viver Lisa Molinari. Segunda: VisionQuest ganha primeiro episódio grátis. Terceira: Marvel 1943 segue vivo.",
    card: { kind: "news", label: "RADAR · MARVEL", title: "Marvel", headline: "Marvel escala brasileira para viver Lisa Molinari", source: "Rádio Geek", footer: "Google Notícias · 3 principais",
      items: [{ title: "Marvel escala brasileira para viver Lisa Molinari e muda a lógica dos vilões no MCU", source: "Rádio Geek" }, { title: "'VisionQuest': Marvel disponibiliza primeiro episódio gratuitamente no YouTube", source: "CinePOP" }, { title: "Marvel 1943 segue vivo, mas não deve ter muitos elementos de gameplay", source: "Adrenaline" }] } },
  { tab: "jogo", progress: "Conferindo o jogo de hoje...", speech: "E hoje tem Palmeiras, contra Remo, às 21:30.",
    card: { kind: "metrics", badge: "◉", label: "MODO TORCEDOR · HOJE", title: "Palmeiras x Remo", items: [{ label: "Adversário", value: "Remo" }, { label: "Horário", value: "21:30" }, { label: "Competição", value: "Brasileirão" }, { label: "Local", value: "Allianz Parque" }], footer: "Agenda do time · ESPN" } },
  { tab: "email", progress: "Verificando e-mails importantes...", speech: "Chegaram 20 e-mails desde ontem, e 5 pedem uma ação sua, a começar por Stripe, Santander.",
    card: { kind: "email", label: "COMUNICAÇÕES · E-MAIL", title: "Pedem sua atenção", connected: true, received: 20, to_act: 5, more: 3,
      items: [{ sender: "Stripe", summary: "Sua fatura de novembro vence em 3 dias" }, { sender: "Santander", summary: "Confirme o novo acesso ao aplicativo" }],
      footer: "Triagem do briefing · somente itens verificados" } },
  { tab: "noticias", progress: "Atualizando o radar de notícias...", speech: "Em tecnologia: Nova geração de chips promete dobrar autonomia de notebooks. A informação é do Tecmundo.",
    card: { kind: "news", label: "RADAR · NOTÍCIAS", title: "Tecnologia", headline: "Nova geração de chips promete dobrar autonomia de notebooks", source: "Tecmundo", domain: "www.tecmundo.com.br", link: "https://www.tecmundo.com.br", published: new Date().toISOString(), footer: "Google News", image: abs(shotTech) } },
  { tab: "noticias", progress: "Atualizando o radar de notícias...", speech: "Em novos modelos de IA: Laboratórios anunciam modelos com raciocínio mais longo. A informação é do g1.",
    card: { kind: "news", label: "RADAR · NOTÍCIAS", title: "Novos modelos de IA", headline: "Laboratórios anunciam modelos com raciocínio mais longo", source: "g1", domain: "g1.globo.com", link: "https://g1.globo.com", published: new Date().toISOString(), footer: "Google News", image: abs(shotIa) } },
  { tab: "noticias", progress: "Atualizando o radar de notícias...", speech: "Em política: Congresso vota pauta econômica nesta semana. A informação é do Correio Braziliense.",
    card: { kind: "news", label: "RADAR · NOTÍCIAS", title: "Política", headline: "Congresso vota pauta econômica nesta semana", source: "Correio Braziliense", domain: "www.correiobraziliense.com.br", link: "https://www.correiobraziliense.com.br", published: new Date().toISOString(), footer: "Google News" } },
  // V9.6.1: mais temas com várias manchetes, como no briefing real (DC, séries, time)
  { tab: "noticias", progress: "Buscando as notícias de DC...", speech: "Em DC, as duas principais.",
    card: { kind: "news", label: "RADAR · DC", title: "DC", footer: "Google Notícias · 2 principais",
      items: [{ title: "James Gunn deixa presidência do DC Studios para focar na direção", source: "GZH", published: new Date(Date.now() - 3 * 3600e3).toISOString(), link: "https://gauchazh.clicrbs.com.br" }, { title: "Batgirl: JK Simmons pode retornar como Comissário Gordon", source: "Estadão", published: new Date(Date.now() - 26 * 3600e3).toISOString() }] } },
  { tab: "noticias", progress: "Buscando as notícias de Palmeiras...", speech: "Em Palmeiras, as duas principais.",
    card: { kind: "news", label: "RADAR · PALMEIRAS", title: "Palmeiras", footer: "Google Notícias · 2 principais",
      items: [{ title: "Palmeiras bate Corinthians novamente e conquista o Brasileirão sub-20", source: "Palmeiras", published: new Date(Date.now() - 50 * 60e3).toISOString() }, { title: "Ao vivo: Palmeiras x Coritiba | Rodada 37 do Brasileirão", source: "ge", published: new Date(Date.now() - 5 * 3600e3).toISOString() }] } },
  { tab: "saude", progress: "Organizando prioridades...", speech: "Seus dados de saúde estão disponíveis sob demanda.",
    card: { kind: "health", label: "SAÚDE · LEITURA DE DADOS", title: "Observações disponíveis", chip: "sob demanda", text: "Por privacidade, não leio detalhes de saúde automaticamente. Peça \"meus dados de saúde\" quando quiser.", footer: "20 leituras sensíveis preservadas" } },
  // V9.6.2: Leitura JARVIS no fim (mesmo formato de backend/modules/leitura.py)
  { tab: "leitura", progress: "Cruzando os dados do dia...", speech: "Duas observações, senhor. Primeira: O lembrete pagar o plano de saúde está marcado para hoje, às 18:00, e ainda pendente. Segunda: 5 e-mails pedem uma ação sua, a começar por Stripe.",
    card: { kind: "insight", badge: "✦", label: "LEITURA JARVIS", title: "Observações do dia", chip: "2 observações", footer: "Análise baseada nos dados disponíveis",
      items: [{ icon: "$", title: "Pagamento pendente", text: "O lembrete pagar o plano de saúde está marcado para hoje, às 18:00, e ainda pendente." },
        { icon: "✉", title: "5 e-mails para agir", text: "5 e-mails pedem uma ação sua, a começar por Stripe." }] } },
];

const READINESS = {
  recovery: 54,
  metrics: [
    { label: "Movimento", value: "0 passos" },
    { label: "Esforço", value: "0,2" },
    { label: "Sono", value: "7,4 h" },
    { label: "Hidratação", value: "0,0 L" },
  ],
  footer: "Relógio · 07:40",
};

// V9.6.2: "boa noite" igual ao do print do usuário (dia limpo, 4 assuntos): /briefing-demo.html?noite toca o
// fechamento e ?noite&fim abre direto na tela final. Mesmo formato de backend/modules/briefing.py.
const EVENING_TABS = [
  { id: "tarefas", label: "Tarefas" },
  { id: "agenda", label: "Amanhã" },
  { id: "clima", label: "Clima" },
  { id: "agua", label: "Água" },
];
const EVENING = [
  { tab: "tarefas", progress: "Conferindo as tarefas do dia...", speech: "Todas as tarefas foram concluídas.",
    card: { kind: "tasks", label: "TAREFAS · PENDENTES", title: "Tudo concluído", items: [], more: 0, empty_text: "Nenhuma tarefa pendente", empty_sub: "A lista fica limpa para amanhã", footer: "Lista de tarefas do JARVIS" } },
  { tab: "agenda", progress: "Conferindo a agenda de amanhã...", speech: "Sua agenda está livre amanhã.",
    card: { kind: "agenda", label: "AGENDA · AMANHÃ", title: "Agenda livre", items: [], more: 0, empty_text: "Nenhum compromisso registrado", empty_sub: "Seu horário permanece disponível", footer: "Agenda (iCal) + lembretes" } },
  { tab: "clima", progress: "Lendo a previsão de amanhã...", speech: "Amanhã em São Paulo: chuva fraca, entre 17 e 21 graus. Chance de chuva de 70 por cento.",
    card: { kind: "weather", label: "PANORAMA · CLIMA AMANHÃ", icon: "☂", tip: "Deixe o guarda-chuva separado.", title: "São Paulo", temperature: 21.4, description: "chuva fraca", minimum: 16.8, maximum: 21.4, apparent: null, rain_probability: 70, wind: null, footer: "Open-Meteo · previsão para amanhã" } },
  { tab: "agua", progress: "Somando a hidratação...", speech: "Você bebeu 0 litros de água hoje, 0 por cento da meta.",
    card: { kind: "water", label: "HIDRATAÇÃO · HOJE", title: "0,0 L de 2,0 L", percentage: 0, goal_reached: false, footer: "Registro de água do JARVIS" } },
];
const EVENING_CLOSING = "Deixe o guarda-chuva separado para amanhã e descanse bem.";
const NIGHT = typeof window !== "undefined" && new URLSearchParams(window.location.search).has("noite");

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const speechMs = (text) => Math.max(1800, text.length * 55); // ~ritmo da voz

function Demo() {
  const [state, setState] = useState("idle");
  const [briefing, setBriefing] = useState(null);
  const [userText, setUserText] = useState("");
  const [response, setResponse] = useState("");
  const [cards, setCards] = useState([]);
  const [run, setRun] = useState(0);
  const skipRef = React.useRef(null);

  // V9.6.2: /briefing-demo.html?passo=N congela o briefing no assunto N (0, 1, 2...; -1 = abertura), para capturas
  useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    if (!q.has("passo")) return;
    const segs = NIGHT ? EVENING : SEGMENTS;
    const i = Math.max(-1, Math.min(segs.length - 1, Number(q.get("passo")) || 0));
    const s = segs[i];
    setState("speaking");
    setBriefing({ phase: "running", mode: NIGHT ? "evening" : "morning", title: "BRIEFING", tabs: NIGHT ? EVENING_TABS : TABS,
      greeting: "Bom dia.", opening: "Sem desvios relevantes", opening_sub: "dados consolidados desde ontem", index: i,
      total: segs.length, plan: segs.map((seg) => seg.card), current: s ? s.card : null, cards: segs.slice(0, i + 1).map((seg) => seg.card),
      activeTab: s ? s.tab : undefined, progress: s ? s.progress : "", speech: s ? s.speech : "Bom dia. Hoje é quarta-feira, 4 de novembro." });
  }, []);

  // V9.6.1: /briefing-demo.html?fim abre direto na tela final (resumo), sem esperar a sequência inteira
  useEffect(() => {
    if (!new URLSearchParams(window.location.search).has("fim")) return;
    if (NIGHT) {
      setBriefing({ phase: "done", mode: "evening", title: "FECHAMENTO DO DIA", cards: EVENING.map((s) => s.card), readiness: null, closing: EVENING_CLOSING });
      return;
    }
    const closing = "Hoje, leve um guarda-chuva e mantenha o foco no essencial.";
    setBriefing({ phase: "done", mode: "morning", title: "BRIEFING", cards: SEGMENTS.map((s) => s.card), readiness: READINESS, closing });
  }, []);

  useEffect(() => {
    if (!run) return undefined;
    let alive = true;
    // Fala simulada: espera o tempo da frase ou até clicarem em PRÓXIMO
    const say = async (text) => {
      if (!alive) return;
      setState("speaking");
      await new Promise((resolve) => {
        const t = setTimeout(resolve, speechMs(text));
        skipRef.current = () => { clearTimeout(t); resolve(); };
      });
      skipRef.current = null;
    };
    (async () => {
      const segs = NIGHT ? EVENING : SEGMENTS;
      setUserText(NIGHT ? "Boa noite" : "Bom dia");
      setResponse("");
      setCards([]);
      setState("processing");
      await wait(900);
      const opening = NIGHT
        ? "Boa noite, Patrick. Hora do balanço de quarta-feira, 2 de dezembro. O dia está limpo: nenhuma tarefa pendente e nada marcado para amanhã."
        : "Bom dia. Hoje é quarta-feira, 4 de novembro. Revisei o que já está consolidado e nada exige interromper a sua manhã.";
      setBriefing(NIGHT
        ? { phase: "running", mode: "evening", title: "FECHAMENTO DO DIA", tabs: EVENING_TABS, greeting: "Boa noite.",
          opening: "Dia encerrado sem pendências", opening_sub: "nada ficou para amanhã", index: -1, total: segs.length,
          plan: segs.map((seg) => seg.card), current: null, cards: [], speech: opening }
        : { phase: "running", mode: "morning", title: "BRIEFING", tabs: TABS, greeting: "Bom dia.",
          opening: "Sem desvios relevantes", opening_sub: "dados consolidados desde ontem", index: -1, total: segs.length,
          plan: segs.map((seg) => seg.card), current: null, cards: [], speech: opening });
      setResponse(opening);
      await say(opening);
      for (let i = 0; i < segs.length && alive; i += 1) {
        const s = segs[i];
        setBriefing((b) => ({ ...b, index: i, total: segs.length, activeTab: s.tab, progress: s.progress, speech: s.speech, current: s.card, cards: [...b.cards, s.card] }));
        setResponse(s.speech);
        await say(s.speech);
      }
      if (!alive) return;
      const closing = NIGHT ? EVENING_CLOSING : "Hoje, resolva primeiro os e-mails que pedem ação e depois mantenha o foco no essencial.";
      const all = segs.map((seg) => seg.card);
      setBriefing((b) => ({ ...b, phase: "done", cards: all, readiness: NIGHT ? null : READINESS, closing }));
      setCards([{ type: "briefing", data: { cards: all, closing } }]);
      setResponse(closing);
      await say(closing);
      setState("idle");
    })();
    return () => { alive = false; };
  }, [run]);

  const STATE_LABEL = { idle: "Em espera", processing: "Processando", speaking: "Falando" };
  return (
    <>
      <HudLayout
        aiName="J.A.R.V.I.S."
        stateLabel={STATE_LABEL[state]}
        jarvisState={state}
        listening={false}
        interim=""
        connected
        services={{ ai: true, microphone: true, camera: true, internet: true, backend: true }}
        busy={state !== "idle"}
        api={() => Promise.reject(new Error("demo"))}
        userText={userText}
        response={response}
        responseCards={cards}
        briefing={briefing}
        onCloseBriefing={() => setBriefing(null)}
        onSkipBriefing={() => skipRef.current && skipRef.current()}
        photoUrl="/brand/avatar-512.png"
        error=""
        onCommand={() => setRun((n) => n + 1)}
        onToggleZen={() => {}}
        onOpenWidgets={() => {}}
        orbSlot={<WireOrb state={state} />}
        commandSlot={null}
        tasksSlot={null}
      />
      <button type="button" className="bf-demo-run" onClick={() => setRun((n) => n + 1)}>▶ Simular {NIGHT ? '"boa noite"' : '"bom dia"'}</button>
    </>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<Demo />);
