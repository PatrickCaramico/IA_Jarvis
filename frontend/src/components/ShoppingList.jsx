import { useEffect, useState } from "react";
import { groupBySector } from "../utils/shopping.js";

// V6.0: lista de compras (a mesma do "Jarvis, coloca leite na lista"). Caixinha marca como comprado,
// ✕ tira da lista, o campo adiciona ("leite, pão e ovos" vira três itens). Atualiza ao vivo pelo
// evento "shopping" do WebSocket, então o celular e o PC ficam sempre iguais.
// V9.6.3: agrupada por setor (na ordem do mercado), com a quantidade ao lado e os itens "acabando"
// (o que o senhor compra com frequência e já passou do ritmo) para pôr na lista com um toque.
export default function ShoppingList({ api }) {
  const [items, setItems] = useState(null);
  const [acabando, setAcabando] = useState([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let active = true;
    api("/api/shopping")
      .then((d) => {
        if (!active) return;
        setItems(d.items || []);
        setAcabando(Array.isArray(d.acabando) ? d.acabando : []);
      })
      .catch(() => active && setItems([]));
    const onWs = (e) => {
      if (e.detail?.type === "shopping" && Array.isArray(e.detail.items)) setItems(e.detail.items);
    };
    window.addEventListener("jarvis_ws_event", onWs);
    return () => { active = false; window.removeEventListener("jarvis_ws_event", onWs); };
  }, [api]);

  const run = async (path, options) => {
    setBusy(true);
    try {
      const d = await api(path, options);
      if (d?.items) setItems(d.items);
      if (Array.isArray(d?.acabando)) setAcabando(d.acabando);
    } catch {
      /* sem conexão: a lista volta a se acertar no próximo evento */
    } finally {
      setBusy(false);
    }
  };

  const add = (e) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    setText("");
    run("/api/shopping", { method: "POST", body: JSON.stringify({ texto: t }) });
  };

  if (items === null) return <p className="hl-muted" style={{ margin: 0 }}>Carregando a lista…</p>;
  const pending = items.filter((i) => !i.comprado);
  const bought = items.filter((i) => i.comprado);
  const groups = groupBySector(pending);
  const row = (i) => (
    <li key={i.id} className={i.comprado ? "is-bought" : ""}>
      <label>
        <input
          type="checkbox"
          checked={Boolean(i.comprado)}
          onChange={(e) => run(`/api/shopping/${i.id}`, { method: "PATCH", body: JSON.stringify({ comprado: e.target.checked }) })}
        />
        <span>{i.texto}</span>
        {i.qtd ? <em className="shop-qtd">{i.qtd}</em> : null}
      </label>
      <button type="button" className="shop-x" onClick={() => run(`/api/shopping/${i.id}`, { method: "DELETE" })} aria-label={`Tirar ${i.texto} da lista`}>✕</button>
    </li>
  );

  return (
    <div className="shop">
      <form className="shop-add" onSubmit={add}>
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder='Adicionar (ex.: "leite, pão e ovos")'
          aria-label="Adicionar à lista de compras"
          maxLength={200}
        />
        <button type="submit" disabled={!text.trim() || busy} aria-label="Adicionar">＋</button>
      </form>
      {items.length === 0 ? (
        <p className="shop-empty">Lista vazia. Diga <b>"Jarvis, coloca leite na lista"</b>.</p>
      ) : (
        <ul className="shop-list">
          {groups.map((g) => (
            <li key={g.setor} className="shop-group">
              <div className="shop-sector">{g.setor}</div>
              <ul className="shop-sublist">{g.items.map(row)}</ul>
            </li>
          ))}
          {bought.length > 0 && (
            <li className="shop-group">
              <div className="shop-sector">Comprados</div>
              <ul className="shop-sublist">{bought.map(row)}</ul>
            </li>
          )}
        </ul>
      )}
      {acabando.length > 0 && (
        <div className="shop-acabando" aria-label="Talvez esteja acabando">
          <span>Acabando?</span>
          {acabando.map((a) => (
            <button
              key={a.texto}
              type="button"
              disabled={busy}
              title={`O senhor costuma comprar a cada ${a.media_dias} dias`}
              onClick={() => run("/api/shopping", { method: "POST", body: JSON.stringify({ texto: a.texto }) })}
            >
              ＋ {a.texto}
            </button>
          ))}
        </div>
      )}
      {bought.length > 0 && (
        <button type="button" className="shop-clear" onClick={() => run("/api/shopping/clear", { method: "POST" })} disabled={busy}>
          Limpar comprados ({bought.length})
        </button>
      )}
    </div>
  );
}
