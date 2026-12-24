// Demo da central (só dev, ver hud-demo.html): abre a tela principal sem backend, com respostas de mentira.
// ?offline=1 mostra a tela de "PC desligado"; ?new=1 finge que é a 1ª vez neste navegador.
const q = new URLSearchParams(window.location.search);
const offline = q.get("offline") === "1";
if (q.get("phone") === "1") window.__JARVIS_DEMO_PHONE__ = true; // mostra a barra do celular
// ?app=1: finge ser o app Android (user agent e uma ponte JarvisApp de mentira, com digital)
if (q.get("app") === "1") {
  window.__JARVIS_DEMO_PHONE__ = true;
  const ua = navigator.userAgent + " JarvisApp/6.0.0";
  Object.defineProperty(navigator, "userAgent", { get: () => ua });
  let bio = false;
  window.JarvisApp = {
    version: () => "6.0.0",
    notificationsEnabled: () => true,
    setNotifications: () => {},
    canUseBiometric: () => true,
    hasBiometric: () => bio,
    saveDeviceSecret: () => { bio = true; window.dispatchEvent(new CustomEvent("jarvis-app-biometric", { detail: { action: "saved", message: "Digital ativada. Na próxima vez, é só encostar o dedo." } })); },
    biometricUnlock: () => window.dispatchEvent(new CustomEvent("jarvis-app-biometric", { detail: { action: "unlock", secret: "demo" } })),
    forgetBiometric: () => { bio = false; },
  };
}

try {
  if (q.get("new") === "1") localStorage.removeItem("jarvis.lastLogin");
  else localStorage.setItem("jarvis.lastLogin", String(Date.now() - 60_000));
  localStorage.setItem("jarvis.onboarding.done", "1");
} catch {
  /* sem armazenamento */
}

// V9.6.3: ?mic=desligado|espera|ouvindo|pausado|erro
const MIC = { estado: q.get("mic") || "espera", motivo: { pausado: "durante o jogo", erro: "outro aplicativo está usando o microfone" }[q.get("mic")] || "",
  acao: q.get("mic") === "erro" ? "Feche o outro aplicativo." : "", espera_ligada: q.get("mic") !== "desligado", peso: 0.1, pesado: false, microfone: "", neste_pc: true };
