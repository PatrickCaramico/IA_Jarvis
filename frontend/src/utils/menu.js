// V9.6.3: MENU POR INTENÇÃO. Antes havia três listas soltas (menu lateral, CONTROLES e Ctrl+K), cada uma com parte das
// funções. Aqui elas viram um menu só, em sete grupos, com busca. Os itens do CONTROLES entram sozinhos: função nova lá
// aparece aqui sem ninguém lembrar (sem grupo definido, cai em Configurações). Puro, testado em tests/menu.test.js.
import { CONTROL_SECTIONS, controlKey } from "./controls.js";
import { score } from "./palette.js";

export const GROUPS = [
  { id: "hoje", label: "Hoje", icon: "◷" },
  { id: "pendencias", label: "Pendências", icon: "!" },
  { id: "memoria", label: "Memória", icon: "◈" },
  { id: "casa", label: "Casa e família", icon: "⌂" },
  { id: "jogo", label: "Jogo e canal", icon: "🎮" },
  { id: "mundo", label: "Mundo", icon: "◉" },
  { id: "config", label: "Configurações", icon: "⚙" },
];

const nav = (id) => ({ type: "nav", id });
const palette = (id) => ({ type: "palette", id });
const send = (text) => ({ type: "send", text });

const OWN = [
  { group: "hoje", icon: "◷", label: "Tela Hoje", sub: "O que importa agora", run: { type: "view", id: "hoje" }, keywords: "inicio principal" },
  { group: "hoje", icon: "▦", label: "Painel completo", sub: "Telemetria, tarefas, clima e conversa", run: { type: "view", id: "completo" }, keywords: "hud antigo colunas centro de controle" },
  { group: "hoje", icon: "✦", label: "Conversa", sub: "Escrever e ver as respostas", run: nav("chat"), keywords: "chat canal digitar" },
  { group: "hoje", icon: "☀", label: "Briefing", sub: "Agenda, e-mail e notícias", run: nav("briefing"), keywords: "bom dia resumo" },
  { group: "hoje", icon: "▦", label: "Calendário", sub: "Mês, semana e dia do Google Agenda", run: nav("calendario"), keywords: "agenda compromissos eventos datas aniversario feriado" },
  { group: "hoje", icon: "♡", label: "Check-in do dia", sub: "Como você está hoje", run: send("abre o check-in"), keywords: "humor bem estar sentindo saude" },
  { group: "hoje", icon: "♡", label: "Relatar uma dor", sub: "Nível e lugar, no corpo", run: send("relatar uma dor"), keywords: "doendo cabeca saude mal estar" },
  { group: "hoje", icon: "💧", label: "Hidratação", sub: "Índice diário de água", run: nav("water"), keywords: "agua beber" },
  { group: "hoje", icon: "🎙", label: "Falar com o JARVIS", sub: "Abre o microfone", run: palette("mic"), keywords: "microfone voz" },
  { group: "pendencias", icon: "🔔", label: "O que você segurou", sub: "Avisos guardados", run: send("o que você segurou para mim?"), keywords: "avisos perdi resumo" },
  { group: "pendencias", icon: "🧾", label: "Contas da semana", sub: "O que vence", run: send("quais contas vencem essa semana?"), keywords: "boleto pagar" },
  { group: "pendencias", icon: "💰", label: "Finanças", sub: "Saldos, gastos e mercado", run: nav("financeiro"), keywords: "financeiro dinheiro cotacao" },
  { group: "memoria", icon: "◈", label: "Memória", sub: "O que eu sei do senhor", run: nav("memoria"), keywords: "fatos esquecer corrigir privada validade" },
  { group: "memoria", icon: "⊞", label: "Fontes de dados", sub: "O que está conectado e respondendo", run: nav("fontes"), keywords: "integracoes agenda email" },
  { group: "memoria", icon: "🧠", label: "O que eu disse que ia fazer", sub: "Planos que o senhor contou", run: send("o que eu falei que ia fazer?"), keywords: "lembrar planos" },
  { group: "memoria", icon: "♡", label: "Diário de saúde", sub: "Ver, corrigir e apagar", run: send("abre meu diário de saúde"), keywords: "dor humor registros consulta" },
  { group: "casa", icon: "👥", label: "Modo Família", sub: "A casa usa sem ver o que é seu", run: send("modo família"), keywords: "visita" },
  { group: "casa", icon: "🎬", label: "Indicação de filme", sub: "Uma sugestão para hoje", run: send("me indica um filme para hoje"), keywords: "lazer cinema assistir" },
  { group: "casa", icon: "📺", label: "Indicação de série", sub: "Uma sugestão para maratonar", run: send("me indica uma série boa"), keywords: "lazer assistir" },
  { group: "casa", icon: "🧺", label: "Lista da casa", sub: "O que falta comprar", run: send("o que tem na lista da casa?"), keywords: "compras mercado" },
  { group: "jogo", icon: "⏺", label: "Modo Estúdio", sub: "Preparar a gravação", run: send("modo estúdio"), keywords: "gravar video canal criador" },
  { group: "jogo", icon: "✂", label: "Marcadores de hoje", sub: "Clipes marcados no jogo", run: send("quais marcadores de hoje?"), keywords: "clipes canal" },
  { group: "mundo", icon: "◉", label: "Olho de Deus", sub: "Mapa ao vivo", run: palette("godseye"), keywords: "mapa mundo satelite voos" },
  { group: "config", icon: "⚙", label: "Configurações", sub: "Voz, IA, áudio e perfil", run: nav("configuracoes"), keywords: "ajustes preferencias tema" },
  { group: "config", icon: "◎", label: "Saúde do PC", sub: "Processador, memória e disco", run: nav("monitoramento"), keywords: "monitoramento sistema cpu" },
  { group: "config", icon: "⬡", label: "Widgets", sub: "Organizar painéis", run: nav("hud"), keywords: "hud janelas" },
  { group: "config", icon: "⚡", label: "Controles", sub: "Modos, som e atalhos num painel só", run: { type: "controls", id: "controls" }, keywords: "centro de controle central painel rapido" },
  { group: "config", icon: "⚡", label: "Habilidades", sub: "Tudo o que eu sei fazer", run: palette("skills"), keywords: "skills o que voce faz" },
  { group: "config", icon: "🛡", label: "Segurança", sub: "Quem tentou entrar", run: palette("security"), keywords: "relatorio intruso camera" },
  { group: "config", icon: "🎙", label: "Microfone", sub: "Espera pelo nome, teste e privacidade", run: palette("microphone"), keywords: "audio entrada dispositivo" },
  { group: "config", icon: "▥", label: "Monitores", sub: "Mandar telas para outro monitor", run: palette("monitors"), keywords: "segunda tela janelas" },
  { group: "config", icon: "📱", label: "Conectar celular", sub: "Passo a passo e QR code", run: palette("qr"), keywords: "rede parear aplicativo" },
  { group: "config", icon: "≡", label: "Logs", sub: "Eventos e auditoria", run: nav("logs"), keywords: "erros registros" },
  { group: "config", icon: "★", label: "Primeiros passos", sub: "Apresentação e tour", run: nav("onboarding"), keywords: "tutorial ajuda" },
];

