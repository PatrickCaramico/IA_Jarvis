// V6.6.5: MODO NUVEM com a central de sempre.
// Com o notebook desligado, a central (mesmo layout do app e do site) continua rodando: este adaptador
// fica no lugar do backend do PC. As chamadas `${API_URL}/api/...` e o WebSocket `/ws` passam a ser
// respondidos pela nuvem (funções do Netlify, utils/cloudApi.js): conversa com a IA, compras, tarefas,
// lembretes, alarmes, água, notícias e clima. O que só existe no PC (câmera, Spotify, controle do
// Windows...) responde "precisa do notebook ligado".
import { jaVisto } from "./avisosCelular.js";
import { criarBuscaLenta } from "./buscaLenta.js";
import { API_URL, WS_URL, clientId, telaRemota } from "./api.js";
import { CLOUD_URL, change, cloud, cloudChanged, cloudToken } from "./cloudApi.js";
import { APP_VERSION } from "./version.js";
import { daNuvem } from "./calendario.js";
import { montaHoje } from "./cloudHoje.js";
import { cloudTrack } from "./nowPlaying.js";
import { quickReply } from "./quickReply.js";
import { startPolling } from "./polling.js";
import { volumeDaVoz } from "./sussurro.js";

const NEEDS_PC = "Isso eu só faço ligado direto ao PC, senhor: abra pelo Wi-Fi de casa ou pelo Tailscale. Pela nuvem, cuido de conversa, listas, lembretes, alarmes, água, notícias e clima.";
const DAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

let installed = false;
let status = {};
let state = null; // última foto das listas da nuvem
const sockets = new Set();

function emit(event) {
  for (const s of sockets) s._deliver(event);
}

// V6.6.9: a voz da nuvem é a MESMA do PC (vozes neurais da Microsoft, estilo escolhido em Ajustes):
// a nuvem gera o MP3 (/api/cloud/tts) e ele toca aqui. Sem internet ou com erro, cai na voz do aparelho.
let playing = null;

function stopVoice() {
  if (playing) {
    try {
      playing.pause();
    } catch {
      /* já parado */
    }
    playing = null;
  }
  try {
    window.speechSynthesis?.cancel();
  } catch {
    /* sem voz do navegador */
  }
}

