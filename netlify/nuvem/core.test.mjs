// Testes do modo nuvem: node --test netlify/nuvem/core.test.mjs   (ou: npm run test:nuvem, na raiz)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { agendaComPrazo, agendaText, apply, checkToken, describeOp, EMERGENCY_REPLY, HEALTH_DIARY_REPLY, handle, isPcCommand, loadState, makeToken, nextAlarm, parseReply, parseRss, receiveSnapshot, refDe, spNow, textoSensivel, tick } from "./core.mjs";

function memStore() {
  const data = new Map();
  return {
    data,
    get: async (k) => (data.has(k) ? structuredClone(data.get(k)) : null),
    set: async (k, v) => { data.set(k, structuredClone(v)); },
  };
}

const ENV = { JARVIS_NUVEM_PIN: "1234", JARVIS_NUVEM_CHAVE: "segredo-de-teste" };
const NOW = new Date("2026-11-13T12:38:00Z"); // 09:38 em São Paulo, sexta-feira

function req(path, { method = "GET", body, token, headers = {} } = {}) {
  return new Request(`https://site.test/api/cloud${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

async function call(store, path, opts = {}, extra = {}) {
  const res = await handle(req(path, opts), { store, env: ENV, nowDate: NOW, ...extra });
  return { status: res.status, data: await res.json() };
}

async function login(store) {
  return (await call(store, "/login", { method: "POST", body: { pin: "1234" } })).data.token;
}

test("hora de São Paulo e próximo alarme", () => {
  const now = spNow(NOW);
  assert.equal(now.stamp, "2026-11-13 09:38");
  assert.equal(now.weekday, 4); // sexta
  assert.equal(nextAlarm("10:00", [], now), "2026-11-13 10:00");
  assert.equal(nextAlarm("07:00", [], now), "2026-11-14 07:00");
  assert.equal(nextAlarm("07:00", [0], now), "2026-11-16 07:00"); // próxima segunda
});

test("token assinado vale e expira", async () => {
  const t = await makeToken("k", NOW.getTime());
  assert.ok(await checkToken("k", t, NOW.getTime()));
  assert.ok(!(await checkToken("outra", t, NOW.getTime())));
  assert.ok(!(await checkToken("k", t, NOW.getTime() + 61 * 86400 * 1000)));
  assert.ok(!(await checkToken("k", "123.abc", NOW.getTime())));
});

test("PIN errado é recusado e bloqueia depois de muitas tentativas", async () => {
  const store = memStore();
  assert.equal((await call(store, "/login", { method: "POST", body: { pin: "0000" } })).status, 401);
  for (let i = 0; i < 8; i += 1) await call(store, "/login", { method: "POST", body: { pin: "9" } });
  assert.equal((await call(store, "/login", { method: "POST", body: { pin: "1234" } })).status, 429);
});

test("sem configuração o modo nuvem avisa (e o status é livre)", async () => {
  const store = memStore();
  const res = await handle(req("/state"), { store, env: {}, nowDate: NOW });
  assert.equal(res.status, 503);
  const st = await handle(req("/status"), { store, env: {}, nowDate: NOW });
  assert.equal((await st.json()).configured, false);
});

test("rotas exigem o token do PIN", async () => {
  const store = memStore();
  assert.equal((await call(store, "/state")).status, 401);
  const token = await login(store);
  assert.equal((await call(store, "/state", { token })).status, 200);
});

test("listas: compras, tarefas, água e lembretes", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/change", { method: "POST", token, body: { op: "shopping_add", itens: ["leite", "pão", "Leite"] } });
  await call(store, "/change", { method: "POST", token, body: { op: "shopping_set", texto: "leite", comprado: true } });
  await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "pagar a conta de luz" } });
  await call(store, "/change", { method: "POST", token, body: { op: "water_add", ml: 250 } });
  await call(store, "/change", { method: "POST", token, body: { op: "reminder_add", texto: "Remédio", data_hora: "2026-11-13 20:00" } });
  const { data } = await call(store, "/state", { token });
  assert.deepEqual(data.compras.map((i) => [i.texto, i.comprado]), [["Pão", false], ["Leite", true]]);
  assert.equal(data.tarefas[0].texto, "Pagar a conta de luz");
  assert.equal(data.agua.total_ml, 250);
  assert.equal(data.lembretes.length, 1);
  const bad = await call(store, "/change", { method: "POST", token, body: { op: "reminder_add", texto: "x", data_hora: "amanhã" } });
  assert.equal(bad.status, 400);
});

test("sincronização: o PC busca as operações e manda a foto; operações novas são reaplicadas", async () => {
  const store = memStore();
  const token = await login(store);
  const sync = { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE };
  await call(store, "/change", { method: "POST", token, body: { op: "shopping_add", itens: ["café"] } });
  assert.equal((await call(store, "/sync", { headers: { "X-Jarvis-Nuvem": "errada" } })).status, 401);
  const pulled = await call(store, "/sync", { headers: sync });
  assert.equal(pulled.data.ops.length, 1);
  // chegou uma operação nova enquanto o PC aplicava
  await call(store, "/change", { method: "POST", token, body: { op: "shopping_add", itens: ["açúcar"] } });
  const snap = { compras: [{ id: 7, texto: "Arroz", comprado: false }, { id: 8, texto: "Café", comprado: false }], perfil: { nome: "Patrick", cidade: "Campinas" } };
  const pushed = await call(store, "/sync", { method: "POST", headers: sync, body: { ack: pulled.data.last_id, snapshot: snap } });
  assert.equal(pushed.data.pending, 1);
  const { data } = await call(store, "/state", { token });
  assert.deepEqual(data.compras.map((i) => i.texto), ["Arroz", "Café", "Açúcar"]);
  assert.equal((await call(store, "/status")).data.nome, "Patrick");
});

test("avisos: lembrete vencido e alarme repetido viram notificação uma vez só", async () => {
  const store = memStore();
  const now = spNow(NOW);
  const state = await loadState(store);
  apply(state, { op: "reminder_add", texto: "Ligar para a mãe", data_hora: "2026-11-13 09:30" }, now);
  apply(state, { op: "alarm_add", hora: "09:35", dias: [4], rotulo: "" }, spNow(new Date("2026-11-13T12:00:00Z")));
  apply(state, { op: "water_add", ml: 250, time: "09:00" }, now);
  for (const k of ["lembretes", "alarmes", "agua"]) await store.set(k, state[k]);
  const fired = await tick(store, now);
  assert.deepEqual(fired.map((f) => f.kind).sort(), ["alarm", "reminder"]);
  assert.equal((await tick(store, now)).length, 0);
  assert.equal((await loadState(store)).alarmes[0].proximo, "2026-11-20 09:35");
  const token = await login(store);
  const feed = await call(store, "/notifications?since=0", { token });
  assert.equal(feed.data.items.length, 2);
  assert.equal(feed.data.latest, 2);
});

test("conversa: a IA responde em JSON e as ações mudam as listas", async () => {
  const store = memStore();
  const token = await login(store);
  let sent;
  const fetchFn = async (url, init) => {
    sent = { url, body: JSON.parse(init.body), headers: init.headers };
    const text = JSON.stringify({ resposta: "Coloquei leite na lista, senhor.", acoes: [{ tipo: "compras_add", itens: ["leite"] }, { tipo: "agua_add", ml: 500 }] });
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text }] } }] }), { status: 200 });
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const res = await handle(req("/chat", { method: "POST", token, body: { message: "coloca leite na lista e marca meio litro de água" } }), { store, env, fetchFn, nowDate: NOW });
  const data = await res.json();
  assert.equal(data.reply, "Coloquei leite na lista, senhor.");
  assert.ok(data.actions.every((a) => a.ok));
  assert.match(sent.url, /generativelanguage/);
  assert.equal(sent.headers["x-goog-api-key"], "g");
  const st = await handle(req("/state", { token }), { store, env, nowDate: NOW });
  const s = await st.json();
  assert.equal(s.compras[0].texto, "Leite");
  assert.equal(s.agua.total_ml, 500);
  assert.equal(s.conversa.length, 2);
});

test("conversa sem chave da IA explica o que configurar", async () => {
  const store = memStore();
  const token = await login(store);
  const { data } = await call(store, "/chat", { method: "POST", token, body: { message: "oi" } });
  assert.match(data.reply, /GEMINI_API_KEY/);
});

test("resposta da IA fora do formato vira texto", () => {
  assert.deepEqual(parseReply('```json\n{"resposta":"Olá","acoes":[]}\n```'), { resposta: "Olá", acoes: [] });
  assert.equal(parseReply("Bom dia, senhor.").resposta, "Bom dia, senhor.");
});

test("RSS do Google Notícias", () => {
  const xml = `<rss><channel><item><title>Chuva forte em SP - g1</title><link>https://news.google.com/a</link><pubDate>Fri, 13 Nov 2026 10:00:00 GMT</pubDate><source url="https://g1.globo.com">g1</source></item>
  <item><title><![CDATA[Dólar &amp; bolsa hoje]]></title><link>https://news.google.com/b</link></item></channel></rss>`;
  const items = parseRss(xml);
  assert.equal(items.length, 2);
  assert.equal(items[0].title, "Chuva forte em SP");
  assert.equal(items[0].source, "g1");
  assert.equal(items[1].title, "Dólar & bolsa hoje");
});

