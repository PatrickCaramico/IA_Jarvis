// V9.6.2: primeiro uso guiado (a tela de boas-vindas que substitui os .bat e a edição do .env).
// Lógica pura, testada em tests/primeiroUso962.test.js; a tela é components/Onboarding.jsx e o estado vem do PC
// (/api/setup/status). Cada passo pode ser pulado e refeito em Configurações › Inicialização.

export const PASSOS = [
  { id: "nome", titulo: "Nome e voz" },
  { id: "rosto", titulo: "Seu rosto" },
  { id: "ia", titulo: "Inteligência artificial" },
  { id: "ligar", titulo: "O que ligar" },
  { id: "celular", titulo: "Celular" },
];

// Ao entrar no Windows, abrir (pedido do usuário). V9.6.2: o padrão virou o app já na tela de bloqueio
export const ABRIR_OPCOES = [
  ["bloqueio", "O app na tela de bloqueio", "A janela do JARVIS abre bloqueada, pronta para o seu rosto, e a ilha fica no topo."],
  ["app", "O app com a ilha", "Só a ilha no topo da tela; a janela grande abre quando você clica nela."],
  ["central", "A central", "Numa janela própria do Edge ou do Chrome, sem barra de endereço."],
  ["nada", "Nada", "O JARVIS liga em segundo plano e fica quieto até você chamar."],
];
export const ABRIR_PADRAO = "bloqueio";

// V9.6.2: as duas opções abrem o app; sem ele instalado, abre a central (que também mostra o bloqueio)
export function usaApp(id) {
  return id === "app" || id === "bloqueio";
}

// V9.6.2: o interruptor "Avisar por voz ao ligar e ao desligar" (ligado se o PC não disser o contrário)
export function avisoLigado(st) {
  return !st || st.avisar !== false;
}

// O mesmo começo de chave que o PC confere (backend/modules/brain_keys.py)
const PREFIXOS = { groq: "gsk_", gemini: "AIza", openai: "sk-", anthropic: "sk-ant-" };

export const REFAZER_EVENTO = "jarvis-primeiro-uso";

// Mostrar a tela? Só quando o PC diz que é uma instalação nova (ou quando o usuário pediu para refazer).
export function shouldShowWelcome(status, { manual = false } = {}) {
  if (manual) return true;
  return Boolean(status && status.mostrar);
}

// O primeiro passo ainda pendente (para abrir onde parou); todos resolvidos = o último
export function firstPending(passos) {
  const lista = Array.isArray(passos) ? passos : [];
  const i = PASSOS.findIndex((p) => {
    const st = lista.find((x) => x.id === p.id);
    return !st || st.estado === "pendente";
  });
  return i < 0 ? PASSOS.length - 1 : i;
}

export function progress(index) {
  const i = Math.min(Math.max(Number(index) || 0, 0), PASSOS.length - 1);
  return Math.round(((i + 1) / PASSOS.length) * 100);
}

// Confere o começo da chave antes de mandar para o PC (o PC confere de novo e testa na hora)
export function keyHint(provedor, chave) {
  const k = String(chave || "").trim().replace(/^["']|["']$/g, "");
  const pre = PREFIXOS[provedor];
  if (!pre) return "Escolha uma IA.";
  if (!k) return "Cole a chave aqui.";
  if (provedor === "openai" && k.startsWith("sk-ant-")) return "Essa parece uma chave da Anthropic.";
  if (!k.startsWith(pre)) return `Essa não parece uma chave dessa IA (ela começa com ${pre}…).`;
  if (k.length < 20) return "A chave parece incompleta: copie ela inteira.";
  return "";
}

// A chave nunca fica guardada na tela: some do campo assim que é enviada (só o PC guarda, no cofre)
export function maskKey(chave) {
  const k = String(chave || "");
  return k.length <= 8 ? "•".repeat(k.length) : `${k.slice(0, 4)}${"•".repeat(8)}${k.slice(-2)}`;
}

export function abrirLabel(valor) {
  const op = ABRIR_OPCOES.find(([id]) => id === valor) || ABRIR_OPCOES.find(([id]) => id === ABRIR_PADRAO);
  return op[1];
}

// Resumo da última tela ("Pronto: feito X, pulado Y")
export function summary(passos) {
  const lista = Array.isArray(passos) ? passos : [];
  const nomes = (estado) => PASSOS.filter((p) => lista.find((x) => x.id === p.id)?.estado === estado).map((p) => p.titulo);
  return { feitos: nomes("feito"), pulados: nomes("pulado") };
}
