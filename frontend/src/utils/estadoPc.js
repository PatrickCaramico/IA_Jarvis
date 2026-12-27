// V9.6.7: o que este celular sabe do PC, em três estados medidos. Falta de resposta nunca vira "desligado".
import { SEM_SINAL_MIN } from "./cloudStatus.js";

export const ROTULO = { ligado: "Ligado", sem_contato: "Sem contato recente", nao_confirmado: "Não confirmado" };

/** "14:32", ou "26/12 14:32" quando é de outro dia. Vazio sem hora. */
export function horaDe(ms, agora = Date.now()) {
  if (!(ms > 0)) return "";
  const d = new Date(ms);
  const hora = d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date(agora).toDateString() ? hora
    : `${d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" })} ${hora}`;
}

const certificado = (host) => `Neste celular, abra http://${host || "IP-DO-PC"}:8000/api/mobile/certificado no navegador, instale o certificado e toque em Conferir agora.`;

/** { titulo, texto, fazer }: a frase curta, e o próximo passo quando o PC está ligado mas não deixa entrar. */
export function resumoDoPc(i, agora = Date.now()) {
  if (i?.pareado === false && i.estado === "nao_confirmado") return { titulo: "PC não confirmado", texto: "Este aplicativo ainda não foi conectado a um PC.", fazer: "No PC, abra JARVIS no celular e leia o código." };
  const visto = horaDe(i?.visto_em, agora);
  const ultima = visto ? ` Última confirmação: ${visto}.` : " Ainda não tive nenhuma confirmação.";
  if (i?.estado === "ligado") {
    if (i.motivo === "https" || i.motivo === "certificado") return { titulo: "PC ligado", texto: `O PC respondeu, mas pede a conexão segura, e este celular ainda não confia no certificado dele.${ultima}`, fazer: certificado(i.host) };
    if (i.motivo === "chave") return { titulo: "PC ligado", texto: `O PC respondeu, mas recusou a chave deste celular.${ultima}`, fazer: "No PC, abra JARVIS no celular, leia o código de novo e toque em PERMITIR." };
    if (i.motivo === "respondeu") return { titulo: "PC ligado", texto: `Respondendo a este celular.${ultima}`, fazer: "" };
    return { titulo: "PC ligado", texto: `Ele falou com a nuvem há pouco, mas não responde nesta rede.${ultima}`, fazer: "" };
  }
  if (i?.estado === "sem_contato") return { titulo: "PC sem contato recente", texto: `Pode estar desligado, suspenso ou sem internet.${ultima}`, fazer: "" };
  return { titulo: "PC não confirmado", texto: `Não consegui confirmar agora se o PC está ligado.${ultima}`, fazer: "" };
}

export const nomeDaFonte = (f) => ({ pc: "Casa (direto do PC)", casa: "Casa (direto do PC)", nuvem: "Nuvem" })[f] || "Ainda nenhuma";

const MOTIVO = { https: "pede conexão segura", certificado: "falta o certificado", chave: "chave recusada" };
/** As últimas trocas, da mais nova para a mais antiga. */
export const linhasDoRegistro = (registro, agora = Date.now()) => [...(registro || [])].reverse()
  .map((r) => ({ hora: horaDe(r.em, agora), texto: [ROTULO[r.estado] || "Não confirmado", MOTIVO[r.motivo]].filter(Boolean).join(" · ") }));

/** Pela nuvem, sem o app: só o último sinal que ela recebeu. */
export function deSinal(r, agora = Date.now()) {
  const idade = r?.idade_min;
  if (!Number.isFinite(idade)) return { estado: "nao_confirmado", visto_em: 0, medido_em: agora, pc_versao: r?.versao || "" };
  return { estado: idade <= SEM_SINAL_MIN ? "ligado" : "sem_contato", motivo: "nada", visto_em: agora - idade * 60_000, medido_em: agora, pc_versao: r.versao || "" };
}