test("configurações da central chegam ao modo nuvem (validadas) e a personalidade vale na conversa", async () => {
  const store = memStore();
  const sync = { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE };
  const prefs = {
    ai_name: "Sexta-Feira", color_theme: "purple", theme_colors: { primary: "#a855f7", secondary: "#7c3aed", bg: "url(javascript:x)" },
    background_style: "space", personality_mode: "alexa", silent_mode: true, a11y_text_scale: 130, a11y_high_contrast: true,
    briefing_news_themes: [{ title: "Marvel", q: "Marvel" }, { title: "" }], water_quick_ml: [300, 9999], camera_index: 2,
  };
  await call(store, "/sync", { method: "POST", headers: sync, body: { ack: 0, snapshot: { perfil: { nome: "Patrick", assistente: "Sexta-Feira", prefs } } } });
  const { data } = await call(store, "/status");
  assert.equal(data.prefs.background_style, "space");
  assert.equal(data.prefs.personality_mode, "alexa");
  assert.deepEqual(data.prefs.theme_colors, { primary: "#a855f7", secondary: "#7c3aed" }); // cor inválida descartada
  assert.deepEqual(data.prefs.briefing_news_themes, [{ title: "Marvel", q: "Marvel" }]);
  assert.deepEqual(data.prefs.water_quick_ml, [300]);
  assert.equal(data.prefs.camera_index, undefined); // só as chaves da lista
  const token = await login(store);
  let system = "";
  const fetchFn = async (_url, init) => {
    system = JSON.parse(init.body).systemInstruction.parts[0].text;
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"resposta":"Ok.","acoes":[]}' }] } }] }));
  };
  await handle(req("/chat", { method: "POST", token, body: { message: "oi" } }), { store, env: { ...ENV, GEMINI_API_KEY: "g" }, fetchFn, nowDate: NOW });
  assert.match(system, /estilo Alexa/);
  assert.match(system, /Seu nome aqui é Sexta-Feira/);
});

test("voz da nuvem = voz do PC (validada); sem sincronizar, a padrão do JARVIS", async () => {
  const store = memStore();
  const token = await login(store);
  const calls = [];
  const synth = async (text, voice) => { calls.push({ text, voice }); return Buffer.from("MP3"); };
  const tts = async () => handle(req("/tts", { method: "POST", token, body: { text: "Bom dia, senhor." } }), { store, env: ENV, nowDate: NOW, synth });
  let res = await tts();
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("content-type"), "audio/mpeg");
  assert.equal(Buffer.from(await res.arrayBuffer()).toString(), "MP3");
  assert.deepEqual(calls[0].voice, { name: "pt-BR-AntonioNeural", rate: "-4%", pitch: "-3Hz" });
  const sync = { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE };
  await call(store, "/sync", { method: "POST", headers: sync, body: { ack: 0, snapshot: { perfil: { prefs: { voice: { name: "pt-BR-ThalitaMultilingualNeural", rate: "-2%", pitch: "+0Hz" } } } } } });
  res = await tts();
  assert.equal(calls[1].voice.name, "pt-BR-ThalitaMultilingualNeural");
  await call(store, "/sync", { method: "POST", headers: sync, body: { ack: 0, snapshot: { perfil: { prefs: { voice: { name: "<script>", rate: "999" } } } } } });
  res = await tts();
  assert.equal(calls[2].voice.name, "pt-BR-AntonioNeural"); // voz inválida descartada
  assert.equal((await handle(req("/tts", { method: "POST", body: { text: "oi" } }), { store, env: ENV, nowDate: NOW, synth })).status, 401);
});

test("bem-estar na nuvem: segurança fixa sem IA, respiração, e dor e humor que não saem do PC", async () => {
  const store = memStore();
  const token = await login(store);
  let llmCalls = 0;
  const fetchFn = async () => {
    llmCalls += 1;
    const text = JSON.stringify({ resposta: "Registrei, senhor.", acoes: [{ tipo: "humor", nota: 4 }] });
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text }] } }] }));
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const ask = async (message) => (await handle(req("/chat", { method: "POST", token, body: { message } }), { store, env, fetchFn, nowDate: NOW })).json();
  const crisis = await ask("Jarvis, quero morrer.");
  assert.match(crisis.reply, /188/);
  assert.match(crisis.reply, /192/);
  assert.equal((await ask("exercício de respiração")).reply.startsWith("Vamos respirar juntos"), true);
  // V9.6.3: a mesma lista de frases do backend (tests/test_skill_diario_saude.py)
  const frases = JSON.parse(readFileSync(new URL("../../backend/tests/dados/emergencia_frases.json", import.meta.url), "utf8"));
  assert.ok(frases.emergencia.length > 30);
  for (const m of frases.emergencia) assert.equal((await ask(m)).reply, EMERGENCY_REPLY, m);
  assert.ok(!JSON.stringify([...store.data.values()]).match(/desmai|sangue|overdose|peito/)); // a frase não fica em lugar nenhum
  for (const m of ["Jarvis, estou com dor de cabeça", "meu joelho está doendo", "meu humor hoje é 4", "Jarvis, sintoma", "sintoma enjoo", "estou com febre", "tô enjoado"]) assert.equal((await ask(m)).reply, HEALTH_DIARY_REPLY);
  assert.equal(llmCalls, 0); // nada disso passou pela IA
  for (const m of ["quais os sintomas de gripe?", "estou enjoado dessa música"]) assert.notEqual((await ask(m)).reply, HEALTH_DIARY_REPLY, m);
  for (const m of frases.nao) assert.notEqual((await ask(m)).reply, EMERGENCY_REPLY, m);
  assert.equal((await ask("o que é falta de ar?")).reply, "Registrei, senhor."); // pergunta não é relato
  assert.equal((await ask("vou me matar de rir com esse filme")).reply, "Registrei, senhor."); // expressão comum vai para a IA
  const ops = (await call(store, "/sync", { headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE } })).data.ops;
  assert.deepEqual(ops, []); // V9.6.3: o humor não é mais anotado pela nuvem
});

test("memórias aprendidas no PC chegam ao JARVIS da nuvem", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil: { memorias: ["Torce para o Palmeiras", 42, "Treina às 18h"] } } } });
  let system = "";
  const fetchFn = async (_url, init) => {
    system = JSON.parse(init.body).systemInstruction.parts[0].text;
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"resposta":"Ok.","acoes":[]}' }] } }] }));
  };
  await handle(req("/chat", { method: "POST", token, body: { message: "oi" } }), { store, env: { ...ENV, GEMINI_API_KEY: "g" }, fetchFn, nowDate: NOW });
  assert.match(system, /Torce para o Palmeiras; Treina às 18h/);
});

