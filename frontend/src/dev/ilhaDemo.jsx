// Demo do painel da ilha (só dev, ver ilha-demo.html): o app do Windows aberto na ilha, sem backend.
const q = new URLSearchParams(window.location.search);
const vazio = q.get("vazio") === "1";

// Finge ser o app do Windows (antes de carregar os módulos que leem o user agent)
const ua = `${navigator.userAgent} JarvisDesktop/9.6.1`;
Object.defineProperty(navigator, "userAgent", { get: () => ua });
window.pywebview = { api: { island_mode: () => {}, island_layout: () => {}, island_autohide: () => {}, log: () => {} } };
try {
  localStorage.setItem("jarvis.desk.section", q.get("secao") || "inicio");
} catch {
  /* sem armazenamento */
}

const hoje = new Date();
const hh = (h, m = 0) => `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
const DATA = {
  "/api/desk/island": { estado: "idle", hora: hh(hoje.getHours(), hoje.getMinutes()), cor: "#22d3ee", ilha: { zoom: 0.9 },
    microfone: { estado: q.get("mic") || "espera", motivo: q.get("mic") === "erro" ? "nenhum microfone ligado" : "", acao: "", espera_ligada: q.get("mic") !== "desligado" } },
  "/api/desk": { avatar: undefined, cor: "#22d3ee", ilha: { zoom: 0.9 } },
  "/api/prefs": { ai_name: "J.A.R.V.I.S.", mic_mode: q.get("mic") === "desligado" ? "botao" : "palavra" },
  "/api/profile": { name: "Patrick" },
  "/api/integrations/spotify/track": { state: "playing", title: "Ayo Technology", artist: "50 Cent, Justin Timberlake, Timbaland",
    progress_ms: 84000, duration_ms: 247000 },
  "/api/desk/xp": { nivel: 3, xp: 434, no_nivel: 134, para_subir: 220, pct: 61 },
  "/api/desk/missions": { dia: "2026-12-08", feitas: 1, total: 3, novos: [], cloud: false,
    ofensiva: { atual: 0, recorde: 4, feita_hoje: false },
    itens: [
      { id: "m1", tipo: "uso", texto: "Peça a previsão do tempo", feita: true, xp: 20 },
      { id: "m2", tipo: "bem", texto: "Beba 2 copos de água", feita: false, xp: 15 },
      { id: "m3", tipo: "sobre", texto: "Conte ao JARVIS um gosto seu", feita: false, xp: 25 },
    ] },
  "/api/tasks": { tasks: vazio ? [] : [
    { id: 1, titulo: "Revisar a pauta do Aquecimento Orbes", concluida: false },
    { id: 2, titulo: "Mandar o orçamento do site", concluida: false },
    { id: 3, titulo: "Backup do PC", concluida: true },
  ] },
  "/api/reminders": { reminders: vazio ? [] : [{ id: 7, texto: "Ligar para a mãe", data_hora: "2026-12-08T21:00" }] },
  "/api/desk/habits": { feitos_hoje: 1, total: 3, items: [] },
  "/api/agenda/next": { items: vazio ? [] : [
    { label: "Hoje 19:00", title: "Discord - Aquecimento Orbes: Semana 1", kind: "agenda" },
    { label: "Hoje 21:00", title: "Ligar para a mãe", kind: "lembrete" },
  ] },
  "/api/weather": { place: "São Paulo", temperature: 24, description: "parcialmente nublado", maximum: 27, minimum: 18, rain_probability: 40, code: 2 },
  "/api/system": { cpu_percent: 23, ram_percent: 64, disk_free_gb: 412.6, processes: 231 },
  "/api/system/update/status": { available: q.get("upd") !== "0", count: 3, current: "9.6.1", latest: "9.6.1", notes: [] },
  "/api/system/update": { status: "restarting", boot_id: "demo", changed: true },
  "/api/health": { status: "ok", boot_id: "demo" },
  "/api/chat": { response: "Em São Paulo, 24 graus e parcialmente nublado, senhor." },
};

const realFetch = window.fetch.bind(window);
window.fetch = async (input, init) => {
  const url = typeof input === "string" ? input : input.url;
  const u = new URL(url, window.location.href);
  if (!u.pathname.startsWith("/api/")) return realFetch(input, init);
  if (init?.method === "PATCH" && u.pathname === "/api/prefs") Object.assign(DATA["/api/prefs"], JSON.parse(init.body || "{}"));
  const body = DATA[u.pathname] ?? {};
  return new window.Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
};

Promise.all([import("react"), import("react-dom/client"), import("../components/IslandApp.jsx"), import("../index.css"), import("../brand.css"), import("../v9.css"), import("../glass.css"), import("../feedback.css")]).then(
  ([React, { createRoot }, { default: IslandApp }]) => {
    createRoot(document.getElementById("root")).render(React.createElement(IslandApp));
    setTimeout(() => document.querySelector(".il")?.click(), 600); // abre o painel
  },
);
