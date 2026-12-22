import { useCallback, useEffect, useState } from "react";
import { NO_SUBJECT, bySubject, countText, linkReason, linkable } from "../utils/brainPanel.js";

// V9.6.3: aba 🧩 CÉREBRO da Central de Agentes: as anotações por assunto, com busca, edição e as ligações entre elas
// (as automáticas dizem as palavras em comum; as feitas à mão podem ser soltas). Por voz: skills/segundo_cerebro.py.

export default function BrainPanel({ api }) {
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const [subject, setSubject] = useState(null);
  const [text, setText] = useState("");
  const [newSubject, setNewSubject] = useState("");
  const [edit, setEdit] = useState(null); // { id, texto, assunto }
  const [linking, setLinking] = useState(null);
  const [asking, setAsking] = useState(null);
  const [msg, setMsg] = useState("");

  const load = useCallback(() => (
    api(`/api/notas${q.trim() ? `?q=${encodeURIComponent(q.trim().slice(0, 80))}` : ""}`)
      .then(setData).catch((err) => setMsg(err.message || "Não consegui ler as anotações."))
  ), [api, q]);

  useEffect(() => {
    const id = setTimeout(load, 250);
    return () => clearTimeout(id);
  }, [load]);

  const send = async (path, method, body, done) => {
    setMsg("");
    try {
      await api(path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
      done?.();
      await load();
    } catch (err) {
      setMsg(err.message);
    }
  };

  const add = (e) => {
    e.preventDefault();
    if (text.trim().length < 2) return;
    send("/api/notas", "POST", { texto: text, assunto: newSubject || subject || "" }, () => { setText(""); setNewSubject(""); });
  };

  // o assunto escolhido pode ter acabado (última nota apagada ou movida): volta para todas
  const names = (data?.assuntos || []).map((a) => a.nome);
  const chosen = subject !== null && !names.includes(subject) ? null : subject;
  const notes = bySubject(data?.notas, chosen);

  return (
    <div className="hp hist" aria-label="Segundo cérebro">
      <div className="hp-top">
        <div>
          <b>🧩 SEGUNDO CÉREBRO</b>
          <small>{data ? countText(data.total) : "lendo…"}</small>
        </div>
      </div>

      <form className="hist-filters" onSubmit={add}>
        <input type="text" value={text} onChange={(e) => setText(e.target.value)} placeholder="nova anotação" aria-label="Nova anotação" className="brain-in is-wide" />
        <input type="text" value={newSubject} onChange={(e) => setNewSubject(e.target.value)} placeholder={chosen || "assunto (opcional)"} aria-label="Assunto" list="brain-subjects" maxLength={40} className="brain-in" />
        <datalist id="brain-subjects">{names.filter(Boolean).map((n) => <option key={n} value={n} />)}</datalist>
        <button type="submit" className="brain-btn" disabled={text.trim().length < 2}>ANOTAR</button>
      </form>

      <div className="hist-filters">
        <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="buscar nas anotações" aria-label="Buscar nas anotações" />
      </div>
      <div className="brain-subjects" role="group" aria-label="Assuntos">
        <button type="button" className="brain-chip" aria-pressed={chosen === null} onClick={() => setSubject(null)}>Todos</button>
        {(data?.assuntos || []).map((a) => (
          <button key={a.nome || "-"} type="button" className="brain-chip" aria-pressed={chosen === a.nome} onClick={() => setSubject(a.nome)}>
            {a.nome || NO_SUBJECT} <small>{a.notas}</small>
          </button>
        ))}
      </div>
      {msg && <p className="hp-note" role="alert">{msg}</p>}
      {data && notes.length === 0 && <p className="hp-note">{q ? "Nada com essas palavras." : "Nenhuma anotação ainda. Diga: “anota no assunto viagem, comprar adaptador”."}</p>}

      <ul className="hist-list">
        {notes.map((n) => (
          <li key={n.id} className="hist-item">
            <div className="hist-body">
              {edit?.id === n.id ? (
                <div className="hist-filters">
                  <input type="text" value={edit.texto} onChange={(e) => setEdit({ ...edit, texto: e.target.value })} aria-label="Texto da nota" className="brain-in is-wide" />
                  <input type="text" value={edit.assunto} onChange={(e) => setEdit({ ...edit, assunto: e.target.value })} aria-label="Assunto da nota" list="brain-subjects" maxLength={40} className="brain-in" />
                  <button type="button" onClick={() => send(`/api/notas/${n.id}`, "PATCH", { texto: edit.texto, assunto: edit.assunto }, () => setEdit(null))}>SALVAR</button>
                  <button type="button" onClick={() => setEdit(null)}>CANCELAR</button>
                </div>
              ) : <b>{n.texto}</b>}
              <small>{n.assunto || NO_SUBJECT} · {n.quando}</small>
              {(n.relacionadas || []).map((r) => (
                <small key={r.id} className="brain-link">
                  🔗 {r.texto} <i>({linkReason(r)})</i>
                  {r.manual && <button type="button" className="brain-x" onClick={() => send(`/api/notas/${n.id}/ligar`, "POST", { outra: r.id, junto: false })} aria-label={`Soltar a ligação com ${r.texto}`}>✕</button>}
                </small>
              ))}
              {linking === n.id && (
                <select defaultValue="" aria-label="Ligar com qual nota" className="brain-in"
                  onChange={(e) => e.target.value && send(`/api/notas/${n.id}/ligar`, "POST", { outra: Number(e.target.value), junto: true }, () => setLinking(null))}>
                  <option value="">ligar com…</option>
                  {linkable(data.notas, n).map((o) => <option key={o.id} value={o.id}>{o.texto.slice(0, 70)}</option>)}
                </select>
              )}
              <div className="brain-actions">
                <button type="button" onClick={() => setEdit({ id: n.id, texto: n.texto, assunto: n.assunto || "" })}>EDITAR</button>
                <button type="button" onClick={() => setLinking(linking === n.id ? null : n.id)} aria-expanded={linking === n.id}>LIGAR</button>
                <button type="button" onClick={() => (asking === n.id ? send(`/api/notas/${n.id}`, "DELETE", null, () => setAsking(null)) : setAsking(n.id))} onBlur={() => setAsking(null)}>
                  {asking === n.id ? "APAGAR MESMO?" : "APAGAR"}
                </button>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
