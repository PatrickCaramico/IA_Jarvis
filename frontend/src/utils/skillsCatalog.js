// V8.11: catálogo das Skills (habilidades plug-and-play) na Central de Agentes — partes puras, testadas.
// O backend (GET /api/skills) devolve cada skill com o módulo de onde veio (skills.workspace, skills.deep_brief…);
// aqui elas viram grupos com nome e ícone. Skill nova de um módulo desconhecido entra num grupo com o nome dele.

export const GROUPS = {
  briefing_controle: { label: "Briefing", icon: "☰", order: 1.15 }, // V9.6.8
  cartoes_segunda_tela: { label: "Segunda tela", icon: "🗂", order: 1.2 }, // V9.6.8
  ilha_tela: { label: "Ilha", icon: "▭", order: 1.1 }, // V9.6.8
  workspace: { label: "Janelas e monitores", icon: "🪟", order: 1 },
  recuperacao: { label: "Recuperação", icon: "🔁", order: 2.2 }, // V9.6.3
  festas: { label: "Festas", icon: "🎄", order: 2.05 }, // V9.6.4
  conectar_celular: { label: "Conectar o celular", icon: "📱", order: 2.07 }, // V9.6.5
  modo_leve: { label: "Modo leve", icon: "🪶", order: 2.1 }, // V9.6.3
  system_guard: { label: "O PC", icon: "🛡️", order: 2 },
  context_autopilot: { label: "Agenda e reuniões", icon: "📅", order: 3 },
  agenda_escreve: { label: "Marcar na agenda", icon: "🗓", order: 4 }, // V9.6.2: "marca dentista quinta às 15h"
  deep_brief: { label: "Dossiês", icon: "🔎", order: 4 },
  clipboard_ai: { label: "Área de transferência", icon: "📋", order: 5 },
  dia_a_dia: { label: "Dia a dia", icon: "☀️", order: 6 },
  datas: { label: "Datas", icon: "🗓️", order: 7 }, // V8.13
  rotinas_sugeridas: { label: "Rotinas sugeridas", icon: "🧭", order: 4.6 }, // V9.6.3
  autodiagnostico: { label: "Autodiagnóstico", icon: "🩹", order: 7.6 }, // V9.6.3
  saude_do_jarvis: { label: "Saúde do JARVIS", icon: "🩺", order: 7.5 }, // V9.6.2
  sorteio: { label: "Sorteios", icon: "🎲", order: 8 }, // V8.13
  musica_de_entrada: { label: "Música de entrada", icon: "🎸", order: 9 }, // V8.13
  memoria_busca: { label: "Memória", icon: "🧠", order: 10 }, // V9.0
  copiados: { label: "Copiados", icon: "📋", order: 11 }, // V9.0
  tempo_de_tela: { label: "Tempo de tela", icon: "⏱", order: 12 }, // V9.0
  ocr_tela: { label: "Texto da tela", icon: "🔤", order: 13 }, // V9.0
  navegador: { label: "Navegador", icon: "🌐", order: 14 }, // V9.0
  auto_analise: { label: "Auto-análise", icon: "⚡", order: 3 }, // V9.2
  seguranca: { label: "Segurança", icon: "🛡️", order: 2 }, // V9.3
  tela_de_bloqueio: { label: "Tela de bloqueio", icon: "🔒", order: 15 }, // V9.4
  analisar_imagem: { label: "Imagens", icon: "🖼", order: 16 }, // V9.4
  modo_gravar: { label: "Modo gravar", icon: "⏺", order: 17 }, // V9.4
  atualizar: { label: "Atualizar", icon: "⟳", order: 18 }, // V9.5.4
  ideias: { label: "Bloco de ideias", icon: "💡", order: 19 }, // V9.5.6
  onde_guardei: { label: "Onde guardei", icon: "📦", order: 20 }, // V9.6
  me_avisa: { label: "Me avisa quando", icon: "🔔", order: 21 }, // V9.6
  modo_fa: { label: "Modo Fã", icon: "🎬", order: 22 }, // V9.6.2
  modo_gamer: { label: "Modo Gamer", icon: "🎮", order: 22 }, // V9.6.3
  mensagem_whatsapp: { label: "WhatsApp", icon: "💬", order: 23 }, // V9.6.2
  manda_celular: { label: "Manda pro celular", icon: "📲", order: 22 }, // V9.6
  intencao: { label: "Intenção vira lembrete", icon: "💬", order: 23 }, // V9.6.1
  projeto: { label: "Guarda meu trabalho", icon: "🗂", order: 24 }, // V9.6.1
  escalacao: { label: "Modo Torcedor", icon: "⚽", order: 25 }, // V9.6.2
  missoes: { label: "Missões", icon: "🎯", order: 28 }, // V9.6.2
  panorama_mercado: { label: "Mercado financeiro", icon: "📈", order: 26 }, // V9.6.2
  spotify_playlist: { label: "Playlist do Spotify", icon: "🎵", order: 27 }, // V9.6.2
  tela_jarvis: { label: "Tela do JARVIS", icon: "🖥️", order: 29 }, // V9.6.2
  perfil: { label: "O que eu sei de você", icon: "🧠", order: 30 }, // V9.6.2: perfil vivo
  memoria_proativa: { label: "Memória proativa", icon: "💭", order: 31 }, // V9.6.2
  inicializacao: { label: "Inicialização", icon: "🚀", order: 70 },
  microfone: { label: "Microfone", icon: "🎙", order: 65 },
  caixa_de_entrada: { label: "Caixa de entrada", icon: "✉", order: 4.4 }, // V9.6.3
  familia: { label: "Família", icon: "🏠", order: 5.5 }, // V9.6.3: o que é da casa e o que é só de cada um
  voz_natural: { label: "Voz", icon: "🗣", order: 64 }, // V9.6.3: falar baixo, responder curto, corrigir, música do PC
  leitor_pdf: { label: "Leitor de PDF", icon: "📄", order: 66 }, // V9.6.2
  youtube: { label: "YouTube", icon: "▶️", order: 67 }, // V9.6.2: abre o vídeo/canal direto
  youtube_controle: { label: "Controle do vídeo", icon: "⏯", order: 68 }, // V9.6.2: pausar, pular, tela cheia pela voz
  timer_controle: { label: "Timer", icon: "⏱", order: 22 }, // V9.6.2: pausar, continuar, contagem falada
  rotinas: { label: "Rotinas", icon: "🔁", order: 23 }, // V9.6.2: criar, agendar e apagar rotinas por voz
  briefing_ajuste: { label: "Briefing", icon: "☀", order: 24 }, // V9.6.3: curto ou completo
  o_que_perdi: { label: "O que eu perdi", icon: "🕒", order: 24 }, // V9.6.2: resumo da volta ao PC
  saindo_chegando: { label: "Saindo e chegando", icon: "🚪", order: 32 }, // V9.6.2: tô saindo / cheguei
  contas: { label: "Contas sem susto", icon: "🧾", order: 33 }, // V9.6.3: vencimentos, "paguei" e parcelas
  aniversarios: { label: "Aniversários", icon: "🎂", order: 34 }, // V9.6.3: avisos e mensagem de parabéns
  entregas: { label: "Entregas", icon: "📦", order: 35 }, // V9.6.3: código dos Correios e rastreio oficial
  despensa: { label: "Despensa", icon: "🥫", order: 36 }, // V9.6.3: validade, "acabou" e o que cozinhar
  cozinha: { label: "Cozinha", icon: "🍳", order: 37 }, // V9.6.3: medidas por ingrediente e receita guiada
  remedios: { label: "Remédios e pausas", icon: "💊", order: 38 }, // V9.6.3: "já tomei" e pausas de tela
  assinaturas: { label: "Assinaturas", icon: "🔁", order: 39 }, // V9.6.3: total por mês, aumento e aviso de renovação
  calendario: { label: "Calendário", icon: "▦", order: 24.5 }, // V9.6.5
  datas_marcadas: { label: "Datas especiais", icon: "⭐", order: 34 }, // V9.6.5
  sono: { label: "Sono", icon: "🌙", order: 40 }, // V9.6.3: horário-alvo, lembrete e registro ao acordar
  diario_saude: { label: "Check-in e diário de saúde", icon: "♡", order: 40.5 }, // V9.6.3 (Baymax)
  foco: { label: "Modo Foco", icon: "🎯", order: 41 }, // V9.6.3: guardião da atenção
  hud: { label: "HUD do segundo monitor", icon: "🖥", order: 41.5 }, // V9.6.3
  estudio: { label: "Estúdio do canal", icon: "🎬", order: 42 }, // V9.6.3: modo estúdio, ideias de vídeo e títulos
  companheiro: { label: "Companheiro de jogo", icon: "🎮", order: 42.5 }, // V9.6.3: sessão, marcadores, cortes e títulos
  roteador_ia: { label: "Roteador de IA", icon: "🧭", order: 42.8 }, // V9.6.3
  treinador_ingles: { label: "Inglês em 2 minutos", icon: "🇺🇸", order: 42.7 }, // V9.6.3
  guardiao_dados: { label: "Guardião dos dados", icon: "🛟", order: 43 }, // V9.6.3: backup automático e disco
  historico: { label: "Histórico de ações", icon: "🕘", order: 44 }, // V9.6.3: o que fiz, por quê e desfazer
  memoria_controle: { label: "Memória com fonte", icon: "🧠", order: 45 }, // V9.6.3: de onde sei, corrigir, validade
  central_de_atencao: { label: "Central de atenção", icon: "🔔", order: 46 }, // V9.6.3: o que interrompe e o que espera
  segundo_cerebro: { label: "Segundo cérebro", icon: "🧩", order: 47 }, // V9.6.3: notas por assunto, ligadas
  biblioteca_pdf: { label: "Biblioteca de PDFs", icon: "📚", order: 67 }, // V9.6.2
  habilidades: { label: "Central", icon: "⚡", order: 80 },
  abrir_programa: { label: "Segurança", icon: "🔐", order: 90 },
};

