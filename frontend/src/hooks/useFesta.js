import { useEffect, useState } from "react";
import { startPolling } from "../utils/polling.js";
import { esperaOutroModo, temaDe } from "../utils/festas.js";

/** V9.6.4: a festa de agora ("natal", "ano_novo" ou ""), escrita em <html data-festa>. Entra e sai sozinha na virada do dia; fora
 *  de época o atributo sai e nada fica para trás. */
export default function useFesta(prefs, contexto) {
  const [agora, setAgora] = useState("");
  const cfg = prefs?.festas;
  useEffect(() => startPolling(() => setAgora(temaDe(cfg).festa), 60_000), [cfg]);
  const festa = esperaOutroModo(prefs, contexto) ? "" : agora;
  useEffect(() => {
    const raiz = document.documentElement;
    if (!festa) return undefined;
    raiz.dataset.festa = festa;
    return () => { delete raiz.dataset.festa; };
  }, [festa]);
  return festa;
}
