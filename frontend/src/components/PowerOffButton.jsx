import { useEffect, useState } from "react";
import { api } from "../utils/api.js";
import { ARM_MS, powerOffEverything } from "../utils/powerOff.js";

// V9.6.2: ⏻ DESLIGAR — para todos os serviços do JARVIS (backend, guardião, central e ouvido).
// 1º clique arma ("CONFIRMAR?"), 2º clique em até 4 s desliga. Uso: GERENCIAR do bloqueio e CONTROLES da central.
export default function PowerOffButton({ className = "ls-chip", render = null }) {
  const [state, setState] = useState("idle"); // idle | armed | busy | done | error
  useEffect(() => {
    if (state !== "armed" && state !== "error") return undefined;
    const t = setTimeout(() => setState("idle"), ARM_MS);
    return () => clearTimeout(t);
  }, [state]);
  const click = async (e) => {
    e?.stopPropagation?.();
    if (state === "busy" || state === "done") return;
    if (state !== "armed") {
      setState("armed");
      return;
    }
    setState("busy");
    try {
      await powerOffEverything(api);
      setState("done");
    } catch {
      setState("error");
    }
  };
  const label = { idle: "⏻ DESLIGAR", armed: "⏻ CONFIRMAR?", busy: "⏻ DESLIGANDO…", done: "⏻ DESLIGANDO…",
    error: "⏻ NÃO CONSEGUI" }[state];
  const title = "Desligar o JARVIS: para todos os serviços (backend, guardião, central e ouvido). Clique duas vezes.";
  if (render) return render({ label, title, onClick: click, state });
  return (
    <button type="button" className={`${className}${state === "armed" ? " is-danger" : ""}`} onClick={click} title={title}
      aria-label="Desligar o JARVIS">
      {label}
    </button>
  );
}
