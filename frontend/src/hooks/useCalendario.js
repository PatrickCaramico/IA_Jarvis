import { useCallback, useEffect, useRef, useState } from "react";
import { startPolling } from "../utils/polling.js";

const RELE_MS = 5 * 60_000;

/** V9.6.5: os compromissos do período à vista. Trocar de mês não mostra os do mês anterior, e resposta atrasada é descartada. */
export default function useCalendario(api, de, ate) {
  const [lido, setLido] = useState({ chave: "", dados: null, falha: "" });
  const [lendo, setLendo] = useState(false);
  const vez = useRef(0);
  const chave = `${de}/${ate}`;
  const ler = useCallback(async (forcar = false) => {
    vez.current += 1;
    const minha = vez.current;
    setLendo(true);
    try {
      const dados = await api(`/api/calendario?de=${de}&ate=${ate}${forcar ? "&forcar=true" : ""}`, { timeout: 25000 });
      if (minha === vez.current) setLido({ chave, dados, falha: "" });
    } catch {
      if (minha === vez.current) setLido((l) => ({ chave, dados: l.chave === chave ? l.dados : null, falha: "O PC não respondeu ao pedido do calendário." }));
    } finally {
      if (minha === vez.current) setLendo(false);
    }
  }, [api, de, ate, chave]);
  useEffect(() => {
    const parar = startPolling(() => ler(), RELE_MS);
    return () => { vez.current += 1; parar(); };
  }, [ler]);
  const atual = lido.chave === chave;
  return { dados: atual ? lido.dados : null, falha: atual ? lido.falha : "", lendo, ler };
}