const DATA = {
  "/api/voice/mic": MIC,
  "/api/voice/wake/test": { ativo: q.get("teste") === "1", passo: q.get("teste") === "1" ? 2 : null, total: 5, sugestao: "alta", resultados: [
    { frase: "Jarvis", nome: true, ouvi: true, conf: 0.93 }, { frase: "Jarvis", nome: true, ouvi: false, conf: null }, { frase: "já basta", nome: false, ouvi: false, conf: null }] },
  "/api/profile": { name: "Patrick", has_photo: true, access: { state: "unlocked", effective: "unlocked", enforced: true } },
  "/api/auth/token": { token: "demo" },
  "/api/auth/pin/status": { has_pin: true },
  "/api/prefs": { ai_name: "J.A.R.V.I.S.", active_widgets: ["status", "about"], silent_mode: true, mic_mode: q.get("mic") === "desligado" ? "botao" : "palavra" },
  "/api/access": { state: "unlocked", effective: "unlocked", enforced: true },
  "/api/tasks": { tasks: [] },
  // V9.6.3: tela Hoje (?visita=1 = o que uma visita vê)
  "/api/hoje": q.get("visita") === "1" ? { acesso: "familia", modo: null, atalhos: [{ rotulo: "Lista da casa", pedir: "o que tem na lista da casa?" }], cartoes: [
    { id: "casa", icone: "⌂", titulo: "Casa", valor: "3 na lista", detalhe: "pizza · sábado", linhas: [], pedir: "o que tem na lista da casa?", urgente: false },
    { id: "clima", icone: "☁", titulo: "Clima", valor: "24°", detalhe: "nublado · 18° a 27°", linhas: [], pedir: "como está o clima?", urgente: false },
  ] } : { acesso: "aberto", modo: null, atalhos: [{ rotulo: "Resumo agora", pedir: "resumo" }, { rotulo: "Timer de 5 min", pedir: "timer de 5 minutos" }, { rotulo: "Tocar música", pedir: "tocar spotify" }], cartoes: [
    { id: "pendencia", icone: "!", titulo: "Pendência", valor: "Conta de luz", detalhe: "vence hoje · e mais 1", linhas: ["Conta de luz: vence hoje", "Internet: vence em 2 dias"], pedir: "quais contas vencem essa semana?", urgente: true },
    { id: "compromisso", icone: "◷", titulo: "Próximo compromisso", valor: "Dentista", detalhe: "hoje, às 16:30", linhas: [], pedir: "minha agenda", urgente: false },
    { id: "lembretes", icone: "⏰", titulo: "Lembretes de hoje", valor: "Ligar para a mãe", detalhe: "às 21:00", linhas: ["21:00 · Ligar para a mãe"], pedir: "quais são meus lembretes?", urgente: false },
    { id: "clima", icone: "☁", titulo: "Clima", valor: "24°", detalhe: "nublado · 18° a 27°", linhas: [], pedir: "como está o clima?", urgente: false },
  ] },
  "/api/datasources": { resumo: "2 fontes precisam de atenção: E-mail, Backup.", sources: [ // V9.6.3
    {"id": "email", "nome": "E-mail", "grupo": "Seus dados", "estado": "fora", "detalhe": "o acesso foi recusado", "acao": "Confira a conexão desse serviço nas Configurações.", "conferido": new Date().toISOString(), "conectar": "", "uso": "Remetente e assunto dos e-mails novos, para separar o que pede ação.", "impacto": "Sem ele eu não aviso de e-mail importante, e o bom dia fica sem e-mails."},
    {"id": "backup", "nome": "Backup", "grupo": "Seus dados", "estado": "atencao", "detalhe": "o último tem 4 dias", "acao": "Diga: faz um backup agora.", "conferido": new Date().toISOString(), "conectar": "", "uso": "Uma cópia dos meus dados neste PC. Senhas e fotos de rosto ficam de fora.", "impacto": "Sem ele, um defeito no disco pode levar listas e memórias."},
    {"id": "internet", "nome": "Internet", "grupo": "Base", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "A ligação do PC com todas as fontes de fora.", "impacto": "Sem ela só funciona o que é daqui: lembretes, timers, arquivos e o controle do PC."},
    {"id": "ia", "nome": "Inteligência artificial", "grupo": "Base", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "O texto do seu pedido, para montar a resposta. Pedido pessoal só vai para o Claude.", "impacto": "Sem ela eu só atendo os comandos prontos: não converso nem pesquiso."},
    {"id": "voz", "nome": "Voz", "grupo": "Base", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "O texto da minha resposta, para virar fala.", "impacto": "Sem ela eu uso a voz reserva do Windows, mais robótica."},
    {"id": "agenda", "nome": "Google Agenda", "grupo": "Seus dados", "estado": "desligada", "detalhe": "não conectada", "acao": "", "conferido": "", "conectar": "agenda", "uso": "Título, dia e hora dos seus compromissos.", "impacto": "Sem ela eu não aviso de compromissos, e o bom dia fica sem agenda."},
    {"id": "spotify", "nome": "Spotify", "grupo": "Seus dados", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "O que está tocando e as suas playlists.", "impacto": "Sem ele eu não toco nem controlo a música."},
    {"id": "nuvem", "nome": "Modo nuvem", "grupo": "Seus dados", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "Uma cópia do que o celular mostra com o PC desligado. Memória privada não vai.", "impacto": "Sem ela o celular mostra dados antigos quando o PC está desligado."},
    {"id": "clima", "nome": "Clima", "grupo": "Mundo", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "Só o nome da sua cidade, para buscar a previsão.", "impacto": "Sem ele não há previsão nem aviso de chuva."},
    {"id": "noticias", "nome": "Notícias", "grupo": "Mundo", "estado": "ok", "detalhe": "respondendo", "acao": "", "conferido": new Date().toISOString(), "conectar": "", "uso": "Os temas que o senhor escolheu, para buscar manchetes.", "impacto": "Sem elas o bom dia fica sem notícias."},
    {"id": "cotacoes", "nome": "Cotações", "grupo": "Mundo", "estado": "nao_sei", "detalhe": "ainda não usei desde que liguei", "acao": "", "conferido": "", "conectar": "", "uso": "Nada seu: só busco dólar, euro e bitcoin.", "impacto": "Sem elas a tela Financeiro mostra valores de referência."}] },
  "/api/perfil": {"categorias": [{"id": "gosto", "rotulo": "Gostos", "icone": "⭐"}, {"id": "rotina", "rotulo": "Rotina", "icone": "⏰"}], "tipos": [{"id": "fato", "rotulo": "Fato"}], 
    "grupos": [{"id": "gosto", "rotulo": "Gostos", "icone": "⭐", "fatos": [{"id": "1", "texto": "Prefere café sem açúcar", "categoria": "gosto", "tipo": "fato", "origem": {"como": "dito", "frase": "Prefere café sem açúcar", "data": "2026-12-10T10:00:00"}, "confianca": 0.9, "confirmado_em": "2026-12-12", "validade": {"tipo": "permanente"}, "privada": false, "vencida": false}, {"id": "2", "texto": "Vai ao cinema no sábado", "categoria": "gosto", "tipo": "fato", "origem": {"como": "dito", "frase": "Vai ao cinema no sábado", "data": "2026-12-10T10:00:00"}, "confianca": 0.9, "confirmado_em": "", "validade": {"tipo": "ate", "data": "2026-12-19"}, "privada": false, "vencida": true}]}, {"id": "rotina", "rotulo": "Rotina", "icone": "⏰", "fatos": [{"id": "3", "texto": "Faz exame de sangue em janeiro", "categoria": "rotina", "tipo": "fato", "origem": {"como": "dito", "frase": "Faz exame de sangue em janeiro", "data": "2026-12-10T10:00:00"}, "confianca": 0.9, "confirmado_em": "", "validade": {"tipo": "permanente"}, "privada": true, "vencida": false}]}], "total": 3, "bloqueios": [], "pendencias": [], "sugestoes": {"ligado": true, "nunca": [], "por_hora": 1}},
  "/api/notifications": { items: [] },
  "/api/health": { status: "ok" },
  "/api/camera/ask": { text: "É uma caneca azul, senhor." }, // V6.8.2
  // V6.7.2: bolinha de atualização no ⟳ ATUALIZAR
  "/api/system/update/status": { available: true, count: 1, current: "6.7.1", latest: "6.7.2", notes: ["JARVIS 6.7.2: bolinha de atualização"] },
  // V6.5.15: tela de espera (Área Limpa)
  "/api/weather": { place: "São Paulo", temperature: 21, description: "parcialmente nublado", maximum: 26, minimum: 17, rain_probability: 100, icon: "⛅",
    week: [["Hoje", 26, 17, "⛅"], ["Amanhã", 25, 18, "🌧"], ["Sáb 14", 27, 18, "⛅"], ["Dom 15", 28, 16, "🌦"], ["Seg 16", 26, 19, "☀"], ["Ter 17", 28, 18, "☀"]]
      .map(([label, max, min, icon]) => ({ label, max, min, icon, rain: 40 })) },
  // V9.4.5: ?longo=1 = títulos longos (para conferir que o menu PRÓXIMOS não estoura)
  // V9.5.6: 💡 BLOCO DE IDEIAS
  "/api/ideas": { ideas: [
    { id: 2, titulo: "Aquecimento Orbes", texto: "Roteiro das lives da semana 1 e convidados.", projeto: true, atualizado: 1764000000 },
    { id: 3, titulo: "Canal no YouTube", texto: "Série sobre o JARVIS: como montei meu assistente.", projeto: true, atualizado: 1763990000 },
    { id: 1, titulo: "App de receitas", texto: "Reconhecer ingredientes pela câmera e sugerir receitas.", projeto: false, atualizado: 1763900000 },
  ], google: { configured: true, connected: true, tasks: false } },
  "/api/agenda/next": { items: q.get("longo") === "1" ? [
    { label: "Hoje", title: "Discord - Aquecimento Orbes: Semana 1", kind: "agenda" },
    { label: "Hoje 18:00", title: "Jogo do Palmeiras: Chapecoense x Palmeiras (Brasileirão)", kind: "agenda" },
    { label: "Hoje 19:00", title: "Entrar no Discord pelo Opera (Aquecimento Orbes) e revisar a pauta da semana", kind: "agenda" },
  ] : [
    { label: "Hoje 21:00", title: "Ligar para a mãe", kind: "lembrete" },
    { label: "Amanhã 09:30", title: "Reunião de planejamento", kind: "agenda" },
  ] },
  // V8.12.2: tela de atualização (a demo sem ?upd=0 atualiza ao abrir e fica nela)
  "/api/system/update": { status: "restarting", changed: true, before: "b9bc3ee", after: "3c39a40", boot_id: "demo",
    versao_nova: "8.12.2", destaques: ["🔓 Atualizar sem pedir o rosto de novo", "🎵 Spotify na central também pelo site", "✨ Tela de atualização melhor"] },
  "/api/system/update/progress": { etapa: "interface", detalhe: "Baixando a interface pronta…", versao_nova: "8.12.2" },
  "/api/integrations/spotify/track": { state: "idle" }, // V8.12: o cartão do Spotify fica mesmo sem música
  "/api/system": { cpu_percent: 23, ram_percent: 74, disk_free_gb: 412.6, processes: 231 }, // V8.11.1: telemetria do centro
  "/api/water": { total_ml: 1250, goal_ml: 2500, percentage: 50 },
  "/api/lock/status": { devices: 2, phones: 1, next_alarm: "amanhã às 07:00" },
  "/api/briefing/news-themes": { items: [
    { title: "Tecnologia", query: "tecnologia", count: 1 },
    { title: "Marvel", query: "Marvel", count: 3 },
    { title: "Política", query: "política Brasil", count: 1 },
  ] },
  "/api/news/search": { items: [
    { title: "Marvel confirma data do próximo filme dos Vingadores - Omelete", source: "Omelete", link: "#", published: new Date(Date.now() - 25 * 60000).toISOString() },
    { title: "Nova série da Marvel ganha trailer com cenas inéditas - G1", source: "G1", link: "#", published: new Date(Date.now() - 3 * 3600000).toISOString() },
    { title: "Bilheteria: filme do Quarteto Fantástico passa de US$ 500 milhões", source: "Terra", link: "#", published: new Date(Date.now() - 26 * 3600000).toISOString() },
  ] },
  "/api/shopping": { items: [
    { id: 1, texto: "Leite", comprado: false }, { id: 2, texto: "Pão", comprado: false }, { id: 3, texto: "Café", comprado: true },
  ] },
  // V8.14: holograma pesquisado (com fontes) para ver a tela sem IA
  "/api/holo": { tipo: "apresentacao", titulo: "Buracos negros", wiki: "", pesquisado: true,
    fontes: [{ titulo: "NASA — Black Holes", url: "https://science.nasa.gov/universe/black-holes/" },
      { titulo: "ESO — Event Horizon Telescope", url: "https://www.eso.org/public/brazil/news/eso1907/" }],
    cenas: [
      { icone: "🌌", titulo: "Onde a luz não escapa", fala: "Senhor, um buraco negro é uma região onde a gravidade é tão forte que nem a luz consegue sair.", pontos: ["Gravidade extrema", "Horizonte de eventos", "Nada volta"], numero: null, visual: null, foto: "" },
      { icone: "📸", titulo: "A primeira foto", fala: "Em 2019, o telescópio Event Horizon mostrou a primeira imagem de um buraco negro, na galáxia M87.", pontos: ["M87*", "55 milhões de anos-luz"], numero: { valor: 6.5, unidade: "bilhões de sóis", rotulo: "massa do M87*" }, visual: null, foto: "" },
      { icone: "⏳", titulo: "Eles evaporam", fala: "Stephen Hawking previu que eles perdem massa devagar, pela radiação que leva o seu nome.", pontos: ["Radiação Hawking"], numero: null, visual: null, foto: "" },
    ] },
  // V8.12.5: XP e missões do dia na central
  "/api/desk/xp": { nivel: 2, xp: 234, no_nivel: 134, para_subir: 200, pct: 67 },
  "/api/desk/missions": { dia: "2026-11-23", feitas: 1, total: 3, novos: [], cloud: false,
    itens: [
      { id: "m1", tipo: "uso", texto: "Pergunte o clima ao JARVIS", xp: 15, meta: 1, progresso: 1, feita: true },
      { id: "m2", tipo: "bem", texto: "Beba 2 copos d'água antes do almoço", xp: 20, meta: 1, progresso: 0, feita: false },
      { id: "m3", tipo: "sobre", texto: "Qual é a sua comida favorita?", xp: 25, meta: 1, progresso: 0, feita: false },
    ],
    semana: { id: "w1", tipo: "semana", texto: "Converse com o JARVIS em 5 dias da semana", xp: 100, meta: 5, progresso: 2, feita: false },
    ofensiva: { atual: 3, recorde: 7, protetores: 1, max_protetores: 2, feita_hoje: true } },
  // V9.0: paleta Ctrl+K (habilidades e memória)
  "/api/skills": { items: [
    { name: "workspace_layout", title: "organizar janelas", module: "skills.workspace", enabled: true, examples: ["organiza as janelas lado a lado"] },
    { name: "copiados", title: "usar os copiados", module: "skills.copiados", enabled: true, examples: ["o que eu copiei?", "copia de novo o último link"] },
    { name: "tempo_de_tela", title: "tempo de tela", module: "skills.tempo_de_tela", enabled: true, examples: ["quanto tempo eu fiquei no PC hoje?"] },
    { name: "ler_texto_da_tela", title: "ler o texto da tela", module: "skills.ocr_tela", enabled: true, examples: ["copia o texto da tela"] },
    { name: "sessao_navegador", title: "usar as sessões do navegador", module: "skills.navegador", enabled: true, examples: ["abre a sessão trabalho"] },
  ] },
  "/api/search/local": { items: [
    { kind: "conversa", label: "Conversa", title: "viagem", snippet: "Você: a [viagem] para Maceió é dia 12 …", at: "2026-11-18T09:12:00" },
    { kind: "copiado", label: "Copiado", title: "Hotel Ponta Verde, Rua das Acácias, 123", snippet: "Hotel Ponta Verde, Rua das Acácias…", at: "20/11/2026 14:02" },
  ] },
  "/api/countdowns": { items: [
    { id: 1, title: "Viagem a Maceió", target: new Date(Date.now() + (3 * 86400 + 4 * 3600 + 125) * 1000).toISOString().slice(0, 19), all_day: false },
  ] },
};
// V9.6.2: na demo do mercado, sem a tela de atualização por cima do palco
if (q.get("mercado") === "1") {
  DATA["/api/system/update/status"] = { available: false, count: 0 };
  DATA["/api/security/claim"] = { status: "local" }; // celular da demo: sem a tela de aprovar aparelho
}

