// V6.5.5: painel CONTROLES com mais funções, em grade compacta por seção.
// Cada item ou manda um comando (o mesmo que falar) ou faz uma ação direta na tela.
// V9.5.6: reorganizado por assunto (antes "Ações rápidas" misturava notícias, compras, água e lembrete, e
// "Sistema & HUD" tinha 16 botões de tudo um pouco). Novo: 💡 BLOCO DE IDEIAS em "Anotar e lembrar".
export const CONTROL_SECTIONS = [
  {
    title: "ANOTAR E LEMBRAR",
    items: [
      { id: "ideas", icon: "💡", label: "BLOCO DE IDEIAS", sub: "Rascunhos e projetos", tone: "amber" }, // V9.5.6
      { id: "reminder", icon: "⏰", label: "NOVO LEMBRETE", sub: "Avisa na hora, na tela e na voz", tone: "amber" }, // V9.4.2
      { icon: "🛒", label: "COMPRAS", sub: "O que tem na lista", cmd: "o que tem na lista de compras" },
      { id: "news", icon: "📰", label: "NOTÍCIAS", sub: "Seus temas e busca" },
    ],
  },
  {
    title: "ROTINAS DO DIA",
    items: [
      { icon: "📋", label: "RESUMO AGORA", sub: "Pela hora do dia", cmd: "resumo" },
      { icon: "🚪", label: "SAINDO DE CASA", sub: "Clima e compras", cmd: "estou saindo" },
      { icon: "🌙", label: "DORMIR", sub: "Rotina da noite", cmd: "vou dormir" },
      { icon: "⏱", label: "TIMER 5 MIN", sub: "Avisa em 5 minutos", cmd: "timer de 5 minutos" },
      { icon: "🥤", label: "BEBI UM COPO", sub: "Registra 250 ml", cmd: "bebi um copo de água", tone: "sky" },
      { icon: "💧", label: "ÍNDICE DE ÁGUA", sub: "Hidratação de hoje", cmd: "índice de água", tone: "sky" },
    ],
  },
  {
    title: "MODOS DE AMBIENTE",
    items: [
      { icon: "🎬", label: "CINEMA", sub: "Vol 45% · brilho 35%", cmd: "modo cinema" },
      { icon: "💼", label: "FOCO", sub: "Vol 30% · brilho 85%", cmd: "modo trabalho" },
      { icon: "⚡", label: "NORMAL", sub: "Volume e brilho padrão", cmd: "modo normal" },
      { id: "fan", icon: "⚽", label: "TORCEDOR", tone: "emerald" },
      { id: "modofa", icon: "◈", label: "MODO FÃ", tone: "emerald", wide: true }, // V9.6.3: liga e desliga o Modo Fã pela central
      { id: "gamer", icon: "🎮", label: "MODO GAMER", wide: true }, // V9.6.3
      { icon: "🛡️", label: "SENTINELA", sub: "Bloqueia a central e fica ouvindo \"Jarvis\"", cmd: "modo sentinela", tone: "amber", wide: true },
    ],
  },
  {
    title: "MÚSICA & SOM",
    cols: 3,
    items: [
      { icon: "▶", label: "TOCAR", sub: "Spotify", cmd: "tocar spotify" },
      { icon: "⏸", label: "PAUSAR", sub: "Spotify", cmd: "pausar spotify" },
      { icon: "⏭", label: "PRÓXIMA", sub: "Spotify", cmd: "próxima no spotify" },
      { icon: "🔇", label: "MUDO", sub: "Som do PC", cmd: "silenciar o som" },
      { icon: "🔉", label: "VOL −", sub: "Som do PC", cmd: "diminuir o volume" },
      { icon: "🔊", label: "VOL +", sub: "Som do PC", cmd: "aumentar o volume" },
      // V9.6.3: vieram da barra do topo
      { id: "spotify", icon: "◉", label: "SPOTIFY", sub: "Janela da música" },
      { id: "voice", icon: "◍", label: "VOZ", sub: "Trocar a voz" },
      { id: "audio", icon: "♫", label: "ÁUDIO", sub: "Visualizador" },
      { id: "audio_pc", icon: "🎧", label: "SAÍDA DE SOM", sub: "Caixa e microfone do PC" }, // V9.6.3: era o "Som do PC" do bloqueio
    ],
  },
  {
    title: "CENTRAL",
    items: [
      { id: "lock", icon: "🔒", label: "BLOQUEAR", sub: "Volta à tela de bloqueio", tone: "amber" },
      // V9.6.2: para todos os serviços (backend, guardião, central e ouvido); 2 cliques. Só no próprio PC.
      { id: "power", icon: "⏻", label: "DESLIGAR", sub: "Para todos os serviços", tone: "red" },
      { id: "silent", icon: "🤫", label: "SILENCIOSO" },
      { id: "zen", icon: "⛶", label: "ÁREA LIMPA" },
      { id: "background", icon: "🌌", label: "TROCAR FUNDO", sub: "Grade, universo, clássico" },
      { id: "widgets", icon: "◫", label: "WIDGETS", sub: "Organizar painéis" },
      { id: "agents", icon: "🤖", label: "AGENTES", sub: "Rotas, pesquisa e chat" },
      { id: "desk", icon: "🖥", label: "MODO DESK", sub: "O JARVIS como app de assistente (V8)" },
      { id: "holo_saved", icon: "⭐", label: "HOLOGRAMAS SALVOS", sub: "Rever apresentações e receitas" }, // V7.14
      // V6.6.5: app Android: espelha a tela do JARVIS numa TV (Chromecast, Smart TV, Miracast)
      { id: "cast", icon: "📺", label: "TRANSMITIR", sub: "Para a TV ou outro aparelho" },
      { id: "settings", icon: "⚙", label: "AJUSTES", sub: "Configurações e IA" },
    ],
  },
  {
    title: "MANUTENÇÃO",
    items: [
      { id: "update", icon: "⟳", label: "ATUALIZAR", sub: "Procurar versão nova" }, // V9.6.3: veio do topo
      { id: "diagnostic", icon: "🩺", label: "DIAGNÓSTICO", sub: "Testar IA, voz, internet e mais" }, // V7.4
      { id: "logs", icon: "📜", label: "LOGS", sub: "Registros e erros do JARVIS" }, // V9.4.2
      { id: "optimize", icon: "⚡", label: "OTIMIZAR", sub: "Medir e deixar mais rápido" }, // V7.2
      { id: "notes", icon: "📝", label: "NOTAS DA VERSÃO", sub: "O que mudou em cada versão" }, // V7.3
      { id: "desktop_app", icon: "⬇", label: "APP PARA WINDOWS", sub: "Janela própria e ilha no topo" },
      { id: "branding", icon: "📘", label: "BRANDING BOOK", sub: "Identidade visual do JARVIS" }, // V7.2
    ],
  },
];

/** O que identifica um botão do CONTROLES: o id da ação ou a frase que ele manda. */
export const controlKey = (item) => item.id || item.cmd;
export const CONTROL_ITEMS = CONTROL_SECTIONS.flatMap((s) => s.items);

// V9.6.3: PAINEL RÁPIDO: o que se usa toda hora fica à vista; o resto, recolhido por assunto (eram 46 botões numa rolagem só).
const RAPIDO = ["silent", "zen", "gamer", "modo trabalho", "reminder", "timer de 5 minutos", "bebi um copo de água", "resumo"];
const SOM = "MÚSICA & SOM";

/** { quick, sound, more }: cada botão aparece uma vez só. */
export function quickPanel() {
  const quick = RAPIDO.map((k) => CONTROL_ITEMS.find((i) => controlKey(i) === k)).filter(Boolean).map((i) => ({ ...i, wide: false }));
  return {
    quick,
    sound: CONTROL_SECTIONS.find((s) => s.title === SOM),
    more: CONTROL_SECTIONS.filter((s) => s.title !== SOM)
      .map((s) => ({ ...s, items: s.items.filter((i) => !RAPIDO.includes(controlKey(i))) })).filter((s) => s.items.length),
  };
}