// Botões do CONTROLES que já têm um item acima (a mesma tela por outro caminho)
export const MESMO = { settings: "nav:configuracoes", logs: "nav:logs", widgets: "nav:hud", "índice de água": "nav:water" };

const GRUPO = {
  resumo: "hoje", "timer de 5 minutos": "hoje", "bebi um copo de água": "hoje", "vou dormir": "hoje", "modo trabalho": "hoje",
  reminder: "pendencias", ideas: "memoria", holo_saved: "memoria",
  "o que tem na lista de compras": "casa", "estou saindo": "casa", "modo cinema": "casa", "modo normal": "casa",
  "tocar spotify": "casa", "pausar spotify": "casa", "próxima no spotify": "casa", "silenciar o som": "casa", "diminuir o volume": "casa",
  "aumentar o volume": "casa", spotify: "casa", audio_pc: "casa", fan: "jogo", modofa: "jogo", gamer: "jogo", news: "mundo", agents: "mundo",
};

// "APP PARA WINDOWS" vira "App para Windows": siglas e nomes ficam como são (antes saía "Modo gamer" e "Restaurar hud")
const NOMES = Object.fromEntries(["JARVIS", "HUD", "PC", "IA", "TV", "PDF", "QR", "Windows", "Spotify", "Gamer", "Fã", "Desk", "Book", "Android", "Wi-Fi"]
  .map((n) => [n.toLowerCase(), n]));