test("agenda do PC e música do celular na nuvem", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil: { agenda: [
    { titulo: "Dentista", inicio: "2026-11-14T15:00:00", local: "Centro" },
    { titulo: "Feriado", inicio: "2026-11-20" },
    { titulo: "Velho", inicio: "2026-11-01T10:00:00" },
    { titulo: "sem data" },
  ] } } } });
  let system = "";
  const fetchFn = async (_url, init) => {
    system = JSON.parse(init.body).systemInstruction.parts[0].text;
    const text = JSON.stringify({ resposta: "Abrindo Coldplay no Spotify, senhor.", acoes: [{ tipo: "musica", comando: "tocar", busca: "Coldplay" }] });
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text }] } }] }));
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const chatAs = async (pode_musica) => (await handle(req("/chat", { method: "POST", token, body: { message: "toca Coldplay", pode_musica } }), { store, env, fetchFn, nowDate: NOW })).json();
  const r = await chatAs(true);
  assert.match(system, /14\/11 às 15:00: Dentista \(Centro\); 20\/11 \(dia todo\): Feriado/);
  assert.doesNotMatch(system, /Velho/);
  assert.match(system, /você controla o player do celular/);
  assert.deepEqual(r.actions, [{ tipo: "musica", ok: true, comando: "tocar", busca: "Coldplay" }]);
  await chatAs(false);
  assert.match(system, /aqui \(navegador\) você não controla o player/);
  const st = await call(store, "/state", { token });
  assert.equal(st.data.agenda.length, 3);
});

test("ofensiva da água na nuvem: continua a do PC", async () => {
  const { waterStreak } = await import("./core.mjs");
  const now = spNow(NOW); // 2026-11-13
  // PC sincronizou hoje: base 5 até ontem
  let agua = { goal_ml: 2000, days: {}, streak: { date: "2026-11-13", base: 5, best: 7 } };
  assert.deepEqual(waterStreak(agua, now), { streak: 5, streak_base: 5, streak_today_done: false, streak_best: 7 });
  agua.days["2026-11-13"] = { total_ml: 2000, logs: [] };
  assert.equal(waterStreak(agua, now).streak, 6);
  // PC sumiu desde 11/11 (base 5 até 10/11); na nuvem bateu a meta em 11 e 12: 5 + 2
  agua = { goal_ml: 2000, days: { "2026-11-11": { total_ml: 2100 }, "2026-11-12": { total_ml: 2000 } }, streak: { date: "2026-11-11", base: 5, best: 5 } };
  assert.equal(waterStreak(agua, now).streak_base, 7);
  // falhou ontem: zera
  agua = { goal_ml: 2000, days: { "2026-11-12": { total_ml: 100 } }, streak: { date: "2026-11-11", base: 5 } };
  assert.equal(waterStreak(agua, now).streak_base, 0);
});

test("agentes na nuvem: rota com lugar salvo, salvar lugar e YouTube", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil: { lugares: { trabalho: "Av. Paulista, 1000" } } } } });
  let answer;
  let system = "";
  const fetchFn = async (_url, init) => {
    system = JSON.parse(init.body).systemInstruction.parts[0].text;
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(answer) }] } }] }));
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const chatMsg = async (message) => (await handle(req("/chat", { method: "POST", token, body: { message } }), { store, env, fetchFn, nowDate: NOW })).json();

  answer = { resposta: "Abrindo a rota, senhor.", acoes: [{ tipo: "rota", destino: "o trabalho", modo: "a pé" }] };
  let r = await chatMsg("quero ir pro trabalho a pé");
  assert.match(system, /Lugares salvos \(para rotas\): trabalho = Av\. Paulista, 1000/);
  assert.deepEqual(r.actions[0], { tipo: "abrir_url", ok: true, url: "https://www.google.com/maps/dir/?api=1&destination=Av.%20Paulista%2C%201000&travelmode=walking", agente: "rotas", rotulo: "trabalho" });

  answer = { resposta: "Guardado.", acoes: [{ tipo: "lugar_salvar", nome: "a academia", endereco: "Rua Augusta 500" }] };
  await chatMsg("minha academia fica na Rua Augusta 500");
  answer = { resposta: "Indo.", acoes: [{ tipo: "rota", destino: "academia" }] };
  r = await chatMsg("me leva pra academia");
  assert.match(r.actions[0].url, /destination=Rua%20Augusta%20500&travelmode=driving/);
  const ops = (await call(store, "/sync", { headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE } })).data.ops;
  assert.deepEqual(ops.filter((o) => o.op === "place_set").map((o) => [o.nome, o.endereco]), [["academia", "Rua Augusta 500"]]);

  answer = { resposta: "Pesquisando.", acoes: [{ tipo: "youtube", busca: "receita de pão" }] };
  r = await chatMsg("pesquisa receita de pão no youtube");
  assert.equal(r.actions[0].url, "https://www.youtube.com/results?search_query=receita%20de%20p%C3%A3o");
});

test("o que é isso? pela câmera, na nuvem (foto validada; nada guardado)", async () => {
  const store = memStore();
  const token = await login(store);
  const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4]).toString("base64");
  let sent;
  const fetchFn = async (_url, init) => {
    sent = JSON.parse(init.body);
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: "É uma jabuticabeira, senhor." }] } }] }));
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const ask = (image) => handle(req("/vision", { method: "POST", token, body: { image, question: "que planta é essa?" } }), { store, env, fetchFn, nowDate: NOW });
  const r = await ask(`data:image/jpeg;base64,${jpeg}`);
  assert.equal(r.status, 200);
  assert.equal((await r.json()).text, "É uma jabuticabeira, senhor.");
  assert.equal(sent.contents[0].parts[0].inlineData.mimeType, "image/jpeg");
  assert.match(sent.contents[0].parts[1].text, /que planta é essa/);
  assert.equal((await ask(Buffer.from("<html>").toString("base64"))).status, 400);
  assert.deepEqual([...store.data.keys()].filter((k) => /foto|vision|image/.test(k)), []);
});

test("central de agentes: lugar salvo pela nuvem aparece no estado junto com os do PC", async () => {
  const store = memStore();
  const token = await login(store);
  await store.set("perfil", { lugares: { casa: "Rua A, 1" } });
  const r = await call(store, "/change", { method: "POST", token, body: { op: "place_set", nome: "Trabalho", endereco: "Av. Paulista, 1000" } });
  assert.equal(r.status, 200);
  const { data } = await call(store, "/state", { token });
  assert.equal(data.lugares.casa, "Rua A, 1");
  assert.equal(Object.values(data.lugares).includes("Av. Paulista, 1000"), true);
});

test("câmera na nuvem: diagnóstico do item em JSON vira janela; texto puro continua só fala", async () => {
  const { parseVision } = await import("./core.mjs");
  const r = parseVision('```json\n{"fala":"É um alicate.","item":"Alicate","categoria":"Ferramenta","confianca":"baixa","detalhes":[{"rotulo":"Tipo","valor":"Universal"}],"dicas":["Guarde seco"],"alertas":["Não use em fios ligados"]}\n```');
  assert.equal(r.text, "É um alicate.");
  assert.equal(r.diagnostico.item, "Alicate");
  assert.equal(r.diagnostico.confianca, "baixa");
  assert.deepEqual(r.diagnostico.alertas, ["Não use em fios ligados"]);
  assert.deepEqual(parseVision("É um copo."), { text: "É um copo.", diagnostico: null });
});

test("holograma na nuvem: monta a apresentação e recusa resposta quebrada", async () => {
  const store = memStore();
  const token = await login(store);
  let reply = JSON.stringify({ tipo: "apresentacao", titulo: "A Lua", wiki: "Lua", cenas: [
    { icone: "🌕", titulo: "Vizinha", fala: "Senhor, a Lua se afasta de nós todo ano.", pontos: ["3,8 cm por ano"], numero: { valor: "384.400", unidade: "km", rotulo: "distância" } },
    { icone: "🌊", titulo: "Marés", fala: "Ela puxa os oceanos e cria as marés.", pontos: [], numero: null },
  ] });
  let sent;
  const fetchFn = async (_url, init) => {
    sent = JSON.parse(init.body);
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: reply }] } }] }));
  };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const ask = (query) => handle(req("/holo", { method: "POST", token, body: { query } }), { store, env, fetchFn, nowDate: NOW });
  const r = await ask("me explica a lua");
  const data = await r.json();
  assert.equal(r.status, 200);
  assert.equal(data.cenas.length, 2);
  assert.equal(data.cenas[0].numero.valor, 384400); // "384.400" (jeito brasileiro) = 384 mil
  assert.match(sent.systemInstruction.parts[0].text, /APRESENTAÇÃO/);
  reply = "não sei";
  assert.equal((await ask("me explica a lua")).status, 502);
  assert.equal((await ask("")).status, 400);
});

