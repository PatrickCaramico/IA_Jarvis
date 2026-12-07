import { useCallback, useEffect, useRef, useState } from "react";
import { soundManager } from "../utils/soundEffects.js";
import { kicker, pickLayout, sourceChips } from "../utils/answerCard.js";
import "../consulta.css";

/**
 * Cartão de consulta do J.A.R.V.I.S. (resposta de pesquisa e de pergunta de conhecimento).
 * V9.6.2: a resposta vem primeiro, grande, e o formato acompanha o que ela é (número em destaque, passos,
 * lista, tabela de comparação, foto de pessoa ou lugar). Fontes viram chips pequenos com o ícone do site.
 * Antes: categoria, "Resposta estruturada pelo núcleo do JARVIS", "01 · 1 tópicos sintetizados · 2 FONTES ·
 * VERIFICADO" e só então a resposta, pequena, igual para qualquer pergunta. Regras em utils/answerCard.js.
 */
// V6.5.6: sem nenhum toque/rolagem/tecla, a janela fecha sozinha depois deste tempo (com o JARVIS
// calado). Qualquer interação recomeça a contagem; tocar na contagem fixa a janela.
export const AUTO_CLOSE_MS = 25000;

// V9.6.2: foto de pessoa ou lugar pela Wikipédia (resumo público, com prazo). Sem foto, o cartão segue sem ela.
function useWikiImage(subject, given) {
  const [img, setImg] = useState(given || "");
  useEffect(() => {
    if (given || !subject) return undefined;
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 4000);
    fetch(`https://pt.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(subject.replace(/\s+/g, "_"))}`, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => {
        if (j && j.type !== "disambiguation" && j.thumbnail?.source) setImg(j.thumbnail.source);
      })
      .catch(() => { /* sem internet ou sem página: fica sem foto */ })
      .finally(() => clearTimeout(timer));
    return () => { clearTimeout(timer); ctrl.abort(); };
  }, [subject, given]);
  return img;
}

function SourceChip({ chip }) {
  const [iconOk, setIconOk] = useState(Boolean(chip.icon));
  const Tag = chip.url ? "a" : "span";
  return (
    <Tag className="acd-src" {...(chip.url ? { href: chip.url, target: "_blank", rel: "noreferrer" } : {})} title={chip.title}>
      {iconOk ? (
        <img src={chip.icon} alt="" width="14" height="14" loading="lazy" referrerPolicy="no-referrer" onError={() => setIconOk(false)} />
      ) : (
        <i aria-hidden="true">{chip.initial}</i>
      )}
      <span>{chip.label}</span>
    </Tag>
  );
}