export const PERMISSIONS = {
  read: { label: "LEITURA", hint: "só consulta", cls: "is-read" },
  action: { label: "AÇÃO", hint: "mexe no PC, reversível", cls: "is-action" },
  critical: { label: "CRÍTICA", hint: "sempre pede o seu “sim”", cls: "is-critical" },
};

const strip = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export function groupKey(module) {
  const parts = String(module || "").split(".");
  return parts[0] === "skills" && parts[1] ? parts[1] : parts[parts.length - 1] || "outras";
}

export function groupInfo(key) {
  if (GROUPS[key]) return GROUPS[key];
  const label = key.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
  return { label, icon: "⚡", order: 50 };
}

export function matches(item, query) {
  const q = strip(query).trim();
  if (!q) return true;
  const hay = strip([item.title, item.name, item.description, ...(item.examples || [])].join(" "));
  return q.split(/\s+/).every((w) => hay.includes(w));
}

/** Itens do /api/skills -> [{ key, label, icon, items }] na ordem dos grupos, filtrados pela busca. */
export function groupSkills(items, query = "") {
  const groups = new Map();
  for (const item of items || []) {
    if (!matches(item, query)) continue;
    const key = groupKey(item.module);
    if (!groups.has(key)) groups.set(key, { key, ...groupInfo(key), items: [] });
    groups.get(key).items.push(item);
  }
  return [...groups.values()].sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
}

export function titleOf(item) {
  const t = String(item.title || item.name || "").replace(/_/g, " ").replace(/^(o|a)\s+/i, "");
  return t.replace(/^\w/, (c) => c.toUpperCase());
}

/** "12 usos · 1 falha · ~140 ms" (ou "ainda não usada"), e a pausa do disjuntor quando houver. */
export function statsText(item) {
  const parts = [];
  const calls = Number(item.calls || 0);
  if (!calls) parts.push("ainda não usada nesta sessão");
  else {
    parts.push(`${calls} ${calls === 1 ? "uso" : "usos"}`);
    const fails = Number(item.failures || 0);
    if (fails) parts.push(`${fails} ${fails === 1 ? "falha" : "falhas"}`);
    const ms = Number(item.last_ms || 0);
    if (ms) parts.push(ms >= 1000 ? `~${Math.round(ms / 1000)} s` : `~${ms} ms`);
  }
  const paused = Number(item.paused_s || 0);
  if (paused) parts.push(`em pausa por ${Math.max(1, Math.round(paused / 60))} min`);
  return parts.join(" · ");
}

export function summary(items) {
  const list = items || [];
  const on = list.filter((i) => i.enabled).length;
  return `${on} de ${list.length} ligadas`;
}