test("foto da galeria na nuvem: ler e agir só com confirmação; contato só no PC", async () => {
  const store = memStore();
  const token = await login(store);
  const jpeg = Buffer.from([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 4]).toString("base64");
  const reply = JSON.stringify({ tipo: "receita", fala: "Receita de bolo.", acoes: [{ tipo: "compras", itens: ["Cenoura", "Ovos"] }, { tipo: "apagar", itens: ["x"] }] });
  const fetchFn = async () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: reply }] } }] }));
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const r = await handle(req("/photo", { method: "POST", token, body: { image: `data:image/jpeg;base64,${jpeg}`, mode: "ler" } }), { store, env, fetchFn, nowDate: NOW });
  const data = await r.json();
  assert.deepEqual(data.leitura.acoes.map((a) => a.tipo), ["compras"]);
  assert.equal((await call(store, "/state", { token })).data.compras.length, 0); // nada sem CONFIRMAR
  const ok = await call(store, "/photo/apply", { method: "POST", token, body: { acao: data.leitura.acoes[0] } });
  assert.equal(ok.status, 200);
  assert.equal((await call(store, "/state", { token })).data.compras.length, 2);
  assert.equal((await call(store, "/photo/apply", { method: "POST", token, body: { acao: { tipo: "contato", nome: "Ana", telefone: "11988887777" } } })).status, 400);
  assert.deepEqual([...store.data.keys()].filter((k) => /foto|photo|image/.test(k)), []); // a foto não fica guardada
});

test("agentes na nuvem: mercado adiciona, ações grandes esperam confirmação, finanças pede o PC", async () => {
  const store = memStore();
  const token = await login(store);
  let reply = { resposta: "Coloquei na lista.", acoes: [{ tipo: "compras_add", itens: ["Carvão", "Picanha"] }, { tipo: "tarefa", texto: "x" }] };
  let sent;
  const fetchFn = async (_u, init) => { sent = JSON.parse(init.body); return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(reply) }] } }] })); };
  const env = { ...ENV, GEMINI_API_KEY: "g" };
  const talk = (agent, message) => handle(req("/agent-chat", { method: "POST", token, body: { agent, message } }), { store, env, fetchFn, nowDate: NOW });
  const r = await (await talk("@mercado", "lista do churrasco")).json();
  assert.deepEqual(r.done, ["✓ 2 item(ns) na lista de compras"]);
  assert.equal((await call(store, "/state", { token })).data.tarefas.length, 0); // ação de outra área ignorada
  reply = { resposta: "Posso limpar?", acoes: [{ tipo: "compras_limpar_comprados" }] };
  const r2 = await (await talk("mercado", "limpa os comprados")).json();
  assert.equal(r2.pending[0].tipo, "compras_limpar_comprados");
  assert.match(sent.systemInstruction.parts[0].text, /Carvão/); // vê a lista
  assert.equal(sent.contents.length, 3); // lembra a conversa (2 anteriores + a nova)
  assert.equal((await talk("financas", "quanto gastei?")).status, 503);
  const hist = await call(store, "/agent-chat/history?agent=mercado", { token });
  assert.equal(hist.data.messages.length, 4);
});

test("finanças fora de casa: só o resumo na nuvem; anotações vão para o PC", async () => {
  const store = memStore();
  const token = await login(store);
  await receiveSnapshot(store, { ack: 0, snapshot: { financas: { total_devido: 7300.5, parcelas_mes: 1340, a_pagar_mes: 890, atrasados: 0,
    proximos: [{ tipo: "divida", nome: "Carro", valor: 890, data: "2026-11-20", atrasada: false }], dividas: ["Carro"], contas: ["Luz"], cartoes: ["Nubank"],
    saldo_detalhado_secreto: "não deveria ir" } } }, spNow(NOW));
  const resumo = await call(store, "/finance", { token });
  assert.equal(resumo.data.total_devido, 7300.5);
  assert.equal(resumo.data.saldo_detalhado_secreto, undefined); // só os campos do resumo
  let sent;
  const reply = { resposta: "Anotado, senhor.", acoes: [{ tipo: "divida_pagar", nome: "Carro" }, { tipo: "divida_add", nome: "X", saldo: 10 }] };
  const fetchFn = async (_u, init) => { sent = JSON.parse(init.body); return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: JSON.stringify(reply) }] } }] })); };
  const r = await (await handle(req("/agent-chat", { method: "POST", token, body: { agent: "financas", message: "paguei a parcela do carro" } }), { store, env: { ...ENV, GEMINI_API_KEY: "g" }, fetchFn, nowDate: NOW })).json();
  assert.equal(r.done.length, 1); // divida_add (cadastrar) não roda fora de casa
  assert.match(r.done[0], /vai para o PC/);
  assert.match(sent.systemInstruction.parts[0].text, /R\$ 7\.300,50/);
  const ops = (await store.get("estado")).ops.items.map(({ uid, ...o }) => o);
  assert.deepEqual(ops.at(-1), { op: "fin_action", acao: { tipo: "divida_pagar", nome: "Carro", valor: null }, id: ops.at(-1).id, at: ops.at(-1).at });
});

test("V7.13 nuvem: animações das cenas do holograma", async () => {
  const { cleanVisual, parseHolo, holoPrompt } = await import("./core.mjs");
  assert.deepEqual(cleanVisual({ tipo: "ciencia", modelo: "atomo" }), { tipo: "ciencia", modelo: "atomo" });
  assert.equal(cleanVisual({ tipo: "ciencia", modelo: "dragao" }), null);
  assert.equal(cleanVisual({ tipo: "grafico", dados: [{ rotulo: "a", valor: 1 }] }), null);
  assert.equal(cleanVisual({ tipo: "grafico", dados: [{ rotulo: "a", valor: "1,5" }, { rotulo: "b", valor: 2 }] }).dados[0].valor, 1.5);
  assert.deepEqual(cleanVisual({ tipo: "mapa", lugares: [{ nome: "Rio", lat: -22.9, lon: -43.2 }, { nome: "x", lat: 300, lon: 0 }], rota: true }), { tipo: "mapa", lugares: [{ nome: "Rio", lat: -22.9, lon: -43.2 }], rota: false });
  const h = parseHolo(JSON.stringify({ tipo: "apresentacao", titulo: "T", cenas: [{ fala: "a", visual: { tipo: "linha_do_tempo", marcos: [{ data: "1", texto: "x" }, { data: "2", texto: "y" }] }, foto: "Lua" }, { fala: "b" }] }), "apresentacao");
  assert.equal(h.cenas[0].visual.marcos.length, 2);
  assert.equal(h.cenas[0].foto, "Lua");
  assert.equal(h.cenas[1].visual, null);
  assert.match(holoPrompt("a lua", "apresentacao"), /linha_do_tempo/);
});

test("V7.14 nuvem: quiz, salvos e cartão rápido", async () => {
  const { parseQuiz, parseCard, holoSavedApply, receiveSnapshot } = await import("./core.mjs");
  const q = parseQuiz(JSON.stringify({ perguntas: [{ pergunta: "?", opcoes: ["a", "b", "c", "d"], certa: 3 }, { pergunta: "x", opcoes: ["a"], certa: 0 }] }));
  assert.equal(q.length, 1);
  assert.equal(q[0].certa, 3);
  assert.equal(parseCard('{"tipo":"placar","time1":"A","gols1":"2","time2":"B","gols2":0}').gols1, 2);
  assert.equal(parseCard('{"tipo":null}'), null);
  let list = holoSavedApply([], { op: "holo_save", item: "a1", data: { titulo: "Lua", tipo: "apresentacao", cenas: [] }, query: "lua" });
  list = holoSavedApply(list, { op: "holo_save", item: "a2", data: { titulo: "Lua", tipo: "apresentacao", cenas: [] } });
  assert.equal(list.length, 1); // mesmo título não duplica
  assert.equal(holoSavedApply(list, { op: "holo_delete", item: "a2" }).length, 0);
  // a foto do PC chega e as operações ainda não aplicadas continuam valendo
  const m = new Map();
  const store = { get: async (k) => m.get(k), set: async (k, v) => m.set(k, v) };
  m.set("ops", { seq: 1, items: [{ op: "holo_delete", item: "p2", id: 1, at: "x" }] });
  await receiveSnapshot(store, { ack: 0, snapshot: { holo_salvos: [{ id: "p1", titulo: "Marte", tipo: "apresentacao", data: { titulo: "Marte" } }, { id: "p2", titulo: "Lua", tipo: "apresentacao", data: { titulo: "Lua" } }] } });
  assert.deepEqual((await store.get("holo_salvos")).map((i) => i.titulo), ["Marte"]); // a exclusão feita fora de casa continua valendo
});

