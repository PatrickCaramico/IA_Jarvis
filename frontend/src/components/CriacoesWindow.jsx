import { useCallback, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import useEscape from "../hooks/useEscape.js";
import { creationText, shortWhen } from "../utils/pdfReader.js";
import "../pdf-reader.css";

// V9.6.2: CRIAÇÕES. O que o JARVIS cria com base num livro da biblioteca ("cria um personagem com base no livro de
// RPG"): seções, as páginas do livro que ele usou (tocar abre o livro ali) e as versões. "Melhora o personagem" /
// "muda a classe para mago" (por voz ou no campo daqui) gera uma versão nova; as antigas ficam e dá para voltar.
// Feito em modules/biblioteca_pdf.py (create / improve / set_version), avisado pelo evento "pdf_criacao".
export default function CriacoesWindow({ api, initial, onClose, onOpenBook }) {
  const [items, setItems] = useState(initial ? [initial] : []);
  const [selId, setSelId] = useState(initial?.id || null);
  const [viewIdx, setViewIdx] = useState(null); // versão olhada (null = a atual)
  const [ask, setAsk] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [confirmDel, setConfirmDel] = useState(false);

  useEscape(onClose);

  const load = useCallback(async () => {
    try {
      const r = await api("/api/biblioteca/criacoes");
      setItems(r.criacoes || []);
      setSelId((cur) => cur || r.criacoes?.[0]?.id || null);
    } catch (err) {
      setMsg(err.message);
    }
  }, [api]);
  useEffect(() => {
    load();
  }, [load]);

  // criação nova ou mudada por voz enquanto a janela está aberta
  useEffect(() => {
    const on = (e) => {
      const c = e.detail?.criacao;
      if (!c) return;
      setItems((list) => [c, ...list.filter((x) => x.id !== c.id)]);
      setSelId(c.id);
      setViewIdx(null);
    };
    window.addEventListener("jarvis-criacao", on);
    return () => window.removeEventListener("jarvis-criacao", on);
  }, []);

  const sel = items.find((c) => c.id === selId) || items[0] || null;
  const idx = sel ? (viewIdx ?? sel.atual ?? sel.versoes.length - 1) : 0;
  const ver = sel?.versoes?.[idx] || null;
  const replace = (c) => setItems((list) => list.map((x) => (x.id === c.id ? c : x)));

  const change = async (e) => {
    e?.preventDefault();
    if (!sel || ask.trim().length < 2 || busy) return;
    setBusy(true);
    setMsg("Aplicando a mudança…");
    try {
      const r = await api(`/api/biblioteca/criacoes/${sel.id}/mudar`, { method: "POST", body: JSON.stringify({ pedido: ask.trim() }), timeout: 110000 });
      replace(r.criacao);
      setViewIdx(null);
      setAsk("");
      setMsg(`Versão ${r.criacao.versoes.length} pronta. As anteriores continuam guardadas.`);
    } catch (err) {
      setMsg(err.message);
    } finally {
      setBusy(false);
    }
  };
  const restore = async () => {
    try {
      const r = await api(`/api/biblioteca/criacoes/${sel.id}/versao`, { method: "POST", body: JSON.stringify({ indice: idx }) });
      replace(r.criacao);
      setViewIdx(null);
      setMsg(`Voltei para a versão ${idx + 1}.`);
    } catch (err) {
      setMsg(err.message);
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(creationText(ver, sel?.nome_livro));
      setMsg("Copiado.");
    } catch {
      setMsg("Não consegui copiar.");
    }
  };
  const remove = async () => {
    if (!confirmDel) {
      setConfirmDel(true); // segundo clique confirma (apagar não tem volta)
      return;
    }
    setConfirmDel(false);
    try {
      await api(`/api/biblioteca/criacoes/${sel.id}`, { method: "DELETE" });
      setItems((list) => list.filter((x) => x.id !== sel.id));
      setSelId(null);
      setViewIdx(null);
    } catch (err) {
      setMsg(err.message);
    }
  };

  return createPortal(
    <div className="pdfr-backdrop" role="dialog" aria-modal="true" aria-label="Criações">
      <div className="pdfr-win crc-win">
        <header className="pdfr-head">
          <span className="pdfr-tag">✦ CRIAÇÕES</span>
          <div className="pdfr-title">
            <b>{ver?.titulo || "Criações"}</b>
            <small>{sel ? `${ver?.tipo || "criação"} · com base em ${sel.nome_livro}` : "Diga: cria um personagem com base no livro"}</small>
          </div>
          <button type="button" className="pdfr-x" onClick={onClose} title="Fechar (Esc)" aria-label="Fechar">✕</button>
        </header>

        <div className="pdfr-main-area">
          <aside className="pdfr-side crc-list" aria-label="Lista de criações">
            <ul className="pdfr-list">
              {items.length === 0 && <li className="pdfr-empty">Nada criado ainda.</li>}
              {items.map((c) => {
                const cur = c.versoes[c.atual ?? c.versoes.length - 1];
                return (
                  <li key={c.id} className={c.id === sel?.id ? "is-current" : ""}>
                    <button type="button" className="pdfr-item" onClick={() => { setSelId(c.id); setViewIdx(null); setConfirmDel(false); }}>
                      <b>{cur?.titulo}</b><small>{cur?.tipo} · {c.versoes.length} {c.versoes.length === 1 ? "versão" : "versões"}</small>
                    </button>
                  </li>
                );
              })}
            </ul>
          </aside>

          <div className="crc-body">
            {ver ? (
              <>
                <div className="crc-versions" role="tablist" aria-label="Versões">
                  {sel.versoes.map((v, i) => (
                    <button key={v.em + i} type="button" role="tab" aria-selected={i === idx}
                      className={`${i === idx ? "is-on" : ""}${i === sel.atual ? " is-current" : ""}`}
                      onClick={() => setViewIdx(i)} title={v.pedido}>
                      v{i + 1}<small>{shortWhen(v.em)}</small>
                    </button>
                  ))}
                  {idx !== sel.atual && <button type="button" className="pdfr-soft crc-restore" onClick={restore}>↺ VOLTAR A ESTA</button>}
                </div>
                {ver.resumo && <p className="crc-summary">{ver.resumo}</p>}
                {ver.pedido && <p className="crc-asked">Pedido: “{ver.pedido}”</p>}
                {ver.secoes.map((s, i) => (
                  <section key={i} className="crc-sec">
                    <h4>{s.titulo}</h4>
                    <p>{s.texto}</p>
                  </section>
                ))}
                {ver.paginas?.length > 0 && (
                  <div className="crc-pages">
                    <span>PÁGINAS USADAS</span>
                    {ver.paginas.map((p) => (
                      <button key={p} type="button" onClick={() => onOpenBook?.(sel.livro_id, p, "")} title={`Abrir ${sel.nome_livro} na página ${p}`}>p. {p}</button>
                    ))}
                  </div>
                )}
              </>
            ) : <div className="pdfr-frame is-empty">Escolha uma criação.</div>}
          </div>
        </div>

        {msg && <p className="pdfr-flash" role="status">{msg}</p>}
        {sel && (
          <footer className="pdfr-bar">
            <form className="crc-ask" onSubmit={change}>
              <input value={ask} onChange={(e) => setAsk(e.target.value)} maxLength={500} disabled={busy}
                placeholder='Peça uma mudança: "muda a classe para mago", "melhora a história"…' aria-label="Pedir uma mudança" />
              <button type="submit" className="pdfr-main" disabled={busy || ask.trim().length < 2}>{busy ? "CRIANDO…" : "✦ NOVA VERSÃO"}</button>
            </form>
            <button type="button" className="pdfr-soft" onClick={copy}>COPIAR</button>
            <button type="button" className="pdfr-soft" onClick={remove}>{confirmDel ? "APAGAR MESMO?" : "APAGAR"}</button>
          </footer>
        )}
      </div>
    </div>,
    document.body,
  );
}