// V9.1: ?music=1 = Spotify conectado e tocando (janela de vidro do Spotify)
if (q.get("music") === "1") {
  DATA["/api/integrations/spotify/status"] = { configured: true, connected: true };
  DATA["/api/integrations/spotify/track"] = { state: "playing", title: "Weightless", artist: "Marconi Union",
    image: "/brand/avatar-512.png", progress_ms: 95000, duration_ms: 480000 };
  DATA["/api/integrations/spotify/volume"] = { percent: 45, saved: 45, live: true };
}

// V9.3: ?sec=1 = relatório de segurança com novidades (abre sozinho ao entrar). A "foto" é um desenho de exemplo.
const DEMO_FACE = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAA0JCgsKCA0LCgsODg0PEyAVExISEyccHhcgLikxMC4pLSwzOko+MzZGNywtQFdBRkxOUlNSMj5aYVpQYEpRUk//2wBDAQ4ODhMREyYVFSZPNS01T09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT09PT0//wAARCADwAUADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDi6KKKskKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACikZgo5qBpCaTdhpE5YDqaYZR2qGkqeYdiUzegpPNNR0UrsdiTzTSiY9xUVFF2FicSjvTg6nvVainzCsW6Krq7CpkcN9apO4mh1FFFMQUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUjHAzS02QZU0DIGYseabRRWRYUUUUAFFFFABRRRQAUUUUAFKCQcikooAtI25c0tMiGFp9aIhhRRRTEFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAQyR9xUVW61dM0dL2Jnk49KznZK5cbt2OforeuvDcyZMJ3Cs2XTLuIndE3FSpJlOLRToqRoZVGSjD8KZtb0NMQlFLtb0NOWKRvuox/CgBlFWotPupcbYm59q0bXw7cSHMvyik5JDUWzEqSOMk5PSt++0KO1tfMQksOtY9VC0tRSTjoA4ooorQzCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigBQMkCu00uIRWSAdxXHQf65PrXc24xAmPSsK70SN6K3JKQqp6gGlormOghe1gcYaNcfSov7OtP+eK/lVuindisip/Z1p/zxX8qkS0t4xhYlH4VPRRdhZDVRVGFUCnUUUhkN3GJLZ1PpXDyrslZfQ13rfdP0riNQGLyTHrXRQe6MKy2ZWoooroOcKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAJITiZCfWu4tyDAhHpXCA4INdlpEwlskx2GKwrrS5vReti9RRRXMdAUUUUAFFFFABRRRQAjnCEn0rh78g3khHrXY3soitXY+lcTI26Rm9TXRQW7MKz2Qyiiiug5wooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAK3PD13skMLHg9Kw6khkaKVXU8g1Mo8ysVGXK7ne0VS029S6gHI3AcirtcTVnY7E76hRRRSGFFFFABRRVe8uktYSzEA9qaVxN2MrxDd7YxAp5PWubqe7uGuZ2kY9TUFdkI8qsck5czuFFFFWQFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFSCPIpxi5bCbS3I6Kk8ujy6r2chc6JLS6ktZQ6H6iursdShukHzAN3Fch5dOj3xtuRiDUTw7kXCsond0VzFrrE8QCv8AMKtf29/sVg8LU7G6xEO5u0Vhf29/sVBca1NIMRjbSWFqdgeIh3Nq8vobVCXYZ9K5S/vpLuUkn5ewqOVpJm3SOSaj8ut4YdxMZ11IjoqTy6PLrT2cjPnRHRUnl1HSlFx3GmnsFFFFSMKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAqdfuioKnX7orajuzOpsLRRRXQZBRRRQAUUUUAFFFFABRRRQAUUUUAB6VAetTnpUB61hW6GtMSiiisDQKKKKACiiigAooooAKKKKACiiigAoqz5a+lHlr6VHOiuVlairPlr6UeWvpRzoOVlairPlr6UeWvpRzoOVlairPlr6UeWvpRzoOVlairPlr6UeWvpRzoOVlairPlr6UeWvpRzoOVlap1+6Kd5a+lJjFdFCV2zKqrIKKKK6TEKKKKACiiigAooooAKKKKACiiigAPSoD1qel8tfSueu7WNqSuVqKs+WvpR5a+lc3OjXlZWoqz5a+lHlr6Uc6DlZWoqz5a+lHlr6Uc6DlZWoqz5a+lHlr6Uc6DlZWoqz5a+lHlr6Uc6DlZWoqz5a+lHlr6Uc6DlY6iiisywooooAKKKKACiiigAooooAKKKKACmnrTqaetdOG3ZjW2QlFFFdhzhRRRQAUUUUAFFFFABRRRQAUUUUAFPplPrlxPQ3o9QooorkNwooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACmnrTqaetdOG3ZjW2QlFFFdhzhRRRQAUUUUAFFFFABRRRQAUUUUAFPplPrlxPQ3o9QooorkNwooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACmnrTqaetdOG3ZjW2QlFFFdhzhRRRQAUUUUAFFFFABRRRQAUUUUAFPplPrlxPQ3o9QooorkNwooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACmnrTqaetdOG3ZjW2QlFFFdhzhRRRQAUUUUAFFFFABRRRQAUUUUAFPplPrlxPQ3o9QooorkNwooooAKKKKACiiigAooooAKKKKAP/Z";
DATA["/api/security/report"] = q.get("sec") === "1" ? {
  unseen: 3, speech: "",
  guard: { camera: true, usb: true, optimize: true, has_face: true },
  events: [
    { id: "e1", kind: "intruso", label: "Pessoa não reconhecida", new: true, at: new Date(Date.now() - 42 * 60000).toISOString(),
      text: "Uma pessoa que não reconheço apareceu na frente do PC às 14:07, com a central bloqueada.", photo_b64: DEMO_FACE },
    { id: "e2", kind: "usb", label: "Pendrive", new: true, at: new Date(Date.now() - 38 * 60000).toISOString(),
      text: "Pendrive ou HD externo ligado no PC às 14:11: E:\\ (29 GB)." },
    { id: "e3", kind: "otimizacao", label: "Otimização", new: true, at: new Date(Date.now() - 3 * 3600000).toISOString(),
      text: "Na otimização do dia encontrei 2,3 GB de arquivos temporários e 11 programas abrindo junto com o Windows.",
      scan: { at: "11:02", speech: "", findings: [], fixes: ["temp"], top: [], temp_bytes: 2.3 * 1024 ** 3, startup: 11 } },
    { id: "e4", kind: "ausente", label: "Bloqueio: o senhor saiu", new: false, at: new Date(Date.now() - 26 * 3600000).toISOString(),
      text: "O senhor saiu da frente do PC: bloqueei a central às 12:40." },
  ],
} : { unseen: 0, events: [], guard: {} };