export const title = (s) => (s !== s.toUpperCase() ? s : s.toLowerCase().split(" ").map((w, i) => NOMES[w] || (i ? w : w.charAt(0).toUpperCase() + w.slice(1))).join(" "));

// V9.6.3 (mobile): o servidor recusa isto fora do PC (modules/so_no_pc.py); no celular o menu nem mostra
export const ABAS_SO_NO_PC = ["camera", "microfone", "bloqueio", "perfil", "checkin", "automacao", "gamer", "atalhos"]; // abas das Configurações
export const SO_NO_PC = new Set(["nav:memoria", "nav:fontes", "nav:logs", "send:abre o check-in", "send:relatar uma dor",
  "send:abre meu diário de saúde"]);

/** Todos os itens do menu: { key, group, icon, label, sub, keywords, run }. remoto = tela que não é a deste PC. */
export function menuItems({ hide = [], remoto = false } = {}) {
  const own = OWN.filter((i) => !remoto || !SO_NO_PC.has(`${i.run.type}:${i.run.id || i.run.text}`)).map((i) => ({ ...i, key: `${i.run.type}:${i.run.id || i.run.text}` }));
  const controls = CONTROL_SECTIONS.flatMap((s) => s.items.map((i) => ({ i, k: controlKey(i), s: s.title })))
    .filter(({ k }) => !MESMO[k] && !hide.includes(k))
    .map(({ i, k, s }) => ({ key: `control:${k}`, group: GRUPO[k] || "config", icon: i.icon, label: title(i.label), sub: i.sub || "", keywords: s, run: { type: "control", id: k } }));
  return [...own, ...controls];
}

export function byGroup(items) {
  return GROUPS.map((g) => ({ ...g, items: items.filter((i) => i.group === g.id) })).filter((g) => g.items.length);
}

/** Busca sem acento, por nome, descrição ou assunto. */
export function searchMenu(items, query) {
  return items
    .map((i) => ({ i, s: score({ label: i.label, hint: i.sub, keywords: `${i.keywords || ""} ${GROUPS.find((g) => g.id === i.group)?.label || ""}`, kind: "acao" }, query) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s)
    .map((x) => x.i);
}

/** V9.6.3: menu do perfil (o avatar). Só atalhos do menu acima: o que é do senhor, os aparelhos dele e o JARVIS. */
export const PERFIL = [
  { title: "SEU", keys: ["nav:memoria", "nav:fontes", "palette:security", "send:modo família"] },
  { title: "APARELHOS", keys: ["palette:microphone", "palette:monitors", "palette:qr"] },
  { title: "JARVIS", keys: ["nav:configuracoes", "control:update", "control:diagnostic", "control:notes"] },
  { title: "SAIR", keys: ["control:lock", "control:power"] },
];

export function profileMenu({ hide = [], remoto = false } = {}) {
  const porChave = Object.fromEntries(menuItems({ hide, remoto }).map((i) => [i.key, i]));
  return PERFIL.map((s) => ({ ...s, items: s.keys.map((k) => porChave[k]).filter(Boolean) })).filter((s) => s.items.length);
}
