import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import useEscape from "../hooks/useEscape.js";
import { API_URL, getJarvisToken } from "../utils/api.js";
import { PDF_IDLE, applyPdfEvent, clampPage, pdfStatusText } from "../utils/pdfReader.js";
import PdfCanvas from "./PdfCanvas.jsx";
import "../pdf-reader.css";

// V9.6.2: LEITOR DE PDF. O usuário anexa um PDF na conversa (📄 na central ou no Modo Desk, ou solta o arquivo na
// tela): a janela mostra o documento e o JARVIS começa a ler em voz alta. O texto sai no backend
// (modules/leitor_pdf.py); a janela acompanha a página e o trecho pelo evento "pdf_leitura".
// No fim da leitura ele fala um resumo e a janela mostra os principais assuntos (✦ RESUMO pede a qualquer hora).
// Por voz: "para de ler", "continua lendo", "lê a página 5", "próxima página", "resume esse PDF".
// V9.6.2 (biblioteca): as páginas são desenhadas com o pdf.js (components/PdfCanvas.jsx) para destacar o trecho
// (o que está sendo lido, a resposta de "no livro, como…?" ou uma marcação). 📚 GUARDAR põe o PDF na biblioteca;
// 🔖 MARCAR marca a página; a lateral mostra os LIVROS e as MARCAÇÕES. `source`: {file} (anexado),
// {livroId, pagina, trecho} (da biblioteca) ou {lista: true, aba} (só a biblioteca, sem documento aberto).
let liveReader = 0; // só o leitor mais recente fecha o PDF no backend ao sair (trocar de livro não fecha o novo)

async function fetchBookFile(id) {
  const token = getJarvisToken();
  const res = await fetch(`${API_URL}/api/biblioteca/${encodeURIComponent(id)}/arquivo`, {
    headers: token ? { "X-Jarvis-Token": token } : {},
  });
  if (!res.ok) throw new Error("Não consegui abrir esse livro da biblioteca.");
  return res.arrayBuffer();
}