// V9.4: ?fan=1 Modo Torcedor em dia de jogo (a faixa HOJE É DIA DE JOGO na grade); ?ram=90 memória alta
if (q.get("fan") === "1") {
  DATA["/api/prefs"] = { ...DATA["/api/prefs"], fan_mode_enabled: true, fan_team: "palmeiras" };
  DATA["/api/fan/match"] = { match: { id: "demo", opponent: "Chapecoense", competition: "Brasileirão", venue: "Arena Condá", home_away: "away",
    date: new Date(Date.now() + 10 * 3600000).toISOString(), time_known: true, status: "scheduled", is_match_day: true, countdown: "Em 10h 35min",
    score: { home: 0, away: 0 }, sources: ["espn", "google_news"] }, team: { name: "Palmeiras" }, upcoming: [] };
}
if (q.get("ram")) DATA["/api/system"] = { ...DATA["/api/system"], ram_percent: Number(q.get("ram")) };

// ?upd=0: sem atualização pendente (com ela, a atualização ao abrir roda e a demo para no bloqueio)
if (q.get("upd") === "0") DATA["/api/system/update/status"] = { available: false, count: 0 };

const realFetch = window.fetch.bind(window);
window.fetch = async (input, init) => {
  const url = typeof input === "string" ? input : input.url;
  const u = new URL(url, window.location.href);
  if (!u.pathname.startsWith("/api/") || u.origin === window.location.origin) return realFetch(input, init);
  if (offline) throw new TypeError("Failed to fetch");
  const body = DATA[u.pathname] ?? {};
  return new window.Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
};

