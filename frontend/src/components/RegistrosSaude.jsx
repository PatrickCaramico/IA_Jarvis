import { useState } from "react";
import CorpoHolo, { EscalaDor } from "./CorpoHolo.jsx";
import { botaoPrazo, consultasJunto, fonteDo, quando, temHolograma, versoesDe } from "../utils/diarioSaude.js";

// V9.6.3 (Atualização Baymax): os registros do diário, iguais na janela e na página Memória: escolher, ver a prévia, apagar, corrigir.
export default function RegistrosSaude({ dados, pedir }) {
  const [sel, setSel] = useState([]);
  const [previa, setPrevia] = useState(null);
  const [edita, setEdita] = useState(null);
  const lista = dados.registros;
  const tipoDe = (r) => dados.tipos.find((t) => t.id === r.sintoma);
  const marcar = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const apagar = async () => {
    const versoes = versoesDe(previa); // a prévia é uma foto: vai a versão que o senhor viu, não a de agora
    setPrevia(null);
    setSel([]);
    await pedir("/registros/apagar-lote", { versoes, confirmar: previa.length });
  };
  const salvar = async () => {
    const { id, tipo, nivel, regioes, desde, tomou, estado, dia, sono, energia } = edita;
    const r = await pedir(`/registros/${encodeURIComponent(id)}`, tipo === "dor" ? { nivel, regioes, desde, tomou } : { estado: estado || null, dia, sono: sono || null, energia: energia || null }, "PATCH");
    if (r) setEdita(null);
  };
  if (!lista.length) return <p className="ds-nota">Nenhum registro ainda.</p>;
  return (
    <div className="ds-regs">
      <div className="ds-linha">
        <button type="button" className="lgw-btn" onClick={() => setSel(sel.length === lista.length ? [] : lista.map((r) => r.id))}>{sel.length === lista.length ? "DESMARCAR" : "ESCOLHER TODOS"}</button>
        <button type="button" className="lgw-btn is-perigo" disabled={!sel.length} onClick={() => setPrevia(lista.filter((r) => sel.includes(r.id)))}>APAGAR ESCOLHIDOS ({sel.length})</button>
      </div>
      {previa && (
        <div className="ds-previa" role="alertdialog" aria-label="Confirmar o que vai ser apagado">
          <b>{previa.length === 1 ? "Este registro vai ser apagado" : `Estes ${previa.length} registros vão ser apagados`}. Não tem volta.</b>
          <ul>{previa.map((r) => <li key={r.id}>{r.texto}</li>)}</ul>
          {consultasJunto(lista, previa.map((r) => r.id)).map((c) => <p key={c.id}>Vai junto a anotação {c.texto.replace(/^Para/, "para")}.</p>)}
          <div className="ds-linha">
            <button type="button" className="lgw-btn is-perigo" onClick={apagar}>SIM, APAGAR</button>
            <button type="button" className="lgw-btn" onClick={() => setPrevia(null)} autoFocus>NÃO</button>
          </div>
        </div>
      )}
      <ul className="ds-lista">
        {lista.map((r) => (
          <li key={r.id}>
            <label><input type="checkbox" checked={sel.includes(r.id)} onChange={() => marcar(r.id)} /><span>{r.texto}</span></label>
            {r.detalhe && <small>{r.detalhe}</small>}
            <small className="ds-fonte">{fonteDo(r)}{r.festa ? ` · ${r.festa}` : ""}{r.corrigido ? " · corrigido" : ""}{r.guardado ? " · guardado sem prazo" : ""}{r.tipo === "consulta" ? " · sai junto com as dores dela" : ""}{r.vale_ate ? ` · sai sozinho em ${quando(r.vale_ate)}` : ""}</small>
            {edita?.id === r.id ? (
              <div className="ds-edita">
                {r.tipo === "dor" ? (
                  <>
                    {tipoDe(r)?.nivel && <EscalaDor valor={edita.nivel} onEscolher={(nivel) => setEdita({ ...edita, nivel })} />}
                    {temHolograma({ tipo: r.sintoma, regioes: r.regioes }) && <CorpoHolo marcadas={edita.regioes} nivel={edita.nivel} regioes={dados.regioes} varios onMudar={(regioes) => setEdita({ ...edita, regioes })} />}
                    <input value={edita.desde} maxLength={80} aria-label="Desde quando" placeholder="Desde quando" onChange={(e) => setEdita({ ...edita, desde: e.target.value })} />
                    <input value={edita.tomou} maxLength={80} aria-label={tipoDe(r)?.pergunta} placeholder={tipoDe(r)?.pergunta} onChange={(e) => setEdita({ ...edita, tomou: e.target.value })} />
                  </>
                ) : (
                  <>
                    {edita.sono && (
                      <select value={edita.sono} aria-label="Como dormiu" onChange={(e) => setEdita({ ...edita, sono: e.target.value })}>
                        {dados.sonos.map((q) => <option key={q} value={q}>dormiu {q}</option>)}
                      </select>
                    )}
                    {edita.energia && (
                      <select value={edita.energia} aria-label="Energia de 1 a 5" onChange={(e) => setEdita({ ...edita, energia: Number(e.target.value) })}>
                        {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>energia {n} de 5</option>)}
                      </select>
                    )}
                    <select value={edita.estado} aria-label="Como estava" onChange={(e) => setEdita({ ...edita, estado: e.target.value })}>
                      {!edita.estado && <option value="">{r.sono || r.dia ? "Sem dizer como estava" : "Só a nota"}</option>}
                      {dados.estados.map((s) => <option key={s.id} value={s.id}>{s.nome}</option>)}
                    </select>
                    <input value={edita.dia} maxLength={200} aria-label="Como foi o dia" placeholder="Como foi o dia" onChange={(e) => setEdita({ ...edita, dia: e.target.value })} />
                  </>
                )}
                <div className="ds-linha">
                  <button type="button" className="lgw-btn is-sim" onClick={salvar}>SALVAR</button>
                  <button type="button" className="lgw-btn" onClick={() => setEdita(null)}>CANCELAR</button>
                </div>
              </div>
            ) : (
              <div className="ds-linha">
                {r.tipo !== "consulta" && <button type="button" className="lgw-btn" onClick={() => setEdita({ ...r })}>CORRIGIR</button>}
                <button type="button" className="lgw-btn" onClick={() => setPrevia([r])}>APAGAR</button>
                {botaoPrazo(r) && <button type="button" className="lgw-btn" onClick={() => pedir("/registros/prazo", { versoes: versoesDe([r]), acao: botaoPrazo(r)[0] })}>{botaoPrazo(r)[1]}</button>}
              </div>
            )}
          </li>
        ))}
      </ul>
      {dados.nao_sugerir.length > 0 && (
        <p className="ds-nota">Não sugiro mais nada sobre: {dados.nao_sugerir.map((g) => (
          <button key={g.id} type="button" className="lgw-btn" onClick={() => pedir(`/nao-sugerir/${encodeURIComponent(g.id)}`, null, "DELETE")}>{g.nome} · VOLTAR A SUGERIR</button>))}
        </p>
      )}
    </div>
  );
}
