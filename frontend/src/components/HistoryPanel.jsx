import { useCallback, useEffect, useState } from "react";
import { LEVEL, RESULT, RETENTION, query, summary, undoId, when } from "../utils/historyPanel.js";

// V9.6.3: aba 🕘 HISTÓRICO da Central de Agentes. O que o JARVIS fez, quando, por quê e com que resultado; busca,
// filtro "só erros", consultas opcionais, retenção do histórico antigo e o DESFAZER da última ação (de verdade:
// o backend devolve os dados como estavam e recusa se eles mudaram depois).

export default function HistoryPanel({ api }) {
  const [items, setItems] = useState(null);
  const [q, setQ] = useState("");
  const [errors, setErrors] = useState(false);
  const [reads, setReads] = useState(false);
  const [retention, setRetention] = useState(30);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api(query({ q, errors, reads }), { timeout: 15_000 })
      .then((d) => { setItems(d.acoes || []); setRetention(d.retencao_dias || 30); })
      .catch((err) => setMsg(err.message || "Não consegui ler o histórico."));
  }, [api, q, errors, reads]);

  useEffect(() => {
    const id = setTimeout(load, 250);
    return () => clearTimeout(id);
  }, [load]);

  const undo = async (id) => {
    setBusy(true);
    try {
      const r = await api(`/api/acoes/${id}/desfazer`, { method: "POST" });
      setMsg(r.mensagem || "");
      load();
    } catch (err) {
      setMsg(err.message);
    } finally {
      setBusy(false);
    }
  };

  const changeRetention = async (dias) => {
    setRetention(dias);
    try {
      const r = await api("/api/acoes/config", { method: "POST", body: JSON.stringify({ retencao_dias: dias }) });
      setMsg(r.apagadas ? `Guardo ${dias} dias; ${r.apagadas} registros antigos foram apagados.` : `Guardo ${dias} dias de histórico.`);
      load();
    } catch (err) {
      setMsg(err.message);
    }
  };

  const canUndo = undoId(items);

  return (
    <div className="hp hist" aria-label="Histórico de ações">
      <div className="hp-top">
        <div>
          <b>🕘 O QUE EU FIZ</b>
          <small>{items ? summary(items) : "lendo…"}</small>
        </div>
        <label className="hist-ret">
          guardar
          <select value={retention} onChange={(e) => changeRetention(Number(e.target.value))} aria-label="Por quanto tempo guardar o histórico">
            {RETENTION.map((d) => <option key={d} value={d}>{d} dias</option>)}
          </select>
        </label>
      </div>

      <div className="hist-filters">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="buscar: lista, discord, lembrete…" aria-label="Buscar no histórico" />
        <label><input type="checkbox" checked={errors} onChange={(e) => setErrors(e.target.checked)} /> só erros</label>
        <label><input type="checkbox" checked={reads} onChange={(e) => setReads(e.target.checked)} /> consultas</label>
      </div>
      {msg && <p className="hp-note" role="status">{msg}</p>}

      <ul className="hist-list">
        {(items || []).map((e) => {
          const r = RESULT[e.resultado] || RESULT.falha;
          return (
            <li key={e.id} className={`hist-item ${r.cls}${e.desfeito ? " is-undone" : ""}`}>
              <span className="hist-icon" aria-label={r.label}>{r.icon}</span>
              <div className="hist-body">
                <b>{e.titulo}</b>
                <small>{when(e.em)} · {LEVEL[e.nivel] || e.nivel} · {e.porque}{e.desfeito ? " · desfeito" : ""}</small>
                {e.frase && <q>{e.frase}</q>}
              </div>
              {e.id === canUndo && (
                <button type="button" disabled={busy} onClick={() => undo(e.id)}>DESFAZER</button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