class DemoSocket {
  constructor() {
    this.readyState = 0;
    setTimeout(() => {
      if (offline) {
        this.readyState = 3;
        this.onclose?.();
        return;
      }
      this.readyState = 1;
      this.onopen?.();
      // Aparelhos conectados e uma resposta de exemplo (para ver o 🔊 e a lista no painel)
      const send = (ev) => this.onmessage?.({ data: JSON.stringify(ev) });
      setTimeout(() => send({ type: "devices", items: [
        { kind: "pc", name: "Este PC", ip: "127.0.0.1", since: 1 },
        { kind: "app", name: "Celular · SM-A546E", ip: "192.168.1.58", since: 2 },
      ] }), 300);
      setTimeout(() => send({ type: "response", text: "Em Maragogi, 27 graus e sol. Vale levar protetor solar hoje.", cards: [] }), 900);
      // V9.5.6: ?lembrete=1 = um lembrete vence (aviso ⏰ LEMBRETE com ADIAR e OK)
      if (q.get("lembrete") === "1") {
        setTimeout(() => send({ type: "reminder_due", id: 7, texto: "Ligar para a mãe", hora: "14:30", atrasado: false }), 3500);
      }
      // V9.5.5: ?resposta=1 = resposta nova SEM voz (a transcrição abre o tempo de ler)
      if (q.get("resposta") === "1") {
        setTimeout(() => send({ type: "response", text: "Nos próximos dias: amanhã, Entrar no Discord pelo Opera (Aquecimento Orbes) às 19:00; em 3 dias, Missa igreja às 08:00; em 3 dias, Jogo do Palmeiras: Palmeiras x Estudiantes (Final Libertadores) às 17:00.", cards: [] }), 4000);
      }
      // V9.4.5: ?fala=1 mostra a transcrição ao vivo: ele fala por 5 s e a janela fecha sozinha depois
      if (q.get("fala") === "1") {
        setTimeout(() => send({ type: "state", state: "speaking" }), 1500);
        setTimeout(() => send({ type: "response", text: "Bom dia, senhor. Hoje faz 24 graus em São Paulo, com chance de chuva à tarde. Sua primeira reunião é às 10h.", cards: [] }), 1600);
        setTimeout(() => send({ type: "state", state: "idle" }), 6500);
      }
      // V9.6.2: ?mercado=1 = panorama do mercado falado item por item (palco em volta do orbe).
      // ?passo=N congela no item N (-1 = abertura "Panorama"), para capturas.
      if (q.get("mercado") === "1") {
        import("./marketDemo.js").then(({ MARKET_DEMO }) => {
          const { event, says } = MARKET_DEMO;
          const freeze = q.get("passo");
          setTimeout(() => send({ type: "state", state: "speaking" }), 600);
          setTimeout(() => send(event), 700);
          const steps = event.has_intro ? [-1, ...event.items.map((_, i) => i)] : event.items.map((_, i) => i);
          steps.forEach((index, n) => {
            if (freeze != null && n > steps.indexOf(Number(freeze))) return;
            setTimeout(() => {
              send({ type: "market_stage", phase: "step", id: event.id, index });
              send({ type: "response", text: says[n], cards: [] });
            }, 900 + n * 4200);
          });
          if (freeze == null) {
            setTimeout(() => send({ type: "market_stage", phase: "end", id: event.id }), 900 + steps.length * 4200);
            setTimeout(() => send({ type: "state", state: "idle" }), 1000 + steps.length * 4200);
          }
        });
      }
      // V9.6.2: ?consulta=fato|lista|tabela|pessoa|texto = cartão de consulta (o formato muda com a resposta)
      if (q.get("consulta")) {
        import("./consultaDemo.js").then(({ CONSULTA_DEMO }) => {
          const ex = CONSULTA_DEMO[q.get("consulta")] || CONSULTA_DEMO.texto;
          setTimeout(() => send({ type: "response", text: ex.text, cards: [{ type: "deep_search", data: ex.data }] }), 1500);
        });
      }
      // V8.13: ?stream=1 mostra uma resposta chegando em pedaços (streaming), parada no meio
      if (q.get("stream") === "1") {
        const full = "Back in Black saiu em 1980 e virou a trilha do Homem de Ferro em 2008, senhor. O riff de abertura";
        setTimeout(() => send({ type: "state", state: "processing" }), 1200);
        full.split(" ").forEach((_, i, words) => setTimeout(() => send({ type: "response_stream", seq: i + 1, text: words.slice(0, i + 1).join(" ") }), 1400 + i * 60));
      }
    }, 200);
  }
  send(data) {
    if (data === "ping") setTimeout(() => this.onmessage?.({ data: "pong" }), 50);
  }
  close() {
    this.readyState = 3;
    this.onclose?.();
  }
}
window.WebSocket = DemoSocket;

await import("../main.jsx");
