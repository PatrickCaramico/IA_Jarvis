import { useEffect, useState } from "react";
import { escolhaViva, quando, versoesDe } from "../utils/diarioSaude.js";

// V9.6.3 (revisão da Atualização Baymax): nada sai do diário sem aviso. Quem escolhe o dia de aparecer é o backend (a_vencer):
// no dia do aviso e, sem decisão, mais uma vez perto da saída. Antes aparecia a cada abertura até decidir.
export default function AvisoPrazo({ dados, pedir }) {
  const [feito, setFeito] = useState(null); // a última escolha, para desfazer sem procurar nos registros
  const lista = dados.registros.filter((r) => dados.a_vencer.includes(r.id));
  const chave = dados.a_vencer.join("|");
  useEffect(() => {
    if (lista.length) pedir("/registros/prazo", { versoes: versoesDe(lista), acao: "avisado" }); // o prazo só corre depois de aparecer aqui
    // eslint-disable-next-line react-hooks/exhaustive-deps -- uma vez por conjunto, não a cada releitura
  }, [chave, pedir]);
  // desfeita ou mudada em outro lugar (a lista, a página Memória), a escolha é esquecida: antes a caixa voltava com o texto antigo
  const viva = escolhaViva(feito, dados.registros);
  useEffect(() => { if (viva !== feito) setFeito(viva); }, [viva, feito]);
  const resolver = async (quais, acao) => {
    const r = await pedir("/registros/prazo", { versoes: versoesDe(quais), acao });
    if (r) setFeito({ ids: quais.map((x) => x.id), acao });
  };
  const mudados = viva ? dados.registros.filter((r) => viva.ids.includes(r.id)) : [];
  const desfazer = async () => {
    if (await pedir("/registros/prazo", { versoes: versoesDe(mudados), acao: "desfazer" })) setFeito(null);
  };
  if (!lista.length && !mudados.length) return null;
  return (
    <div className="ds-sugestao" role="status">
      {mudados.length > 0 && (
        <div className="ds-linha">
          <span>{mudados.length === 1 ? "1 registro" : `${mudados.length} registros`}: {viva.acao === "guardar" ? (mudados.length === 1 ? "guardado sem prazo" : "guardados sem prazo") : mudados.length === 1 ? "pode sair na data" : "podem sair na data"}.</span>
          <button type="button" className="lgw-btn" onClick={desfazer}>DESFAZER</button>
        </div>
      )}
      {lista.length > 0 && (
        <>
          <b>{lista.length === 1 ? "1 registro antigo vai sair sozinho" : `${lista.length} registros antigos vão sair sozinhos`} do diário.</b>
          {dados.consulta_junto.map((t) => <p key={t}>Vai junto a anotação {t.replace(/^Para/, "para")}.</p>)}
          <details>
            <summary>Ver quais, quando, e decidir um por um</summary>
            <ul className="ds-prazo">{lista.map((r) => (
              <li key={r.id}>
                <span>{r.texto} · sai em {quando(r.vale_ate)}</span>
                <span className="ds-linha">
                  <button type="button" className="lgw-btn" aria-label={`Guardar sem prazo: ${r.texto}`} onClick={() => resolver([r], "guardar")}>GUARDAR</button>
                  <button type="button" className="lgw-btn" aria-label={`Pode sair: ${r.texto}`} onClick={() => resolver([r], "pode_sair")}>PODE SAIR</button>
                </span>
              </li>))}
            </ul>
          </details>
          <div className="ds-linha">
            <button type="button" className="lgw-btn is-sim" onClick={() => resolver(lista, "guardar")}>GUARDAR SEM PRAZO</button>
            <button type="button" className="lgw-btn" onClick={() => resolver(lista, "pode_sair")}>PODEM SAIR</button>
          </div>
        </>
      )}
    </div>
  );
}
