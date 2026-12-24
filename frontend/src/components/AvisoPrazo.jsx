import { useEffect } from "react";
import { quando, versoesDe } from "../utils/diarioSaude.js";

// V9.6.3 (revisão da Atualização Baymax): nada sai do diário sem aviso. Aparece na janela e na página Memória, uma vez por mês no máximo.
export default function AvisoPrazo({ dados, pedir }) {
  const lista = dados.registros.filter((r) => dados.a_vencer.includes(r.id));
  const chave = dados.a_vencer.join("|");
  useEffect(() => {
    if (lista.length) pedir("/registros/prazo", { versoes: versoesDe(lista), acao: "avisado" }); // o prazo só corre depois de aparecer aqui
    // eslint-disable-next-line react-hooks/exhaustive-deps -- uma vez por conjunto, não a cada releitura
  }, [chave, pedir]);
  if (!lista.length) return null;
  const resolver = (acao) => pedir("/registros/prazo", { versoes: versoesDe(lista), acao });
  return (
    <div className="ds-sugestao" role="status">
      <b>{lista.length === 1 ? "1 registro antigo vai sair sozinho" : `${lista.length} registros antigos vão sair sozinhos`} do diário.</b>
      <details>
        <summary>Ver quais e quando</summary>
        <ul>{lista.map((r) => <li key={r.id}>{r.texto} · sai em {quando(r.vale_ate)}</li>)}</ul>
      </details>
      <div className="ds-linha">
        <button type="button" className="lgw-btn is-sim" onClick={() => resolver("guardar")}>GUARDAR SEM PRAZO</button>
        <button type="button" className="lgw-btn" onClick={() => resolver("pode_sair")}>PODEM SAIR</button>
      </div>
    </div>
  );
}