test("V8.0 nuvem: Modo Desk (resumo e hábito marcado fora de casa)", async () => {
  const { receiveSnapshot } = await import("./core.mjs");
  const m = new Map();
  const store = { get: async (k) => m.get(k), set: async (k, v) => m.set(k, v) };
  await receiveSnapshot(store, { ack: 0, snapshot: { desk: { avatar: { corpo: "#ff0000", olhos: "javascript:alert(1)" }, cor: "#a3e635", habitos: [{ id: "h1", nome: "Treinar", hoje: false, sequencia: 2, semana: [true, true] }] } } });
  const d = await store.get("desk_resumo");
  assert.equal(d.avatar.corpo, "#ff0000");
  assert.equal(d.avatar.olhos, "#22d3ee"); // cor inválida não passa
  assert.equal(d.habitos[0].sequencia, 2);
});

test("V8.1 nuvem: missões e ofensiva no resumo do Modo Desk", async () => {
  const { receiveSnapshot } = await import("./core.mjs");
  const m = new Map();
  const store = { get: async (k) => m.get(k), set: async (k, v) => m.set(k, v) };
  const missoes = { dia: "2026-11-16", itens: [{ id: "bem_agua", tipo: "bem", texto: "Beba 2 copos de água", meta: 1, progresso: 0, feita: false, xp: 15 }, { id: "uso_olho", tipo: "uso", texto: "<b>x</b>", meta: 1 }],
    ofensiva: { atual: 4, recorde: 9, protetores: 1, feita_hoje: false } };
  await receiveSnapshot(store, { ack: 0, snapshot: { desk: { avatar: { chapeu: "cartola", efeito: "<script>" }, tema: { nome: "Natal", chapeu: "gorro" }, missoes } } });
  const d = await store.get("desk_resumo");
  assert.equal(d.avatar.chapeu, "cartola");
  assert.equal(d.avatar.efeito, "nenhum");
  assert.equal(d.tema.chapeu, "gorro");
  assert.equal(d.missoes.ofensiva.atual, 4);
  assert.equal(d.missoes.feitas, 0);
});

test("V8.12.2: a música do PC chega à central do site (só campos conhecidos, capa só do Spotify)", async () => {
  const store = memStore();
  const token = await login(store);
  await receiveSnapshot(store, { ack: 0, snapshot: { tocando: {
    state: "playing", title: "Yellow", artist: "Coldplay", image: "https://i.scdn.co/image/abc", progress_ms: 1000, duration_ms: 266000,
    at: 1700000000, segredo: "não deveria ir",
  } } }, spNow(NOW));
  const st = (await call(store, "/state", { token })).data;
  assert.equal(st.tocando.title, "Yellow");
  assert.equal(st.tocando.state, "playing");
  assert.equal(st.tocando.segredo, undefined);
  await receiveSnapshot(store, { ack: 0, snapshot: { tocando: { state: "hackeado", image: "https://evil.example/x.png" } } }, spNow(NOW));
  const st2 = (await call(store, "/state", { token })).data;
  assert.equal(st2.tocando.state, "error"); // estado desconhecido não passa
  assert.equal(st2.tocando.image, null); // capa de fora do Spotify não passa
});

// --------------------------------------------------------------------------- V9.6.3 (mobile): sessão e estado dos comandos
const at = (dias) => new Date(NOW.getTime() + dias * 86400 * 1000);

test("sessão: 30 dias sem usar vence; abrir renova", async () => {
  const store = memStore();
  const token = await login(store);
  assert.equal((await call(store, "/state", { token }, { nowDate: at(29) })).status, 200);
  assert.equal((await call(store, "/state", { token }, { nowDate: at(31) })).status, 401);
  const novo = (await call(store, "/session/renew", { method: "POST", token }, { nowDate: at(29) })).data;
  assert.equal(novo.vence, Math.floor(at(59).getTime() / 1000));
  assert.equal((await call(store, "/state", { token: novo.token }, { nowDate: at(50) })).status, 200);
  assert.equal((await call(store, "/session/renew", { method: "POST", token }, { nowDate: at(31) })).status, 401); // vencida não renova
});

test("sair de todos derruba quem já entrou, também a chave antiga; o PIN volta a dar acesso", async () => {
  const store = memStore();
  const a = await login(store);
  const b = await login(store);
  const exp = Math.floor(at(40).getTime() / 1000);
  const { createHmac } = await import("node:crypto");
  const antiga = `${exp}.${createHmac("sha256", ENV.JARVIS_NUVEM_CHAVE).update(`nuvem:${exp}`).digest("base64url")}`;
  assert.equal((await call(store, "/state", { token: antiga })).status, 200);
  assert.equal((await call(store, "/logout-all", { method: "POST", token: a })).status, 200);
  for (const token of [a, b, antiga]) assert.equal((await call(store, "/state", { token })).status, 401);
  const c = await login(store);
  assert.equal((await call(store, "/state", { token: c })).status, 200);
  // pelo PC, só com a chave do PC
  assert.equal((await call(store, "/sync/logout-all", { method: "POST", token: c })).status, 401);
  assert.equal((await call(store, "/sync/logout-all", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE } })).status, 200);
  assert.equal((await call(store, "/state", { token: c })).status, 401);
});

test("comando fora de casa: pendente, executado ou falhou, sem sumir", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "pagar a luz" } });
  await call(store, "/change", { method: "POST", token, body: { op: "water_add", ml: 300 } });
  let ops = (await call(store, "/ops", { token })).data;
  assert.deepEqual(ops.itens.map((i) => [i.texto, i.estado]), [["Água: 300 ml", "pendente"], ["Tarefa: pagar a luz", "pendente"]]);
  assert.equal(ops.pendentes, 2);
  await receiveSnapshot(store, { ack: 2, snapshot: {}, results: [{ id: 1, ok: true }, { id: 2, ok: false, motivo: "Era a água de outro dia" }] }, spNow(NOW));
  ops = (await call(store, "/ops", { token })).data;
  assert.deepEqual(ops.itens.map((i) => i.estado), ["falhou", "executado"]);
  assert.equal(ops.itens[0].motivo, "Era a água de outro dia");
  assert.deepEqual([ops.pendentes, ops.falhas], [0, 1]);
  ops = (await call(store, "/ops/seen", { method: "POST", token })).data;
  assert.equal(ops.falhas, 0);
  assert.equal(ops.itens.length, 2); // vista, mas continua no histórico
  assert.equal((await call(store, "/ops")).status, 401);
});

test("fila cheia vira falha à vista, e comando dado durante a sincronização não se perde", async () => {
  const store = memStore();
  const token = await login(store);
  const itens = Array.from({ length: 500 }, (_, i) => ({ op: "water_add", ml: 100, id: i + 1, at: "2026-11-13 09:00" }));
  await store.set("ops", { seq: 500, items: itens });
  await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "a nova" } });
  let ops = (await call(store, "/ops", { token })).data;
  assert.equal(ops.falhas, 1);
  assert.equal(ops.pendentes, 500);
  // chega um comando entre a leitura da fila e a gravação da foto
  const set = store.set;
  let vez = false;
  store.set = async (k, v) => {
    await set(k, v);
    if (k === "ops_feitas" && !vez) {
      vez = true;
      await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "no meio" } });
    }
  };
  await receiveSnapshot(store, { ack: 501, snapshot: { tarefas: [] }, results: [] }, spNow(NOW));
  ops = (await call(store, "/ops", { token })).data;
  assert.equal(vez, true);
  assert.deepEqual(ops.itens.filter((i) => i.estado === "pendente").map((i) => i.texto), ["Tarefa: no meio"]);
  assert.deepEqual((await loadState(store)).tarefas.map((t) => t.texto), ["No meio"]); // e a tela mostra o mesmo que a fila
});