export default function PdfReader({ api, source, onClose, onOpenBook, onBook }) {
  const file = source?.file || null;
  const listOnly = Boolean(source?.lista);
  const [st, setSt] = useState({ ...PDF_IDLE, nome: (file?.name || "").replace(/\.pdf$/i, ""), status: listOnly ? "lista" : "abrindo" });
  const [view, setView] = useState(source?.pagina || 1); // página mostrada
  const [quote, setQuote] = useState(source?.trecho || ""); // trecho em destaque (resposta ou marcação)
  const [data, setData] = useState(null); // bytes do PDF para o pdf.js
  const [livroId, setLivroId] = useState(source?.livroId || null);
  const [mini, setMini] = useState(false);
  const [side, setSide] = useState(listOnly ? (source?.aba || "livros") : null);
  const [books, setBooks] = useState([]);
  const [marks, setMarks] = useState([]);
  const [confirmDel, setConfirmDel] = useState("");
  const [markForm, setMarkForm] = useState(null); // rótulo da marcação sendo feita
  const [flash, setFlash] = useState("");
  const openedRef = useRef(false);

  useEscape(() => (mini ? onClose() : setMini(true)));

  const fail = useCallback((msg) => setSt((s) => ({ ...s, status: "erro", erro: msg })), []);
  const say = (msg) => {
    setFlash(msg);
    window.setTimeout(() => setFlash(""), 3500);
  };

  // abre: o arquivo anexado vai para o backend extrair o texto; o livro da biblioteca já está lá
  useEffect(() => {
    if (listOnly) return undefined;
    const me = ++liveReader;
    let alive = true;
    (async () => {
      try {
        let info;
        if (file) {
          file.arrayBuffer().then((buf) => alive && setData(buf)).catch(() => {});
          info = await api(`/api/pdf/abrir?nome=${encodeURIComponent(file.name || "documento.pdf")}`, {
            method: "POST", body: file, headers: { "Content-Type": "application/pdf" }, timeout: 60000,
          });
        } else {
          info = await api(`/api/biblioteca/${encodeURIComponent(source.livroId)}/abrir`, {
            method: "POST", body: JSON.stringify({ pagina: source.pagina || 1 }), timeout: 30000,
          });
          fetchBookFile(source.livroId).then((buf) => alive && setData(buf)).catch((err) => alive && fail(err.message));
        }
        if (!alive) return;
        openedRef.current = true;
        if (info.livro_id) setLivroId(info.livro_id);
        setSt((s) => ({ ...s, status: "aberto", nome: info.nome, paginas: info.paginas, pagina: info.pagina || 1 }));
        if (!file) return; // da biblioteca: mostra a página (com o trecho), sem começar a ler
        if (info.com_texto > 0) {
          await api("/api/pdf/ler", { method: "POST", body: JSON.stringify({}) }); // começa a ler sozinho
        } else {
          fail("Esse PDF não tem texto para ler (parece feito de imagens). Dá para vê-lo aqui.");
        }
      } catch (err) {
        if (alive) fail(err.message);
      }
    })();
    return () => {
      alive = false;
      window.setTimeout(() => {
        if (liveReader === me && openedRef.current) api("/api/pdf/fechar", { method: "POST" }).catch(() => {});
      }, 0);
    };
  }, [api, file, source?.livroId, listOnly]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (livroId) onBook?.(livroId);
  }, [livroId]); // eslint-disable-line react-hooks/exhaustive-deps

  // a leitura avança: a janela segue a página e destaca o trecho que está sendo lido
  useEffect(() => {
    const on = (e) => {
      setSt((s) => applyPdfEvent(s, e.detail));
      if (e.detail?.status === "lendo" && e.detail.pagina) setView(e.detail.pagina);
    };
    window.addEventListener("jarvis-pdf-leitura", on);
    return () => window.removeEventListener("jarvis-pdf-leitura", on);
  }, []);

  // "no livro, como…?" com este livro já aberto: vai para a página e destaca a resposta
  useEffect(() => {
    const on = (e) => {
      const d = e.detail || {};
      if (d.livro_id && d.livro_id === livroId) {
        setMini(false);
        setView(d.pagina || 1);
        setQuote(d.trecho || "");
      }
    };
    window.addEventListener("jarvis-pdf-ir", on);
    return () => window.removeEventListener("jarvis-pdf-ir", on);
  }, [livroId]);

  // lateral: livros e marcações (recarrega quando a biblioteca muda, inclusive por voz)
  const loadSide = useCallback(async () => {
    try {
      const [b, m] = await Promise.all([api("/api/biblioteca"), api("/api/biblioteca/marcacoes")]);
      setBooks(b.livros || []);
      setMarks(m.marcacoes || []);
    } catch {
      /* a lateral é extra: sem ela o leitor segue funcionando */
    }
  }, [api]);
  useEffect(() => {
    if (side) loadSide();
  }, [side, loadSide]);
  useEffect(() => {
    const on = (e) => {
      if (e.detail?.type === "biblioteca_abrir") {
        setMini(false);
        setSide(e.detail.aba === "marcacoes" ? "marcacoes" : "livros");
      }
      // guardado por voz ("guarda esse PDF", ou na hora de uma pergunta): a janela passa a saber que está na biblioteca
      if (!listOnly && e.detail?.type === "biblioteca_mudou") {
        api("/api/pdf/estado").then((s) => s.livro_id && setLivroId(s.livro_id)).catch(() => {});
      }
      loadSide();
    };
    window.addEventListener("jarvis-biblioteca", on);
    return () => window.removeEventListener("jarvis-biblioteca", on);
  }, [loadSide, api, listOnly]);

  const reading = st.status === "lendo";
  const call = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) }).catch((err) => fail(err.message));
  const toggle = () => (reading ? call("/api/pdf/parar").then(() => setSt((s) => ({ ...s, status: "parado" }))) : call("/api/pdf/ler"));
  const go = (page) => {
    const n = clampPage(page, st.paginas);
    setView(n);
    setQuote("");
    if (reading) call("/api/pdf/ler", { pagina: n });
  };
  const readHere = () => call("/api/pdf/ler", { pagina: view });
  // ✦ RESUMO: os principais assuntos (o mesmo que ele fala no fim da leitura)
  const [summing, setSumming] = useState(false);
  const [showSum, setShowSum] = useState(true);
  const askSummary = async () => {
    setShowSum(true);
    if (st.resumo) return;
    setSumming(true);
    try {
      const r = await api("/api/pdf/resumo", { method: "POST", timeout: 60000 });
      setSt((s) => applyPdfEvent(s, { type: "pdf_resumo", ...r }));
    } catch (err) {
      setSt((s) => ({ ...s, status: s.status === "lendo" ? s.status : "erro", erro: err.message }));
    } finally {
      setSumming(false);
    }
  };

  const save = async () => {
    try {
      const r = await api("/api/biblioteca/guardar", { method: "POST", timeout: 30000 });
      setLivroId(r.livro.id);
      say(r.novo ? "Guardado na biblioteca." : "Já estava na biblioteca.");
      if (side) loadSide();
    } catch (err) {
      say(err.message);
    }
  };
  const highlight = reading && st.pagina === view ? st.trecho : quote;
  const saveMark = async () => {
    try {
      let id = livroId;
      if (!id) {
        const r = await api("/api/biblioteca/guardar", { method: "POST", timeout: 30000 });
        id = r.livro.id;
        setLivroId(id);
      }
      await api("/api/biblioteca/marcacoes", {
        method: "POST", body: JSON.stringify({ livro_id: id, pagina: view, trecho: highlight || "", rotulo: markForm || "" }),
      });
      setMarkForm(null);
      say(`Página ${view} marcada.`);
      loadSide();
    } catch (err) {
      say(err.message);
    }
  };
  const openMark = (m) => {
    if (m.livro_id === livroId) {
      setView(m.pagina);
      setQuote(m.trecho || "");
    } else {
      onOpenBook?.(m.livro_id, m.pagina, m.trecho || "");
    }
  };
  const remove = async (kind, id) => {
    if (confirmDel !== `${kind}:${id}`) {
      setConfirmDel(`${kind}:${id}`); // segundo clique confirma (apagar não tem volta)
      return;
    }
    setConfirmDel("");
    try {
      await api(kind === "livro" ? `/api/biblioteca/${id}` : `/api/biblioteca/marcacoes/${id}`, { method: "DELETE" });
      if (kind === "livro" && id === livroId) onClose();
      else loadSide();
    } catch (err) {
      say(err.message);
    }
  };

  const title = st.nome || (listOnly ? "Biblioteca" : "Documento");
  if (mini) {
    return createPortal(
      <button type="button" className="pdfr-pill" onClick={() => setMini(false)} title="Abrir o leitor de PDF">
        <span aria-hidden="true">📄</span>
        <b>{title}</b>
        <small>{listOnly ? "biblioteca" : pdfStatusText(st)}</small>
      </button>,
      document.body,
    );
  }

  const shownMarks = livroId ? marks.filter((m) => m.livro_id === livroId) : marks;
  return createPortal(
    <div className="pdfr-backdrop" role="dialog" aria-modal="true" aria-label={`Leitor de PDF: ${title}`}>
      <div className="pdfr-win">
        <header className="pdfr-head">
          <span className="pdfr-tag">{listOnly ? "📚 BIBLIOTECA" : "📄 LEITOR DE PDF"}</span>
          <div className="pdfr-title">
            <b title={title}>{title}</b>
            <small className={st.status === "erro" ? "is-error" : ""}>
              {listOnly ? "Escolha um livro ao lado" : pdfStatusText(st)}{livroId && !listOnly ? " · na biblioteca" : ""}
            </small>
          </div>
          <button type="button" className={`pdfr-x pdfr-sidebtn${side ? " is-on" : ""}`} onClick={() => setSide(side ? null : "livros")}
            title="Livros e marcações" aria-label="Mostrar a biblioteca">📚</button>
          <button type="button" className="pdfr-x" onClick={() => setMini(true)} title="Minimizar (a leitura continua)" aria-label="Minimizar">▁</button>
          <button type="button" className="pdfr-x" onClick={onClose} title="Fechar (Esc duas vezes)" aria-label="Fechar o leitor">✕</button>
        </header>

        <div className="pdfr-main-area">
          <div className="pdfr-body">
            {listOnly ? (
              <div className="pdfr-frame is-empty">Escolha um livro na lista para abrir.</div>
            ) : (
              <PdfCanvas data={data} page={view} quote={highlight} onError={fail}
                onPages={(n) => setSt((s) => ({ ...s, paginas: s.paginas || n }))} />
            )}
          </div>
          {side && (
            <aside className="pdfr-side" aria-label="Biblioteca">
              <div className="pdfr-tabs" role="tablist">
                <button type="button" role="tab" aria-selected={side === "livros"} className={side === "livros" ? "is-on" : ""}
                  onClick={() => setSide("livros")}>📚 LIVROS</button>
                <button type="button" role="tab" aria-selected={side === "marcacoes"} className={side === "marcacoes" ? "is-on" : ""}
                  onClick={() => setSide("marcacoes")}>🔖 MARCAÇÕES</button>
              </div>
              {side === "livros" ? (
                <ul className="pdfr-list">
                  {books.length === 0 && <li className="pdfr-empty">Nenhum livro ainda. Abra um PDF e toque em 📚 GUARDAR.</li>}
                  {books.map((b) => (
                    <li key={b.id} className={b.id === livroId ? "is-current" : ""}>
                      <button type="button" className="pdfr-item" onClick={() => (b.id === livroId ? null : onOpenBook?.(b.id, 1, ""))}>
                        <b>{b.nome}</b><small>{b.paginas} páginas</small>
                      </button>
                      <button type="button" className="pdfr-del" onClick={() => remove("livro", b.id)}
                        title="Tirar da biblioteca">{confirmDel === `livro:${b.id}` ? "APAGAR?" : "✕"}</button>
                    </li>
                  ))}
                </ul>
              ) : (
                <ul className="pdfr-list">
                  {shownMarks.length === 0 && <li className="pdfr-empty">Sem marcações{livroId ? " neste livro" : ""}. Use 🔖 MARCAR ou diga "marca isso".</li>}
                  {shownMarks.map((m) => (
                    <li key={m.id}>
                      <button type="button" className="pdfr-item" onClick={() => openMark(m)}>
                        <b>{m.rotulo || `Página ${m.pagina}`}</b>
                        <small>{livroId ? "" : `${m.nome} · `}p. {m.pagina}{m.trecho ? ` · ${m.trecho.slice(0, 70)}` : ""}</small>
                      </button>
                      <button type="button" className="pdfr-del" onClick={() => remove("marca", m.id)}
                        title="Apagar a marcação">{confirmDel === `marca:${m.id}` ? "APAGAR?" : "✕"}</button>
                    </li>
                  ))}
                </ul>
              )}
              <small className="pdfr-side-hint">Pergunte: "no livro, como funciona…?" ou "cria um personagem com base no livro".</small>
            </aside>
          )}
        </div>

        {st.resumo && showSum && (
          <section className="pdfr-sum" aria-label="Resumo do documento">
            <header><span>✦ RESUMO</span><button type="button" onClick={() => setShowSum(false)} aria-label="Esconder o resumo">✕</button></header>
            {st.resumo.texto && <p>{st.resumo.texto}</p>}
            {st.resumo.assuntos.length > 0 && (
              <ol>{st.resumo.assuntos.map((a) => <li key={a}>{a}</li>)}</ol>
            )}
          </section>
        )}
        {st.trecho && reading && (
          <p className="pdfr-now" aria-live="polite"><span>LENDO AGORA</span>{st.trecho}</p>
        )}
        {flash && <p className="pdfr-flash" role="status">{flash}</p>}

        {!listOnly && (
          <footer className="pdfr-bar">
            <button type="button" className="pdfr-main" onClick={toggle} disabled={st.status === "abrindo" || !st.paginas}>
              {reading ? "❚❚ PAUSAR" : st.status === "fim" ? "↺ LER DE NOVO" : st.status === "parado" ? "▶ CONTINUAR" : "▶ LER"}
            </button>
            <div className="pdfr-pages">
              <button type="button" onClick={() => go(view - 1)} disabled={view <= 1} aria-label="Página anterior">◀</button>
              <label>
                <input type="number" min={1} max={st.paginas || 1} value={view} aria-label="Página"
                  onChange={(e) => { setView(clampPage(e.target.value, st.paginas)); setQuote(""); }} />
                <span>de {st.paginas || "…"}</span>
              </label>
              <button type="button" onClick={() => go(view + 1)} disabled={view >= st.paginas} aria-label="Próxima página">▶</button>
            </div>
            {!reading && st.paginas > 0 && view !== st.pagina && (
              <button type="button" className="pdfr-soft" onClick={readHere}>LER DESTA PÁGINA</button>
            )}
            <button type="button" className="pdfr-soft" onClick={askSummary} disabled={summing || !st.paginas}>
              {summing ? "RESUMINDO…" : "✦ RESUMO"}
            </button>
            {!livroId && st.paginas > 0 && (
              <button type="button" className="pdfr-soft" onClick={save} title="Guardar para perguntar e criar com base nele depois">📚 GUARDAR</button>
            )}
            {markForm === null ? (
              <button type="button" className="pdfr-soft" onClick={() => setMarkForm("")} disabled={!st.paginas}>🔖 MARCAR</button>
            ) : (
              <form className="pdfr-markform" onSubmit={(e) => { e.preventDefault(); saveMark(); }}>
                <input autoFocus value={markForm} maxLength={80} placeholder={`Rótulo da página ${view} (opcional)`}
                  onChange={(e) => setMarkForm(e.target.value)} aria-label="Rótulo da marcação" />
                <button type="submit" className="pdfr-soft">OK</button>
                <button type="button" className="pdfr-soft" onClick={() => setMarkForm(null)} aria-label="Cancelar">✕</button>
              </form>
            )}
            <small className="pdfr-hint">Diga "para de ler", "lê a página 3", "no livro, como…?" ou "marca isso".</small>
          </footer>
        )}
      </div>
    </div>,
    document.body,
  );
}
