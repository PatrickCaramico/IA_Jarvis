// V9.6.3 (mobile, revisão do PR 256): o que muda alguma coisa leva uma identidade. Se a resposta se perde no caminho, o senhor toca de
// novo e o mesmo comando vai com a MESMA identidade: a nuvem reconhece e não faz duas vezes. Antes cada toque era um comando novo.
export const MUDA = /^\/(?:change|chat|agent-chat(?:\/confirm)?|photo\/apply|holo\/saved(?:\/delete)?|desk\/(?:habit|mission))$/;
const REPETE_MS = 10 * 60_000;
const semResposta = new Map(); // comando -> { chave, ate, grupo }: foi, e não se sabe se chegou
const CONVERSA = /^\/(?:agent-)?chat/; // pode mexer em qualquer lista
const grupoDe = (path, body) => (path === "/change" ? String(body.op || "").split("_")[0] : path);

/** A identidade deste comando. A repetição do que ficou sem resposta usa a anterior; um comando diferente nas mesmas listas encerra
 * a espera ("põe leite", "tira leite", "põe leite" são três comandos, não uma repetição). */
export function chaveDoComando(path, body, agora = Date.now()) {
  const nome = `${path} ${JSON.stringify(body)}`;
  const grupo = grupoDe(path, body);
  const antes = semResposta.get(nome);
  for (const [k, v] of semResposta) if (k !== nome && (v.grupo === grupo || CONVERSA.test(path) || CONVERSA.test(v.grupo))) semResposta.delete(k);
  semResposta.delete(nome);
  const chave = antes && antes.ate > agora ? antes.chave : novaChave();
  return { chave, ficouSemResposta: () => semResposta.set(nome, { chave, ate: Date.now() + REPETE_MS, grupo }) };
}

function novaChave() {
  const n = new Uint8Array(16);
  globalThis.crypto.getRandomValues(n); // randomUUID só existe em página https
  return [...n].map((b) => b.toString(16).padStart(2, "0")).join("");
}