test("a nuvem não manda no PC: resposta fixa, sem IA", async () => {
  for (const f of ["desliga o pc", "Jarvis, pode bloquear o computador?", "reinicia o notebook agora", "abre o Spotify no PC",
    "tem como dar uma desligada no pc pra mim?", "consegue travar a tela do computador", "coloca o notebook pra dormir", "no pc abre o spotify", "quero que você tranque o meu computador agora", "aumenta o volume do pc por favor", "dá pra reiniciar o pc lá de casa?"]) assert.ok(isPcCommand(f), f);
  for (const f of ["me lembra de desligar o pc", "qual o melhor notebook", "abre o youtube e pesquisa o preço do notebook", "liga a luz",
    "como desligar o pc?", "anota: levar o notebook para arrumar", "qual é a melhor hora para desligar o pc", "o pc está lento hoje", "vou ligar para o técnico do computador amanhã", "liguei para a loja do notebook"]) assert.ok(!isPcCommand(f), f);
  const store = memStore();
  const token = await login(store);
  const r = await call(store, "/chat", { method: "POST", token, body: { message: "desliga o pc" } }, { fetchFn: () => { throw new Error("não pode chamar a IA"); } });
  assert.match(r.data.reply, /ligado direto ao seu PC/);
});

test("todo comando aceito tem um nome para o histórico", () => {
  const src = readFileSync(new URL("./core.mjs", import.meta.url), "utf8");
  const casos = [...src.slice(src.indexOf("export function apply("), src.indexOf("// V6.8: ofensiva")).matchAll(/case "(\w+)"/g)].map((m) => m[1]);
  assert.ok(casos.length > 15);
  for (const op of casos) assert.notEqual(describeOp({ op }), "Mudança nas listas", op);
});

test("V9.6.3 mobile: a nuvem diz o que é importante e manda a agenda para o celular tocar sozinho", async () => {
  const store = memStore();
  const token = await login(store);
  await store.set("lembretes", [{ id: 1, texto: "reunião", data_hora: "2099-01-01 10:00", disparado: false }]);
  const longe = await call(store, "/notifications?since=0", { token });
  assert.deepEqual(longe.data.agenda, []); // só os próximos 7 dias
  const { phoneAgenda } = await import("./core.mjs");
  const now = { date: "2026-12-24", time: "09:00", stamp: "2026-12-24 09:00" };
  const itens = phoneAgenda({ lembretes: [{ texto: "reunião", data_hora: "2026-12-24 10:00" }, { texto: "passou", data_hora: "2026-12-24 08:00" }], alarmes: [{ hora: "07:00", proximo: "2026-12-25 07:00" }] }, now);
  assert.deepEqual(itens.map((i) => i.corpo), ["reunião", "Hora de levantar, senhor."]);
  assert.equal(itens[0].quando, Date.UTC(2026, 11, 24, 13, 0));
  assert.equal(itens[0].ref, refDe("2026-12-24 10:00", "reuniao"));
  assert.doesNotMatch(JSON.stringify(itens.map((i) => i.ref)), /reuni/);
});

/** Como o Netlify: grava só se ninguém gravou no meio. A espera deixa os pedidos se cruzarem. */
function storeConcorrente() {
  const base = memStore();
  const versao = new Map();
  const espera = () => new Promise((r) => setTimeout(r, Math.random() * 3));
  return {
    ...base,
    get: async (k) => { await espera(); return base.get(k); },
    update: async (k, fn) => {
      for (;;) {
        const v = versao.get(k) || 0;
        const novo = fn(await base.get(k));
        await espera();
        if ((versao.get(k) || 0) === v) { versao.set(k, v + 1); await base.set(k, novo); return novo; }
      }
    },
  };
}

test("comandos ao mesmo tempo, com a foto do PC e a hora de um lembrete: fila, listas e agenda ficam iguais", async () => {
  for (let volta = 0; volta < 5; volta += 1) {
    const store = storeConcorrente();
    const token = await login(store);
    const muda = (body) => call(store, "/change", { method: "POST", token, body });
    await muda({ op: "reminder_add", texto: "agora", data_hora: "2026-11-13 09:00" });
    await muda({ op: "reminder_add", texto: "apagar", data_hora: "2026-11-14 10:00" });
    const foto = { tarefas: [{ id: 1, texto: "Do PC", concluida: false }], agua: { goal_ml: 2000, today: { date: "2026-11-13", total_ml: 500, logs: [] } } };
    await Promise.all([
      ...Array.from({ length: 6 }, (_, i) => muda({ op: "task_add", texto: `item ${i}` })),
      ...Array.from({ length: 3 }, (_, i) => muda({ op: "reminder_add", texto: `reunião ${i}`, data_hora: "2026-11-14 11:00" })),
      muda({ op: "reminder_remove", texto: "apagar", data_hora: "2026-11-14 10:00" }),
      muda({ op: "water_add", ml: 250 }),
      receiveSnapshot(store, { ack: 0, snapshot: foto }, spNow(NOW)),
      receiveSnapshot(store, { ack: 0, snapshot: foto }, spNow(NOW)),
      tick(store, spNow(NOW)), tick(store, spNow(NOW)),
    ]);
    const s = await loadState(store);
    assert.equal(s.ops.items.length, 13);
    assert.equal(new Set(s.ops.items.map((o) => o.id)).size, 13);
    assert.deepEqual(s.tarefas.map((t) => t.texto).sort(), ["Do PC", ...Array.from({ length: 6 }, (_, i) => `Item ${i}`)]);
    assert.equal(s.agua.days["2026-11-13"].total_ml, 750);
    const { agenda } = agendaComPrazo(s, spNow(NOW));
    assert.deepEqual(agenda.map((i) => i.corpo).sort(), ["reunião 0", "reunião 1", "reunião 2"]);
    assert.deepEqual(Object.keys(s.removidos), [refDe("2026-11-14 10:00", "apagar")]);
    assert.equal(s.lembretes.find((r) => r.texto === "agora").disparado, true);
    assert.equal((await store.get("avisos")).items.filter((i) => i.kind === "reminder").length, 1);
  }
});

test("gravou e a resposta se perdeu: a segunda volta não aplica de novo", async () => {
  const store = memStore();
  const token = await login(store);
  store.update = async (k, fn) => {
    await store.set(k, fn(await store.get(k)));
    const novo = fn(await store.get(k));
    await store.set(k, novo);
    return novo;
  };
  await call(store, "/change", { method: "POST", token, body: { op: "water_add", ml: 250 } });
  const { data } = await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "uma vez" } });
  const s = await loadState(store);
  assert.equal(s.tarefas.length, 1);
  assert.equal(s.agua.days["2026-11-13"].total_ml, 250);
  assert.equal(s.ops.items.length, 2);
  assert.ok(data);
  assert.equal((await call(store, "/sync", { headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE } })).data.ops[0].uid, undefined);
});

test("a mesma operação tentada duas vezes pelo celular vale uma, também depois de o PC buscar a fila", async () => {
  const store = memStore();
  const token = await login(store);
  const sync = { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE };
  const agua = (chave) => call(store, "/change", { method: "POST", token, body: { op: "water_add", ml: 250, ...(chave ? { chave } : {}) } });
  const total = async () => (await loadState(store)).agua.days["2026-11-13"].total_ml;
  const primeira = await agua("comando-um");
  assert.deepEqual((await agua("comando-um")).data, primeira.data); // a resposta é a mesma
  assert.equal(await total(), 250);
  const fila = (await call(store, "/sync", { headers: sync })).data;
  assert.equal(fila.ops.length, 1);
  assert.doesNotMatch(JSON.stringify(fila), /comando-um/);
  await receiveSnapshot(store, { ack: fila.last_id, snapshot: {} }, spNow(NOW));
  await agua("comando-um");
  assert.deepEqual([await total(), (await loadState(store)).ops.items.length], [250, 0]);
  await agua("comando-dois"); // outro toque é outro copo
  await agua(); await agua(); // app antigo, sem identidade: cada pedido é um
  await agua("x"); // identidade inválida não vale como identidade
  assert.equal(await total(), 1250);
});

