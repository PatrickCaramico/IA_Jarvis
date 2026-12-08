import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import useEscape from "../hooks/useEscape.js";
import { PDF_IDLE, applyPdfEvent, clampPage, pdfPageUrl, pdfStatusText } from "../utils/pdfReader.js";
import "../pdf-reader.css";

// V9.6.2: LEITOR DE PDF. O usuário anexa um PDF na conversa (📄 na central ou no Modo Desk, ou solta o arquivo na
// tela): a janela mostra o documento no visualizador do próprio navegador e o JARVIS começa a ler em voz alta.
// O texto sai no backend (modules/leitor_pdf.py); a janela acompanha a página e o trecho pelo evento "pdf_leitura".
// No fim da leitura ele fala um resumo e a janela mostra os principais assuntos (✦ RESUMO pede a qualquer hora).
// Por voz: "para de ler", "continua lendo", "lê a página 5", "próxima página", "resume esse PDF".
export default function PdfReader({ api, file, onClose }) {
  const [st, setSt] = useState({ ...PDF_IDLE, nome: (file?.name || "").replace(/\.pdf$/i, "") });
  const [view, setView] = useState(1); // página mostrada no visualizador
  const [mini, setMini] = useState(false);
  const [url, setUrl] = useState("");
  const openedRef = useRef(false);

  useEscape(() => (mini ? onClose() : setMini(true)));

  // o arquivo vira um endereço só desta tela (blob:) e vai para o backend extrair o texto
  useEffect(() => {
    const blob = URL.createObjectURL(file);
    setUrl(blob);
    let alive = true;
    (async () => {
      try {
        const info = await api(`/api/pdf/abrir?nome=${encodeURIComponent(file.name || "documento.pdf")}`, {
          method: "POST", body: file, headers: { "Content-Type": "application/pdf" }, timeout: 60000,
        });
        if (!alive) return;
        openedRef.current = true;
        setSt((s) => ({ ...s, status: "aberto", nome: info.nome, paginas: info.paginas, pagina: 1 }));
        if (info.com_texto > 0) {
          await api("/api/pdf/ler", { method: "POST", body: JSON.stringify({}) }); // começa a ler sozinho
        } else {
          setSt((s) => ({ ...s, status: "erro", erro: "Esse PDF não tem texto para ler (parece feito de imagens). Dá para vê-lo aqui." }));
        }
      } catch (err) {
        if (alive) setSt((s) => ({ ...s, status: "erro", erro: err.message }));
      }
    })();
    return () => {
      alive = false;
      URL.revokeObjectURL(blob);
      if (openedRef.current) api("/api/pdf/fechar", { method: "POST" }).catch(() => {});
    };
  }, [api, file]);

  // a leitura avança: a janela segue a página e mostra o trecho que está sendo lido
  useEffect(() => {
    const on = (e) => {
      setSt((s) => applyPdfEvent(s, e.detail));
      if (e.detail?.status === "lendo" && e.detail.pagina) setView(e.detail.pagina);
    };
    window.addEventListener("jarvis-pdf-leitura", on);
    return () => window.removeEventListener("jarvis-pdf-leitura", on);
  }, []);

  const reading = st.status === "lendo";
  const call = (path, body) => api(path, { method: "POST", body: JSON.stringify(body || {}) })
    .catch((err) => setSt((s) => ({ ...s, status: "erro", erro: err.message })));
  const toggle = () => (reading ? call("/api/pdf/parar").then(() => setSt((s) => ({ ...s, status: "parado" }))) : call("/api/pdf/ler"));
  const go = (page) => {
    const n = clampPage(page, st.paginas);
    setView(n);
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

  if (mini) {
    return createPortal(
      <button type="button" className="pdfr-pill" onClick={() => setMini(false)} title="Abrir o leitor de PDF">
        <span aria-hidden="true">📄</span>
        <b>{st.nome || "PDF"}</b>
        <small>{pdfStatusText(st)}</small>
      </button>,
      document.body,
    );
  }

  return createPortal(
    <div className="pdfr-backdrop" role="dialog" aria-modal="true" aria-label={`Leitor de PDF: ${st.nome}`}>
      <div className="pdfr-win">
        <header className="pdfr-head">
          <span className="pdfr-tag">📄 LEITOR DE PDF</span>
          <div className="pdfr-title">
            <b title={st.nome}>{st.nome || "Documento"}</b>
            <small className={st.status === "erro" ? "is-error" : ""}>{pdfStatusText(st)}</small>
          </div>
          <button type="button" className="pdfr-x" onClick={() => setMini(true)} title="Minimizar (a leitura continua)" aria-label="Minimizar">▁</button>
          <button type="button" className="pdfr-x" onClick={onClose} title="Fechar (Esc duas vezes)" aria-label="Fechar o leitor">✕</button>
        </header>

        <div className="pdfr-body">
          {url ? (
            <iframe key={view} className="pdfr-frame" src={pdfPageUrl(url, view)} title={`PDF ${st.nome}`} />
          ) : <div className="pdfr-frame is-empty">Abrindo…</div>}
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

        <footer className="pdfr-bar">
          <button type="button" className="pdfr-main" onClick={toggle} disabled={st.status === "abrindo" || !st.paginas}>
            {reading ? "❚❚ PAUSAR" : st.status === "fim" ? "↺ LER DE NOVO" : st.status === "parado" ? "▶ CONTINUAR" : "▶ LER"}
          </button>
          <div className="pdfr-pages">
            <button type="button" onClick={() => go(view - 1)} disabled={view <= 1} aria-label="Página anterior">◀</button>
            <label>
              <input type="number" min={1} max={st.paginas || 1} value={view} aria-label="Página"
                onChange={(e) => setView(clampPage(e.target.value, st.paginas))} />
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
          <small className="pdfr-hint">Diga "para de ler", "continua lendo", "lê a página 3" ou "resume esse PDF".</small>
        </footer>
      </div>
    </div>,
    document.body,
  );
}
