import { useEffect, useState } from "react";
import { startPolling } from "../utils/polling.js";
import { criarEspera, esperaOutroModo, temaDe } from "../utils/festas.js";

const quantoFalta = criarEspera();
/** V9.6.4: a festa de agora ("natal", "ano_novo" ou ""), escrita em <html data-festa>. Entra e sai sozinha na virada do dia; fora
 *  de época o atributo sai e nada fica para trás. */
export default function useFesta(prefs, contexto) {
  const [agora, setAgora] = useState("");
  const cfg = prefs?.festas;
  useEffect(() => startPolling(() => setAgora(temaDe(cfg).festa), 60_000), [cfg]);
  // V9.6.5: outro modo entra na hora; na volta, o tema espera o modo sair de vez (jogo que troca de janela não pisca a tela)
  const ocupado = esperaOutroModo(prefs, contexto);
  const falta = quantoFalta(ocupado);
  const [, conferir] = useState(0);
  const segura = falta > 0;
  useEffect(() => {
    if (ocupado || !segura) return undefined;
    const t = setTimeout(() => conferir((n) => n + 1), quantoFalta(false) + 20);
    return () => clearTimeout(t);
  }, [ocupado, segura]);
  const festa = segura ? "" : agora;
  useEffect(() => {
    const raiz = document.documentElement;
    if (!festa) return undefined;
    raiz.dataset.festa = festa;
    return () => { delete raiz.dataset.festa; };
  }, [festa]);
  return festa;
}