function Body({ view, image }) {
  const { kind, answer, bullets } = view;
  const extra = bullets.length > 0 && (
    <ul className="acd-points">
      {bullets.slice(0, 4).map((b, i) => <li key={i}>{b}</li>)}
    </ul>
  );
  if (kind === "fact") {
    return (
      <>
        <p className="acd-figure">{view.figure}</p>
        <p className="acd-answer is-sub">{answer}</p>
        {extra}
      </>
    );
  }
  if (kind === "metrics") {
    return (
      <>
        {answer && <p className="acd-answer is-sub">{answer}</p>}
        <ol className="acd-metrics">
          {view.metrics.map((m, i) => {
            const pct = Math.max(0, Math.min(100, parseFloat(String(m.value).replace(",", ".")) || 0));
            return (
              <li key={i}>
                <span className="acd-bar" style={{ transform: `scaleX(${pct / 100})` }} aria-hidden="true" />
                <span className="acd-m-name"><b>{m.name}</b>{m.tag && <em>{m.tag}</em>}{(m.status || m.count) && <small>{[m.status, m.count].filter(Boolean).join(" · ")}</small>}</span>
                <span className="acd-m-value">{m.value}</span>
              </li>
            );
          })}
        </ol>
        {extra}
      </>
    );
  }
  if (kind === "table") {
    const { head, rows } = view.table;
    return (
      <>
        {answer && <p className="acd-answer is-sub">{answer}</p>}
        <div className="acd-table-wrap">
          <table className="acd-table">
            {head.some(Boolean) && (
              <thead><tr><th aria-label="Item" />{head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
            )}
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}><th scope="row">{r.label}</th>{r.cells.map((c, j) => <td key={j}>{c}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      </>
    );
  }
  if (kind === "steps" || kind === "list") {
    const List = kind === "steps" ? "ol" : "ul";
    return (
      <>
        {answer && <p className="acd-answer is-sub">{answer}</p>}
        <List className={`acd-list${kind === "steps" ? " is-steps" : ""}`}>
          {bullets.map((b, i) => <li key={i}><span>{b}</span></li>)}
        </List>
      </>
    );
  }
  if (kind === "profile") {
    return (
      <div className={`acd-profile${image ? " has-img" : ""}`}>
        {image && <img className="acd-photo" src={image} alt="" loading="lazy" referrerPolicy="no-referrer" />}
        <div>
          <p className="acd-answer">{answer}</p>
          {extra}
        </div>
      </div>
    );
  }
  return (
    <>
      <p className="acd-answer">{answer}</p>
      {extra}
    </>
  );
}

export default function DeepSearchModal({ data, onClose, onDeepSearch, holdOpen = false, autoCloseMs = AUTO_CLOSE_MS }) {
  useEffect(() => {
    soundManager.playSuccess();
  }, []);

  const [pinned, setPinned] = useState(false);
  const [left, setLeft] = useState(autoCloseMs);
  const deadline = useRef(Date.now() + autoCloseMs);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const touch = useCallback(() => {
    deadline.current = Date.now() + autoCloseMs;
    setLeft(autoCloseMs);
  }, [autoCloseMs]);

  // enquanto o JARVIS fala, a contagem fica parada (recomeça cheia quando ele termina)
  useEffect(() => {
    if (holdOpen) touch();
  }, [holdOpen, touch]);

  useEffect(() => {
    if (!data || pinned || !autoCloseMs) return undefined;
    const t = setInterval(() => {
      if (holdOpen || document.hidden) {
        deadline.current = Date.now() + autoCloseMs;
        setLeft(autoCloseMs);
        return;
      }
      const ms = deadline.current - Date.now();
      setLeft(Math.max(0, ms));
      if (ms <= 0) {
        clearInterval(t);
        closeRef.current?.();
      }
    }, 250);
    return () => clearInterval(t);
  }, [data, pinned, holdOpen, autoCloseMs]);

  // Esc fecha
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") closeRef.current?.(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const view = data ? pickLayout(data) : null;
  const image = useWikiImage(view?.kind === "profile" ? view.subject : "", view?.image);
  if (!data || !view) return null;

  const title = data.title || data.query || "Consulta";
  const chips = sourceChips(data.sources);
  const timed = autoCloseMs > 0;

  return (
    <div className="dsm-overlay acd-overlay" onClick={(e) => { if (e.target === e.currentTarget) onClose?.(); }}>
      <article
        onPointerDown={touch}
        onPointerMove={touch}
        onWheel={touch}
        onScroll={touch}
        onKeyDown={touch}
        onTouchStart={touch}
        className={`dsm-card acd is-${view.kind}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby="acd-title"
        data-kind={view.kind}
        data-testid="answer-card"
      >
        {/* tempo até fechar sozinha: uma linha fina no alto (transform, não largura) */}
        {timed && !pinned && (
          <span className="acd-timer" aria-hidden="true" style={{ transform: `scaleX(${left / autoCloseMs})` }} />
        )}
        <header className="acd-head">
          <span className="acd-kicker">{kicker(data, chips.length)}</span>
          <span className="acd-actions">
            {timed && (
              <button
                type="button"
                className={`acd-pin${pinned ? " is-on" : ""}`}
                onClick={() => setPinned((v) => !v)}
                aria-pressed={pinned}
                title={pinned ? "Volta a fechar sozinha quando parada" : "Manter aberta"}
              >
                {pinned ? "Fixada" : holdOpen ? "Lendo…" : `${Math.ceil(left / 1000)}s`}
              </button>
            )}
            <button type="button" className="acd-x" onClick={onClose} aria-label="Fechar" title="Fechar (Esc)">✕</button>
          </span>
        </header>

        <h2 id="acd-title" className="acd-title">{title}</h2>
        <Body view={view} image={image} />

        {(chips.length > 0 || onDeepSearch) && (
          <footer className="acd-foot">
            {chips.length > 0 && (
              <nav className="acd-sources" aria-label="Fontes">
                {chips.map((c, i) => <SourceChip key={`${c.label}-${i}`} chip={c} />)}
              </nav>
            )}
            {onDeepSearch && (
              <button
                type="button"
                className="acd-deep"
                onClick={() => onDeepSearch(data.title || data.query || "")}
                title="Pesquisar a fundo, com mais fontes"
              >
                ✦ Aprofundar
              </button>
            )}
          </footer>
        )}
      </article>
    </div>
  );
}
