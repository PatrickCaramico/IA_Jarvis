import { useEffect, useRef, useState } from "react";
import { highlightItems, itemBox } from "../utils/pdfReader.js";

// V9.6.2: página do PDF desenhada com o pdf.js (antes era o visualizador do navegador num iframe, que não deixa
// marcar o trecho). A página ocupa a largura da janela e o trecho da resposta/marcação fica com um destaque amarelo
// por cima do texto. O pdf.js só carrega quando o leitor abre (import dinâmico: não pesa na central).
let pdfjsPromise = null;
function loadPdfjs() {
  if (!pdfjsPromise) {
    pdfjsPromise = import("pdfjs-dist").then((pdfjs) => {
      pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
      return pdfjs;
    });
  }
  return pdfjsPromise;
}

export default function PdfCanvas({ data, page, quote, onPages, onError }) {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);
  const [doc, setDoc] = useState(null);
  const [boxes, setBoxes] = useState([]);
  const [width, setWidth] = useState(0);

  // carrega o documento (bytes do arquivo anexado ou do livro da biblioteca)
  useEffect(() => {
    if (!data) return undefined;
    let alive = true;
    let task = null;
    loadPdfjs()
      .then((pdfjs) => {
        task = pdfjs.getDocument({ data: new Uint8Array(data.slice(0)) });
        return task.promise;
      })
      .then((pdf) => {
        if (!alive) return;
        setDoc(pdf);
        onPages?.(pdf.numPages);
      })
      .catch((err) => alive && onError?.(`Não consegui mostrar esse PDF (${err?.message || "erro"}).`));
    return () => {
      alive = false;
      task?.destroy?.();
    };
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  // acompanha a largura da janela (redesenha ao redimensionar)
  useEffect(() => {
    const el = wrapRef.current;
    if (!el) return undefined;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // desenha a página e calcula o destaque
  useEffect(() => {
    if (!doc || !width || !canvasRef.current) return undefined;
    let alive = true;
    let render = null;
    (async () => {
      try {
        const n = Math.min(Math.max(1, page || 1), doc.numPages);
        const pg = await doc.getPage(n);
        const base = pg.getViewport({ scale: 1 });
        const scale = Math.max(0.4, (width - 24) / base.width);
        const vp = pg.getViewport({ scale });
        const dpr = Math.min(2, window.devicePixelRatio || 1);
        const canvas = canvasRef.current;
        if (!alive || !canvas) return;
        canvas.width = Math.floor(vp.width * dpr);
        canvas.height = Math.floor(vp.height * dpr);
        canvas.style.width = `${Math.floor(vp.width)}px`;
        canvas.style.height = `${Math.floor(vp.height)}px`;
        const ctx = canvas.getContext("2d");
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        render = pg.render({ canvasContext: ctx, viewport: vp });
        await render.promise;
        if (!alive) return;
        if (quote) {
          const tc = await pg.getTextContent();
          const items = tc.items.filter((it) => typeof it.str === "string");
          const idx = highlightItems(items, quote);
          const out = idx.map((i) => itemBox(items[i], vp.transform, scale));
          if (alive) setBoxes(out);
          if (out.length && wrapRef.current) {
            wrapRef.current.scrollTo({ top: Math.max(0, out[0].top - 120), behavior: "smooth" });
          }
        } else {
          setBoxes([]);
          wrapRef.current?.scrollTo({ top: 0 });
        }
      } catch (err) {
        if (alive && err?.name !== "RenderingCancelledException") onError?.("Não consegui desenhar essa página.");
      }
    })();
    return () => {
      alive = false;
      render?.cancel?.();
    };
  }, [doc, page, quote, width]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="pdfr-canvas-wrap" ref={wrapRef}>
      {!doc && <div className="pdfr-frame is-empty">Abrindo…</div>}
      <div className="pdfr-page" style={{ display: doc ? "block" : "none" }}>
        <canvas ref={canvasRef} />
        {boxes.map((b, i) => (
          <span key={i} className="pdfr-hl" style={{ left: b.left, top: b.top, width: b.width, height: b.height }} />
        ))}
      </div>
    </div>
  );
}