test("a mesma tentativa nas outras portas: lugar, tarefas da foto, agente, hábito e conversa", async () => {
  const store = memStore();
  const token = await login(store);
  await store.set("desk_resumo", { habitos: [{ id: "h1", nome: "Ler", hoje: false, sequencia: 2 }] });
  const resposta = JSON.stringify({ resposta: "Feito, senhor.", acoes: [{ tipo: "agua_add", ml: 300 }, { tipo: "agua_add", ml: 200 }] });
  const fetchFn = async () => new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: resposta }] } }] }));
  for (const [i, [rota, corpo]] of [
    ["/change", { op: "place_set", nome: "Academia", endereco: "Rua A, 1" }],
    ["/photo/apply", { acao: { tipo: "tarefas", itens: ["um", "dois"] } }],
    ["/agent-chat/confirm", { agent: "mercado", acao: { tipo: "compras_add", itens: ["café"] } }],
    ["/desk/habit", { item: "h1", feito: true }],
    ["/chat", { message: "marca meio litro de água" }],
  ].entries()) {
    for (let volta = 0; volta < 2; volta += 1) {
      const r = await call(store, rota, { method: "POST", token, body: { ...corpo, chave: `tentativa-${i}` } }, { fetchFn, env: { ...ENV, GEMINI_API_KEY: "g" } });
      assert.equal(r.status, 200, `${rota} ${JSON.stringify(r.data)}`);
    }
  }
  const s = await loadState(store);
  assert.deepEqual(s.ops.items.map((o) => o.op), ["place_set", "task_add", "task_add", "shopping_add", "habit_toggle", "water_add", "water_add"]);
  assert.equal(s.agua.days["2026-11-13"].total_ml, 500);
});

test("foto repetida ou incompleta dá no mesmo: nada em dobro", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/change", { method: "POST", token, body: { op: "task_add", texto: "esperando" } });
  await call(store, "/change", { method: "POST", token, body: { op: "water_add", ml: 250 } });
  for (let i = 0; i < 3; i += 1) await receiveSnapshot(store, { ack: 0, snapshot: { compras: [] } }, spNow(NOW));
  let s = await loadState(store);
  assert.equal(s.tarefas.length, 1);
  assert.equal(s.agua.days["2026-11-13"].total_ml, 250);
  // o PC contou que falhou; o mesmo envio chega de novo sem o resultado
  await receiveSnapshot(store, { ack: 1, snapshot: {}, results: [{ id: 1, ok: false, motivo: "cheia" }] }, spNow(NOW));
  s = await loadState(store);
  await store.set("estado", { ...s, ops: { seq: 2, items: [{ op: "task_add", texto: "esperando", id: 1, at: spNow(NOW).stamp }, ...s.ops.items] } });
  await receiveSnapshot(store, { ack: 1, snapshot: {} }, spNow(NOW));
  const ops = (await call(store, "/ops", { token })).data;
  assert.equal(ops.falhas, 1);
  assert.equal(ops.itens[0].estado, "falhou");
});

test("agenda da nuvem: corte de 30 itens tem prazo, item estragado fica de fora e o texto de saúde não vai", async () => {
  const now = spNow(NOW);
  const muitos = Array.from({ length: 35 }, (_, i) => ({ texto: `item ${i}`, data_hora: `2026-11-14 ${String(10 + Math.floor(i / 6)).padStart(2, "0")}:${i % 6}0` }));
  const r = agendaComPrazo({ lembretes: muitos, alarmes: [] }, now);
  assert.equal(r.agenda.length, 30);
  assert.equal(r.ate, r.agenda.at(-1).quando - 1);
  assert.ok(agendaComPrazo({ lembretes: muitos.slice(0, 3), alarmes: [] }, now).ate > r.ate);
  const store = memStore();
  await receiveSnapshot(store, { snapshot: { alarmes: [{ hora: "07:00" }, null, { id: 2, hora: "08:00", proximo: "2026-11-14 08:00", rotulo: "remédio" }].filter(Boolean), lembretes: [{ texto: "sem data" }, { texto: "Tomar o remédio", data_hora: "2026-11-13 09:00", disparado: false }] } }, now);
  const fired = await tick(store, now);
  assert.equal(fired.filter((f) => f.kind === "reminder").length, 1);
  const token = await login(store);
  const n = (await call(store, "/notifications?since=0", { token })).data;
  assert.equal(n.agenda.length, 1);
  assert.doesNotMatch(JSON.stringify([n, await store.get("avisos")]), /rem[eé]dio/i);
});

test("texto sensível: os mesmos casos do PC", () => {
  const casos = JSON.parse(readFileSync(new URL("../../backend/tests/dados/lembretes_sensiveis.json", import.meta.url), "utf8"));
  for (const c of casos) assert.equal(textoSensivel(c.texto), c.sensivel, c.texto);
});

test("apagado no minuto do disparo ainda vira prova; modo família no PC fecha os avisos por um tempo", async () => {
  const store = memStore();
  const token = await login(store);
  const { stamp } = spNow(NOW);
  await call(store, "/change", { method: "POST", token, body: { op: "reminder_add", texto: "x", data_hora: stamp } });
  await call(store, "/change", { method: "POST", token, body: { op: "reminder_remove", texto: "x", data_hora: stamp } });
  let n = (await call(store, "/notifications?since=0", { token })).data;
  assert.deepEqual(n.removidos, [refDe(stamp, "x")]);
  assert.equal(n.dono, true);
  await receiveSnapshot(store, { snapshot: { familia: true } }, spNow(NOW));
  n = (await call(store, "/notifications?since=0", { token })).data;
  assert.equal(n.dono, false);
  await store.set("casa", { familia: true, em: Date.now() - 7 * 3600_000 });
  assert.equal((await call(store, "/notifications?since=0", { token })).data.dono, true);
});

test("falha que ninguém viu não some, nem com muita coisa nova; \"entendi\" marca só o que estava na tela", async () => {
  const store = memStore();
  const token = await login(store);
  const velha = { id: 1, at: "2026-01-01 10:00", em: "2026-01-01 10:00", texto: "antiga", estado: "falhou" };
  await store.set("ops_feitas", [velha, ...Array.from({ length: 250 }, (_, i) => ({ id: 10 + i, at: "x", em: "2026-11-13 08:00", texto: "t", estado: "falhou" }))]);
  await store.set("ops", { seq: 900, items: [{ op: "task_add", texto: "a", id: 900, at: "y" }] });
  await receiveSnapshot(store, { ack: 900, snapshot: {}, results: [{ id: 900, ok: true }] }, spNow(NOW));
  const r = await call(store, "/ops", { token });
  assert.equal(r.data.falhas, 251);
  assert.equal(r.data.itens.length, 50); // por partes
  assert.equal(r.data.total, 200);
  assert.ok((await store.get("ops_feitas")).length <= 201); // guarda 200 e conta o resto
  const tudo = (await call(store, "/ops?limite=300", { token })).data.itens;
  const antigas = tudo.find((i) => i.id === "antigas");
  assert.match(antigas.texto, /Mais 52 comandos antigos/);
  const visto = await call(store, "/ops/seen", { method: "POST", token, body: { vistas: [`antigas|${antigas.at}`] } });
  assert.equal(visto.data.falhas, 199);
});

test("a nuvem prova o que foi apagado antes da hora, e o mesmo disparo entra uma vez na fila", async () => {
  const store = memStore();
  const token = await login(store);
  await call(store, "/change", { method: "POST", token, body: { op: "reminder_add", texto: "Consulta", data_hora: "2026-11-14 10:00" } });
  await call(store, "/change", { method: "POST", token, body: { op: "reminder_remove", texto: "Consulta", data_hora: "2026-11-14 10:00" } });
  const r = await call(store, "/notifications?since=0", { token });
  assert.deepEqual(r.data.removidos, [refDe("2026-11-14 10:00", "consulta")]);
  assert.deepEqual(r.data.tipos, ["lembrete", "alarme"]);
  await store.set("estado", { ...(await loadState(store)), lembretes: [{ id: 1, texto: "agora", data_hora: "2026-11-13 09:00", disparado: false }] });
  await Promise.all([tick(store, spNow(NOW)), tick(store, spNow(NOW))]);
  assert.equal((await store.get("avisos")).items.filter((i) => i.ref === refDe("2026-11-13 09:00", "agora")).length, 1);
});