async function cloudVoice(text) {
  const token = cloudToken();
  const res = await fetch(`${CLOUD_URL}/tts`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(`voz ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const audio = new Audio(url);
  audio.volume = volumeDaVoz(status.prefs); // V9.6.3: "fala baixo" vale também aqui
  playing = audio;
  await new Promise((resolve, reject) => {
    const done = () => {
      URL.revokeObjectURL(url);
      if (playing === audio) playing = null;
      resolve();
    };
    audio.addEventListener("ended", done, { once: true });
    audio.addEventListener("pause", done, { once: true });
    audio.addEventListener("error", () => reject(new Error("áudio")), { once: true });
    audio.play().catch(reject);
  });
}

function deviceVoice(clean, onEnd) {
  try {
    if (window.JarvisApp?.say) {
      window.JarvisApp.say(clean); // app Android: voz do Android
      setTimeout(() => onEnd?.(), Math.min(15000, 900 + clean.length * 65));
      return;
    }
  } catch {
    /* segue para a voz do navegador */
  }
  try {
    const synth = window.speechSynthesis;
    if (!synth) throw new Error("sem voz");
    synth.cancel();
    const u = new SpeechSynthesisUtterance(clean);
    u.lang = "pt-BR";
    u.volume = volumeDaVoz(status.prefs);
    const voice = synth.getVoices().find((v) => /pt[-_]BR/i.test(v.lang));
    if (voice) u.voice = voice;
    u.onend = () => onEnd?.();
    u.onerror = () => onEnd?.();
    synth.speak(u);
  } catch {
    onEnd?.();
  }
}

function speak(text, onEnd) {
  const clean = String(text || "").trim();
  if (!clean || status.prefs?.silent_mode) {
    onEnd?.();
    return;
  }
  stopVoice();
  cloudVoice(clean)
    .then(() => onEnd?.())
    .catch(() => deviceVoice(clean, onEnd));
}

let trackFetchedAt = 0; // V8.12.2: última busca da música do PC (cartão do Spotify)

async function refresh() {
  state = await cloud("/state");
  return state;
}

async function current() {
  return state || refresh();
}

function water(st) {
  const w = st.agua || {};
  return {
    reminder_interval_min: 120, start_hour: 8, end_hour: 22,
    ...w,
    last: (w.logs || []).at(-1) || null,
  };
}

async function broadcastLists() {
  const st = await refresh();
  emit({ type: "shopping", items: st.compras });
  emit({ type: "water_updated", data: water(st) });
}

function weather(w) {
  const week = (w.week || []).map((d, i) => {
    const [, m, day] = d.date.split("-");
    const wd = (new Date(`${d.date}T12:00:00Z`).getUTCDay() + 6) % 7;
    return {
      label: i === 0 ? "Hoje" : i === 1 ? "Amanhã" : `${DAYS[wd]} ${Number(day)}`,
      max: d.max, min: d.min, rain: d.rain, icon: d.icon, desc: d.description, date: `${day}/${m}`,
    };
  });
  const t = w.week?.[1];
  return {
    ...w,
    tomorrow: t ? { minimum: t.min, maximum: t.max, description: t.description, rain_probability: t.rain } : null,
    week,
  };
}

function agenda(st) {
  const today = (st.agora || "").slice(0, 10);
  const items = [
    // V6.7.4: compromissos da agenda que o PC mandou
    ...(st.agenda || []).map((e) => ({ at: e.inicio.replace("T", " ").slice(0, 16), title: e.titulo, kind: "agenda" })),
    ...st.lembretes.map((r) => ({ at: r.data_hora, title: r.texto, kind: "lembrete" })),
    ...st.alarmes.map((a) => ({ at: a.proximo, title: a.rotulo || `Alarme ${a.hora}`, kind: "alarme" })),
  ].filter((i) => i.at && i.at >= (st.agora || "")).sort((a, b) => a.at.localeCompare(b.at)).slice(0, 4);
  return items.map((i) => ({ ...i, label: `${i.at.startsWith(today) ? "Hoje" : i.at.slice(0, 10) > today ? "Amanhã" : i.at.slice(0, 10)} ${i.at.slice(11, 16)}` }));
}

const byId = (list, id) => list.find((i) => String(i.id) === String(id));

const CLOUD_AGENTS = [
  { name: "rotas", label: "Agente de rotas", icon: "🧭", desc: "Guarda seus lugares e abre a rota no Google Maps, saindo de onde você está.",
    examples: ["quero ir para o trabalho", "me leva pra academia a pé", "rota para o aeroporto de Guarulhos de ônibus"] },
  { name: "pesquisa", label: "Agente de pesquisa", icon: "🔎", desc: "Pesquisa no YouTube e abre no aparelho em que você pediu.",
    examples: ["abre o YouTube e pesquisa receita de bolo", "procura lofi no YouTube"] },
];

// V7.9: os 6 agentes de conversa (fora de casa só Mercado, Secretário e Professor respondem; os outros pedem o PC)
const CLOUD_CHAT_AGENTS = [
  { id: "rotas", label: "Agente de rotas", icon: "🧭", desc: "Rotas e lugares salvos (com o PC ligado).", examples: ["quero ir para o trabalho"], aliases: ["rotas", "rota", "mapa"], pc: true },
  { id: "pesquisa", label: "Agente de pesquisa", icon: "🔎", desc: "Pesquisa na internet e no YouTube (com o PC ligado).", examples: ["procura receita de pão no YouTube"], aliases: ["pesquisa", "busca", "youtube"], pc: true },
  { id: "mercado", label: "Agente de mercado", icon: "🛒", desc: "Lista de compras, receitas com o que tem em casa e quantidades.", examples: ["monta a lista para um churrasco de 10 pessoas", "o que falta comprar?"], aliases: ["mercado", "compras", "lista"] },
  { id: "financas", label: "Agente de finanças", icon: "💰", desc: "Fora de casa: resumo das dívidas e vencimentos, e anotar gastos e pagamentos (vão para o PC).", examples: ["quanto eu devo no total?", "paguei a parcela do carro", "gastei 54 no mercado"], aliases: ["financas", "finanças", "dinheiro", "gastos", "dividas"] },
  { id: "secretario", label: "Agente secretário", icon: "📅", desc: "Lembretes e tarefas (a agenda do Google com o PC ligado).", examples: ["me lembra de pagar a luz dia 20", "quais são minhas tarefas?"], aliases: ["secretario", "secretário", "agenda"] },
  { id: "professor", label: "Agente professor", icon: "🧠", desc: "Explica matérias (com o Holograma) e faz perguntas tipo prova.", examples: ["me explica frações", "me faz 3 perguntas sobre a Revolução Francesa"], aliases: ["professor", "prof", "estudos"] },
];

// V6.7.4: música no próprio celular (só o app Android sabe apertar os botões de mídia e abrir o Spotify)
function canMusic() {
  try {
    return typeof window.JarvisApp?.media === "function";
  } catch {
    return false;
  }
}

function playMusic(command, search = "") {
  if (!canMusic()) return false;
  try {
    if (command === "tocar" && search) return window.JarvisApp.openSpotify(search);
    const key = { tocar: "play", pausar: "pause", proxima: "next", anterior: "previous" }[command] || "toggle";
    return window.JarvisApp.media(key);
  } catch {
    return false;
  }
}

async function chat(message) {
  // V8.12.4: "olá", "tudo bem?", "obrigado", hora e data respondem na hora, sem ir à nuvem nem à IA
  // (antes até um cumprimento esperava o Netlify e o Gemini). Vale a mesma regra do PC.
  const quick = quickReply(message, { name: status.nome || "" });
  if (quick) {
    emit({ type: "response", text: quick, cards: [], local: true });
    emit({ type: "state", state: "speaking" });
    speak(quick, () => emit({ type: "state", state: "idle" }));
    return { status: "ok", response: quick, cards: [], source: "local" };
  }
  emit({ type: "state", state: "processing" });
  try {
    const res = await cloud("/chat", { method: "POST", body: { message, pode_musica: canMusic() }, timeout: 45000 });
    for (const a of res.actions || []) {
      if (a.tipo === "musica" && a.ok) playMusic(a.comando, a.busca);
      // V6.8: agentes de rotas e pesquisa: abre o Google Maps / YouTube neste aparelho
      if (a.tipo === "abrir_url" && a.ok && /^https:\/\//.test(a.url || "")) {
        const rotas = a.agente === "rotas";
        emit({ type: "agent", agent: a.agente, label: rotas ? "Agente de rotas" : "Agente de pesquisa", icon: rotas ? "🧭" : "🔎", text: rotas ? `rota para ${a.rotulo}` : `buscando “${a.rotulo}” no YouTube` });
        emit({ type: "open_url", url: a.url, client_id: clientId() });
      }
    }
    const reply = res.reply || "";
    emit({ type: "response", text: reply, cards: [] });
    emit({ type: "state", state: "speaking" });
    speak(reply, () => emit({ type: "state", state: "idle" }));
    if ((res.actions || []).some((a) => a.ok && a.tipo !== "abrir")) broadcastLists().catch(() => {});
    return { status: "ok", response: reply, cards: [], source: "cloud" };
  } catch (err) {
    emit({ type: "state", state: "idle" });
    throw err;
  }
}

const lento = criarBuscaLenta(); // V9.6.3 (mobile): clima e contas mudam devagar

async function telaHoje() {
  const [st, clima, fin] = await Promise.all([refresh(), lento("clima", (signal) => cloud("/weather", { signal })), lento("contas", (signal) => cloud("/finance", { signal }))]);
  // o lembrete vencido que o senhor já abriu ou dispensou neste celular não volta como novidade
  let ponto = null; let lidos = [];
  try {
    ponto = localStorage.getItem("jarvis.avisos.nuvem.id");
    lidos = JSON.parse(localStorage.getItem("jarvis.avisos.nuvem.lidos") || "[]");
  } catch { /* sem armazenamento: mostra */ }
  const vencidos = (st?.vencidos || []).filter((r) => !jaVisto(r.aviso, ponto, lidos));
  return montaHoje({ st: { ...st, vencidos }, clima: clima.valor, fin: fin.valor, idades: { clima, contas: fin } });
}

/** Responde um pedido da central como o backend do PC responderia. */
async function route(method, path, query, body) {
  const ok = (data) => ({ status: 200, data });
  switch (`${method} ${path}`) {
    case "GET /api/health":
      return ok({ status: "ok", version: APP_VERSION, cloud: true });
    case "GET /api/profile":
      return ok({ name: status.nome || "", has_photo: true, cloud: true, access: { state: "unlocked", effective: "unlocked", enforced: false } });
    case "GET /api/profile/photo":
      return { status: 404, data: {} };
    case "POST /api/access/retomar": // V9.6.8: na nuvem quem confere é a entrada dela
      return ok({ pode: true, access: { state: "unlocked", effective: "unlocked", enforced: false } });
    case "GET /api/access":
    case "POST /api/access/lock":
      return ok({ state: "unlocked", effective: "unlocked", enforced: false });
    case "GET /api/auth/pin/status":
      return ok({ has_pin: false });
    case "GET /api/auth/token":
      return ok({ token: "" });
    case "GET /api/prefs":
    case "PATCH /api/prefs":
      return ok({ ai_name: status.assistente || "JARVIS", hands_free_enabled: true, lock_mic_on: true, ...(status.prefs || {}), cloud: true });
    case "GET /api/tasks": {
      const st = await current();
      return ok({ tasks: query.get("include_completed") === "true" ? st.tarefas : st.tarefas.filter((t) => !t.concluida) });
    }
    case "POST /api/tasks": {
      const res = await change({ op: "task_add", texto: body.texto });
      refresh().catch(() => {});
      return ok({ status: "ok", task: res.result });
    }
    case "GET /api/shopping":
      return ok({ items: (await refresh()).compras });
    case "POST /api/shopping": {
      await change({ op: "shopping_add", itens: String(body.texto || "").split(/,|\se\s/).map((s) => s.trim()).filter(Boolean) });
      const st = await refresh();
      emit({ type: "shopping", items: st.compras });
      return ok({ items: st.compras });
    }
    case "POST /api/shopping/clear": {
      await change({ op: "shopping_clear", tudo: query.get("all") === "true" });
      const st = await refresh();
      emit({ type: "shopping", items: st.compras });
      return ok({ items: st.compras });
    }
    case "GET /api/water":
      return ok(water(await refresh()));
    case "POST /api/water/add":
      await change({ op: "water_add", ml: body.ml });
      break;
    case "POST /api/water/undo":
      await change({ op: "water_undo" });
      break;
    case "POST /api/water/goal":
      await change({ op: "water_goal", goal_ml: body.goal_ml });
      break;
    case "GET /api/reminders":
      return ok({ reminders: (await refresh()).lembretes });
    case "POST /api/reminders": {
      const res = await change({ op: "reminder_add", texto: body.texto, data_hora: body.data_hora });
      return ok({ status: "ok", reminder: res.result });
    }
    case "GET /api/alarms":
      return ok({ alarms: (await refresh()).alarmes.map((a) => ({ ...a, descricao: `${a.hora}${a.rotulo ? ` · ${a.rotulo}` : ""}` })), ringing: null });
    case "GET /api/alarms/ringing":
      return ok({ ringing: false });
    case "GET /api/agenda/next":
      return ok({ items: agenda(await refresh()) });
    // V6.8.3: Central de Agentes fora de casa (o catálogo é o mesmo do PC: backend/modules/agents.py)
    case "GET /api/agents":
      return ok({ agents: CLOUD_AGENTS, places: (await refresh()).lugares || {}, chat_agents: CLOUD_CHAT_AGENTS });
    case "GET /api/desk": { // V8.0: Modo Desk fora de casa (aparência e nível vêm do PC; personalizar é no PC)
      const d = await cloud("/desk");
      return ok({ avatar: d.avatar || undefined, cor: d.cor, nivel: d.nivel, tema: d.tema || null, ilha: { ligada: false, tamanho: "media", atalho: "" }, cloud: true });
    }
    case "PATCH /api/desk":
      return { status: 503, data: { detail: "A aparência do JARVIS é personalizada no PC." } };
    case "GET /api/desk/xp": {
      const d = await cloud("/desk");
      return ok({ ...d.nivel, eventos: [], cloud: true });
    }
    case "GET /api/desk/habits": {
      const d = await cloud("/desk");
      const itens = d.habitos || [];
      return ok({ itens, feitos_hoje: itens.filter((h) => h.hoje).length, total: itens.length, cloud: true });
    }
    case "GET /api/desk/clips":
      return ok({ pausado: false, itens: [], cloud: true });
    case "GET /api/desk/missions": { // V8.1: missões e ofensiva fora de casa (as de bem-estar dá para marcar)
      const d = await cloud("/desk");
      return ok({ ...(d.missoes || { itens: [], feitas: 0, total: 0, semana: null, novos: [], ofensiva: { atual: 0, recorde: 0, protetores: 0, max_protetores: 2 } }), cloud: true });
    }
    case "POST /api/desk/missions/seen":
      return ok({ ok: true });
    case "POST /api/desk/missions/answer":
      return { status: 503, data: { detail: "As perguntas sobre você são respondidas no PC (vão para a memória)." } };
    case "GET /api/desk/memory-map":
      return ok({ nos: [{ id: "eu", rotulo: "Você", tipo: "centro" }], ligacoes: [], total: 0, cloud: true });
    case "GET /api/brain": // V8.2: as chaves das IAs ficam só no PC
      return ok({ modo: "auto", automatico: true, ativa: "", provedores: [], cloud: true });
    case "POST /api/brain/key":
      return { status: 503, data: { detail: "A chave da IA é colada no próprio PC (ela fica só no .env de lá)." } };
    case "POST /api/desk/test-ai":
      return { status: 503, data: { detail: "O teste da IA é feito no PC." } };
    case "GET /api/world/alerts": // V7.11: os avisos do Olho de Deus saem do PC
      return ok({ ligados: { chuva: true, perto: true, iss: true }, cloud: true });
    case "POST /api/world/alerts":
      return { status: 503, data: { detail: "Os avisos do Olho de Deus são ligados e desligados no PC." } };
    case "GET /api/world/home": {
      const w = await cloud("/weather");
      return ok({ home: w.coords ? { lat: w.coords.lat, lon: w.coords.lon, nome: w.place } : null });
    }
    case "GET /api/finance/dashboard": { // V7.10: fora de casa, só o resumo
      const f = await cloud("/finance");
      return ok({ ...f, cloud: true, atrasados_qtd: f.atrasados || 0, dividas: [], contas: [], cartoes: [], atrasados: [], plano: { tem_dividas: false } });
    }
    case "POST /api/agents/chat": // V7.9: conversa direta com um agente, fora de casa
      return ok(await cloud("/agent-chat", { method: "POST", body: { agent: body.agent, message: body.message }, timeout: 45000 }));
    case "POST /api/agents/chat/confirm":
      return ok(await cloud("/agent-chat/confirm", { method: "POST", body: { agent: body.agent, acao: body.acao } }));
    case "POST /api/agents/places": {
      await change({ op: "place_set", nome: body.name, endereco: body.address });
      return ok({ places: (await refresh()).lugares || {} });
    }
    case "POST /api/photo/ask": // V7.8: foto da galeria fora de casa (não é guardada)
      return ok(await cloud("/photo", { method: "POST", body: { image: body.image, question: body.question, mode: body.mode }, timeout: 60000 }));
    case "POST /api/photo/apply":
      return ok(await cloud("/photo/apply", { method: "POST", body: { acao: body.acao } }));
    case "POST /api/tts/prefetch": // V7.5: na nuvem a voz é gerada na hora
      return ok({ started: 0 });
    case "POST /api/holo/ask": // V7.14: perguntar no meio, quiz, salvos e cartão rápido, fora de casa
      return ok(await cloud("/holo/ask", { method: "POST", body: { titulo: body.titulo, cena: body.cena, pergunta: body.pergunta }, timeout: 45000 }));
    case "POST /api/holo/quiz":
      return ok(await cloud("/holo/quiz", { method: "POST", body: { titulo: body.titulo, falas: body.falas }, timeout: 45000 }));
    case "GET /api/holo/saved":
      return ok(await cloud("/holo/saved"));
    case "POST /api/holo/saved":
      return ok(await cloud("/holo/saved", { method: "POST", body: { data: body.data, query: body.query } }));
    case "POST /api/quickcard":
      return ok(await cloud("/quickcard", { method: "POST", body: { pergunta: body.pergunta, resposta: body.resposta }, timeout: 30000 }));
    case "POST /api/holo": // V7.1: HOLOGRAMA fora de casa
      return ok(await cloud("/holo", { method: "POST", body: { query: body.query, kind: body.kind }, timeout: 60000 }));
    case "POST /api/camera/ask":
      // V6.8.2: "o que é isso?" pela câmera do celular, fora de casa
      return ok(await cloud("/vision", { method: "POST", body: { image: body.image, question: body.question }, timeout: 45000 }));
    case "GET /api/integrations/spotify/track": { // V8.12.2: a música do PC (antes o cartão ficava "sem sinal")
      // o PC manda a música a cada ~1 min: buscar mais vezes que isso só gastaria chamadas da função da Netlify
      if (Date.now() - trackFetchedAt > 60_000) {
        trackFetchedAt = Date.now();
        await refresh();
      }
      return ok(cloudTrack((state || {}).tocando));
    }
    case "POST /api/integrations/spotify/control": {
      // botões de música da central: no app, viram os botões de mídia do celular
      const map = { play: "tocar", resume: "tocar", pause: "pausar", next: "proxima", previous: "anterior", prev: "anterior" };
      if (playMusic(map[body.action] || "tocar")) return ok({ status: "ok" });
      return { status: 503, data: { detail: "No navegador eu não controlo a música. Pelo app do JARVIS no celular, dá." } };
    }
    case "GET /api/integrations/google-calendar/status": {
      const st = await refresh();
      return ok({ connected: (st.agenda || []).length > 0, cloud: true });
    }
    case "GET /api/integrations/google-calendar/events":
      return ok({ events: ((await refresh()).agenda || []).map((e, i) => ({ id: `nuvem-${i}`, title: e.titulo, start: e.inicio, location: e.local, link: "" })) });
    case "GET /api/calendario": // V9.6.5: só o que o PC mandou, dizendo de quando é
      return ok(daNuvem(await refresh(), query.get("de") || "", query.get("ate") || ""));
    case "GET /api/weather":
      return ok(weather(await cloud(`/weather${query.get("city") ? `?city=${encodeURIComponent(query.get("city"))}` : ""}`)));
    case "GET /api/news":
      return ok({ category: query.get("category") || "", items: (await cloud(`/news?q=${encodeURIComponent(query.get("category") || "")}`)).items });
    case "GET /api/news/search":
      return ok({ query: query.get("q") || "", items: (await cloud(`/news?q=${encodeURIComponent(query.get("q") || "")}`)).items });
    case "GET /api/briefing/news-themes":
      return ok({ items: (status.prefs?.briefing_news_themes || []).map((t) => ({ title: t.title, query: t.q, count: 1 })) });
    case "POST /api/chat":
    case "POST /api/trigger-jarvis":
      return ok(await chat(body.message || ""));
    case "POST /api/chat/clear":
      await cloud("/chat/clear", { method: "POST" });
      emit({ type: "chat_cleared" });
      return ok({ ok: true });
    case "POST /api/speak":
    case "POST /api/speak/pc":
      speak(body.text);
      return ok({ ok: true });
    case "POST /api/cancel":
      stopVoice();
      emit({ type: "state", state: "idle" });
      return ok({ status: "canceled" });
    case "GET /api/hoje": return ok(await telaHoje());
    case "GET /api/celular/avisos": { // V9.6.3 (mobile): o resumo do que chegou com o app fechado, também fora de casa
      const desde = Number(query.get("desde") ?? -1);
      const feed = await cloud(`/notifications?since=${desde}`);
      return ok({ itens: feed.items || [], ultimo: feed.latest, dono: feed.dono === true }); // quem diz é a nuvem: com o modo família ligado no PC, não abre
    }
    case "GET /api/devices":
      return ok({ items: [] });
    case "GET /api/notifications":
    case "GET /api/countdowns":
    case "GET /api/sites":
    case "GET /api/protocols":
    case "GET /api/profiles":
      return ok({ items: [], profiles: [] });
    default:
      break;
  }
  // V8.0: marcar um hábito fora de casa (o PC aplica na sincronização)
  const habit = path.match(/^\/api\/desk\/habits\/([\w-]{1,20})\/toggle$/);
  if (habit && method === "POST") {
    const d = await cloud("/desk/habit", { method: "POST", body: { item: habit[1], feito: body.feito !== false } });
    const itens = d.habitos || [];
    return ok({ itens, feitos_hoje: itens.filter((h) => h.hoje).length, total: itens.length, habito: itens.find((h) => h.id === habit[1]), cloud: true });
  }
  // V8.1: missão de bem-estar marcada fora de casa; abrir Holograma/Olho de Deus conta só no PC
  const mission = path.match(/^\/api\/desk\/missions\/([\w-]{1,30})\/done$/);
  if (mission && method === "POST") return ok({ missoes: { ...(await cloud("/desk/mission", { method: "POST", body: { item: mission[1] } })), cloud: true } });
  if (/^\/api\/desk\/missions\/track\//.test(path) && method === "POST") return ok({ completas: [], cloud: true });
  // V7.14: uma apresentação salva (rever sem gastar IA) e apagar
  const saved = path.match(/^\/api\/holo\/saved\/([\w-]{1,40})$/);
  if (saved && method === "GET") return ok(await cloud(`/holo/saved?id=${encodeURIComponent(saved[1])}`));
  if (saved && method === "DELETE") return ok(await cloud("/holo/saved/delete", { method: "POST", body: { id: saved[1] } }));
  // V7.11: camadas e resumo do Olho de Deus (fontes públicas, a nuvem busca igual ao PC)
  if (method === "GET" && path.startsWith("/api/world/")) {
    return ok({ ...(await cloud(`/world/${path.slice(11)}${query.toString() ? `?${query}` : ""}`, { timeout: 30000 })), cloud: true });
  }
  // rotas com id: /api/tasks/3/complete, /api/tasks/3, /api/shopping/2, /api/reminders/4, /api/alarms/1
  let m = path.match(/^\/api\/tasks\/(\d+)(\/complete)?$/);
  if (m) {
    const t = byId((await current()).tarefas, m[1]);
    if (!t) return { status: 404, data: { detail: "Tarefa não encontrada." } };
    await change(m[2] ? { op: "task_done", texto: t.texto } : { op: "task_remove", texto: t.texto });
    return ok({ status: "ok", task: t });
  }
  m = path.match(/^\/api\/shopping\/(\d+)$/);
  if (m) {
    const item = byId((await current()).compras, m[1]);
    if (!item) return { status: 404, data: { detail: "Item não encontrado." } };
    await change(method === "DELETE" ? { op: "shopping_remove", texto: item.texto } : { op: "shopping_set", texto: item.texto, comprado: body.comprado !== false });
    const st = await refresh();
    emit({ type: "shopping", items: st.compras });
    return ok({ items: st.compras });
  }
  m = path.match(/^\/api\/reminders\/(\d+)$/);
  if (m && method === "DELETE") {
    const r = byId((await current()).lembretes, m[1]);
    if (r) await change({ op: "reminder_remove", texto: r.texto, data_hora: r.data_hora });
    return ok({ status: "ok" });
  }
  m = path.match(/^\/api\/alarms\/(\d+)$/);
  if (m && method === "DELETE") {
    const a = byId((await current()).alarmes, m[1]);
    if (a) await change({ op: "alarm_remove", hora: a.hora, rotulo: a.rotulo });
    return ok({ status: "ok" });
  }
  m = path.match(/^\/api\/agents\/chat\/([a-zà-ú@]+)$/i); // V7.9: conversa salva de um agente
  if (m && method === "GET") return ok(await cloud(`/agent-chat/history?agent=${encodeURIComponent(m[1])}`));
  if (m && method === "DELETE") return ok(await cloud("/agent-chat/clear", { method: "POST", body: { agent: m[1] } }));
  if (path.startsWith("/api/water")) {
    const st = await refresh();
    emit({ type: "water_updated", data: water(st) });
    return ok(water(st));
  }
  // o resto: leitura vazia (o painel some ou fica em espera) e ação = "precisa do notebook"
  if (method === "GET") return ok({});
  return { status: 503, data: { detail: NEEDS_PC, cloud: true } };
}

class CloudSocket {
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    sockets.add(this);
    setTimeout(() => {
      if (this.readyState !== 0) return;
      this.readyState = 1;
      this.onopen?.({});
      this._deliver({ type: "state", state: "idle" });
    }, 30);
  }

  _deliver(event) {
    if (this.readyState !== 1) return;
    setTimeout(() => this.onmessage?.({ data: JSON.stringify(event) }), 0);
  }

  send(data) {
    if (data === "ping") setTimeout(() => this.onmessage?.({ data: "pong" }), 20);
  }

  close() {
    if (this.readyState === 3) return;
    this.readyState = 3;
    sockets.delete(this);
    this.onclose?.({});
  }

  addEventListener() {}

  removeEventListener() {}
}

/** Liga o adaptador (uma vez). `info` = /api/cloud/status (nome, assistente, prefs). */
export function installCloudShim(info) {
  status = info || {};
  if (installed) return;
  installed = true;
  window.__JARVIS_CLOUD__ = true;
  telaRemota(); // V9.6.3 (mobile): na nuvem, nenhuma tela é a do PC
  window.__JARVIS_CLOUD_SPEAK__ = (text) => speak(text);
  try {
    localStorage.setItem("jarvis.onboarding.done", "1"); // quem usa a nuvem já conhece o JARVIS
  } catch {
    /* sem armazenamento */
  }
  document.documentElement.dataset.cloud = "1";
  // V9.6.3 (mobile): o aviso do topo virou o cartão components/CloudStatus.jsx (estado do PC, comandos e sessão)
  window.dispatchEvent(new Event("jarvis-cloud-on"));
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, init = {}) => {
    const url = typeof input === "string" ? input : input.url;
    if (!url.startsWith(API_URL)) return realFetch(input, init);
    const u = new URL(url);
    const method = (init.method || "GET").toUpperCase();
    let body = {};
    try {
      body = init.body ? JSON.parse(init.body) : {};
    } catch {
      body = {};
    }
    let res;
    try {
      if (method !== "GET") setTimeout(cloudChanged, 1500); // hábito, missão, agente: também esperam o PC
      res = await route(method, u.pathname.replace(/\/+$/, ""), u.searchParams, body);
    } catch (err) {
      res = { status: err.status || 502, data: { detail: err.message || "Falha no modo nuvem." } };
    }
    return new window.Response(JSON.stringify(res.data ?? {}), { status: res.status, headers: { "Content-Type": "application/json" } });
  };
  const RealSocket = window.WebSocket;
  const wsBase = WS_URL.split("?")[0];
  function ShimSocket(url, protocols) {
    if (String(url).startsWith(wsBase)) return new CloudSocket(url);
    return new RealSocket(url, protocols);
  }
  ShimSocket.CONNECTING = 0;
  ShimSocket.OPEN = 1;
  ShimSocket.CLOSING = 2;
  ShimSocket.CLOSED = 3;
  window.WebSocket = ShimSocket;
  // avisos da nuvem (lembrete, alarme, água) com a central aberta
  let since = null;
  const poll = async () => {
    try {
      const feed = await cloud(`/notifications?since=${since ?? -1}`);
      if (since !== null) {
        for (const n of feed.items) {
          emit({ type: "alert", text: `${n.title}: ${n.body}` });
          speak(`${n.title}. ${n.body}`);
        }
      }
      since = feed.latest;
    } catch {
      /* tenta de novo no próximo ciclo */
    }
  };
  // V9.6.3 (mobile): era a cada 20 s, também com o app fora de vista. O lembrete com hora marcada já toca pelo próprio celular
  startPolling(poll, 60000);
}

export function cloudShimActive() {
  return installed;
}
