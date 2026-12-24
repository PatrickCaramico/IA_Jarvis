import { useCallback, useEffect, useState } from "react";

// V9.6.3 (Atualização Baymax): lê e muda o diário de saúde (/api/diario-saude). Relê quando a voz mexe nele.
export default function useDiarioSaude(api) {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState("");
  const pedir = useCallback(async (caminho = "", corpo = undefined, method = "POST") => {
    try {
      const d = await api(`/api/diario-saude${caminho}`, corpo === undefined ? undefined : { method, ...(corpo ? { body: JSON.stringify(corpo) } : {}) });
      setErro("");
      setDados(d);
      return d;
    } catch (e) {
      setErro(e.message || "Não consegui falar com o JARVIS.");
      // a mudança foi recusada: mostra a lista como está agora, para escolher de novo, sem apagar a explicação
      if (corpo !== undefined) setDados(await api("/api/diario-saude").catch(() => null) || ((d) => d));
      return null;
    }
  }, [api]);
  useEffect(() => {
    pedir();
    const on = (e) => { if (e.detail?.type === "diario_saude") pedir(); };
    window.addEventListener("jarvis_ws_event", on);
    return () => window.removeEventListener("jarvis_ws_event", on);
  }, [pedir]);
  return { dados, erro, pedir };
}