test("a identidade do lembrete é a mesma que o PC calcula", () => {
  const casos = JSON.parse(readFileSync(new URL("../../backend/tests/dados/refs_agenda.json", import.meta.url), "utf8"));
  for (const c of casos) assert.equal(refDe(c.quando, c.texto), c.ref, c.texto);
});

test("V9.6.3 (mobile): a tela Hoje recebe a conta dos avisos e o lembrete que tocou com o PC desligado", async () => {
  const store = memStore();
  const token = await login(store);
  await receiveSnapshot(store, { snapshot: {
    atencao: { n: 2, titulo: "entregas", texto: "segredo" }, perfil: { nome: "Teste" },
    lembretes: [{ id: 1, texto: "Pão", data_hora: "2026-11-13 09:00", disparado: false }, { id: 2, texto: "Velho", data_hora: "2026-11-01 09:00", disparado: true }],
  } }, spNow(NOW));
  const st = (await call(store, "/state", { token })).data;
  assert.deepEqual(st.atencao, { n: 2, titulo: "entregas", em: spNow(NOW).stamp });
  assert.deepEqual(st.vencidos, []); // o PC está ligado: ele também tocou
  assert.equal(st.lembretes.length, 0);
  const perfil = await store.get("perfil");
  await store.set("perfil", { ...perfil, atualizado_em: "2026-11-13 08:00" }); // sem sinal desde antes da hora
  const fora = (await call(store, "/state", { token })).data.vencidos;
  assert.deepEqual(fora.map((r) => r.texto), ["Pão"]); // "Velho" tocou no PC
  assert.equal(fora[0].aviso.id, (await store.get("avisos")).items.at(-1).id);
});

test("V9.6.3 (mobile): PC que não leu os avisos não zera a conta na nuvem", async () => {
  const store = memStore();
  const now = spNow(NOW);
  await receiveSnapshot(store, { snapshot: { atencao: { n: 3, titulo: "entregas" } } }, { ...now, stamp: "2026-11-13 08:00" });
  for (const atencao of [null, {}, undefined, { n: null }, { n: "x", titulo: "a" }]) await receiveSnapshot(store, { snapshot: { atencao } }, now);
  assert.deepEqual(await store.get("atencao"), { n: 3, titulo: "entregas", em: "2026-11-13 08:00" });
  await receiveSnapshot(store, { snapshot: { atencao: { n: 0, titulo: "" } } }, now);
  assert.equal((await store.get("atencao")).n, 0); // zero de verdade vale
});

test("V9.6.3 (mobile): vencidos: só o que tocou na nuvem, já passou, e os 10 mais novos", async () => {
  const store = memStore();
  const token = await login(store);
  const { stamp, date } = spNow(NOW);
  const l = (texto, data_hora, x = {}) => ({ id: texto, texto, data_hora, disparado: true, na_nuvem: true, ...x });
  // o mais novo está no começo da lista: o corte antes de ordenar o jogava fora
  const muitos = Array.from({ length: 12 }, (_, i) => l(`v${i}`, `${date} 00:${String(40 - i).padStart(2, "0")}`));
  await store.set("estado", { ...(await loadState(store)), lembretes: [...muitos, l("futuro", "2027-01-01 10:00"), l("no PC", `${date} 00:50`, { na_nuvem: false }), l("antigo", "2026-11-01 10:00")] });
  const v = (await call(store, "/state", { token })).data.vencidos.map((r) => r.texto);
  assert.ok(stamp > `${date} 00:40`);
  assert.deepEqual(v, muitos.slice(0, 10).map((r) => r.texto));
});

test("V9.6.5: até quando o PC leu a agenda passa pela nuvem, e valor estranho vira null", async () => {
  const store = memStore();
  const token = await login(store);
  const manda = (agenda_cobre) => call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil: { agenda: [], agenda_cobre } } } });
  const le = async () => (await call(store, "/state", { token })).data.agenda_cobre;
  await manda({ em: "2026-12-25T08:00", ate: "2026-12-31", outro: "x" });
  assert.deepEqual(await le(), { em: "2026-12-25T08:00", ate: "2026-12-31", so: "" });
  await manda({ em: "<b>", ate: "2026-12-31" });
  assert.equal(await le(), null);
});

test("V9.6.5: dia que não existe não passa pela nuvem, e o fim do compromisso passa conferido", async () => {
  const store = memStore();
  const token = await login(store);
  const manda = async (perfil) => {
    await call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil } } });
    return (await call(store, "/state", { token })).data;
  };
  for (const ruim of [{ ate: "2026-99-99" }, { ate: "2026-02-30" }, { em: "2026-12-25T27:00" }, { em: "2026-13-01T08:00" }]) {
    assert.equal((await manda({ agenda: [], agenda_cobre: { em: "2026-12-25T08:00", ate: "2026-12-31", ...ruim } })).agenda_cobre, null);
  }
  const { agenda, agenda_cobre } = await manda({ agenda_cobre: { em: "2026-12-25T08:00", ate: "2026-12-31", so: "google" }, agenda: [
    { titulo: "Viagem", inicio: "2026-12-28", ate: "2026-12-30", fim: "" }, { titulo: "Festa", inicio: "2026-12-26T22:00:00", ate: "2026-12-27", fim: "02:00" },
    { titulo: "Ao contrário", inicio: "2026-12-28", ate: "2026-12-01", fim: "x" }, { titulo: "Não existe", inicio: "2026-99-99" }] });
  assert.equal(agenda_cobre.so, "google");
  assert.deepEqual(agenda.map((e) => [e.titulo, e.ate, e.fim]), [["Viagem", "2026-12-30", ""], ["Festa", "2026-12-27", "02:00"], ["Ao contrário", undefined, undefined]]);
  assert.match(agendaText(agenda, { date: "2026-12-29" }), /28\/12 \(dia todo\) até 30\/12: Viagem/);
});

test("V9.6.7: sinal do PC em minutos, com a versão, e a IA não afirma que ele está desligado", async () => {
  const store = memStore();
  const token = await login(store);
  assert.equal((await call(store, "/pc")).status, 401);
  assert.deepEqual((await call(store, "/pc", { token })).data, { idade_min: null, versao: "" });
  const manda = (versao) => call(store, "/sync", { method: "POST", headers: { "X-Jarvis-Nuvem": ENV.JARVIS_NUVEM_CHAVE }, body: { ack: 0, snapshot: { perfil: { nome: "P", versao } } } });
  await manda("9.6.7<b>");
  assert.equal((await call(store, "/pc", { token })).data.versao, "");
  await manda("9.6.7");
  const depois = async (min) => (await call(store, "/pc", { token }, { nowDate: new Date(NOW.getTime() + min * 60_000) })).data;
  assert.deepEqual(await depois(0), { idade_min: 0, versao: "9.6.7" });
  assert.deepEqual(await depois(12), { idade_min: 12, versao: "9.6.7" });

  let system = "";
  const fetchFn = async (_url, init) => {
    system = JSON.parse(init.body).systemInstruction.parts[0].text;
    return new Response(JSON.stringify({ candidates: [{ content: { parts: [{ text: '{"resposta":"Certo, senhor.","acoes":[]}' }] } }] }), { status: 200 });
  };
  const env = { ...ENV, GEMINI_API_KEY: "k" };
  const falar = (min) => call(store, "/chat", { method: "POST", token, body: { message: "me conta uma curiosidade sobre abelhas" } }, { env, fetchFn, nowDate: new Date(NOW.getTime() + min * 60_000) });
  await falar(1);
  assert.match(system, /PC: ligado \(último sinal às 09:38\)/);
  assert.doesNotMatch(system, /está desligado ou longe/);
  await falar(30);
  assert.match(system, /PC: sem contato desde 2026-11-13 09:38/);
});
