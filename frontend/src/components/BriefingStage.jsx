import { useEffect, useLayoutEffect, useRef, useState } from "react";
import BriefingCard, { ReadinessPanel } from "./BriefingCard.jsx";
import { autoCloseIn, closeFocus, closeTile, daySummary, ordemDosAssuntos, speechMs } from "../utils/briefingClose.js";
import { textoDaPausa } from "../utils/briefingEstado.js";
import { dayColumns, newsGroups, splitCards } from "../utils/newsRadar.js";
import { ROW_GAP, focusModel, rowItemWidth, rowOffset } from "../utils/briefingFocus.js";

/**
 * V4.3: palco do briefing "bom dia" / "boa noite" no centro da central.
 * - running: caixa de abertura, abas com barra de progresso própria, card do assunto falado,
 *   pilha dos cards já falados, legenda do que o JARVIS está dizendo e o botão PRÓXIMO ▸.
 * - done ("Em espera"): fileira de cards (clique amplia, ✕ esconde), "Gerenciar HUD" para
 *   reexibir os escondidos e a prontidão no canto esquerdo.
 * O estado vem dos eventos briefing_start / briefing_step / briefing_end (App.jsx).
 */

const HIDDEN_KEY = "jarvis_briefing_hidden";

// Frases curtas que abrem as telas (mesma lista de backend/modules/briefing_topics.py)
export const VOICE_HINTS = [
  { say: "bom dia", icon: "☀" },
  { say: "boa tarde", icon: "◐" }, // V6.5
  { say: "boa noite", icon: "☾" },
  { say: "notícias", icon: "◉" },
  { say: "notificações", icon: "◔" },
  { say: "e-mails", icon: "✉" },
  { say: "agenda", icon: "▦" },
  { say: "clima", icon: "☁" },
  { say: "tarefas", icon: "☑" },
  { say: "comandos", icon: "◎" },
];

// V6.5.5: no app do celular, dá para fixar um comando da faixa DIGA como ícone na tela inicial
function canPinShortcut() {
  try {
    return Boolean(window.JarvisApp?.canPinShortcut?.());
  } catch {
    return false;
  }
}

/** Faixa "DIGA:" com as frases. Clicar numa delas envia o comando como se você tivesse falado. */
export function VoiceHints({ onSay, exclude = [], compact = false }) {
  const hints = VOICE_HINTS.filter((h) => !exclude.includes(h.say));
  const [pinMode, setPinMode] = useState(false);
  const [pinNote, setPinNote] = useState("");
  const [canPin] = useState(canPinShortcut);
  useEffect(() => {
    if (!pinNote) return undefined;
    const t = setTimeout(() => setPinNote(""), 4000);
    return () => clearTimeout(t);
  }, [pinNote]);

  const pin = (h) => {
    setPinMode(false);
    const label = h.say.charAt(0).toUpperCase() + h.say.slice(1);
    let ok = false;
    try {
      ok = Boolean(window.JarvisApp?.pinShortcut?.(label, h.say));
    } catch {
      ok = false;
    }
    setPinNote(ok ? `Confirme no Android para pôr "${label}" na tela inicial.` : "Este celular não deixou criar o atalho.");
  };

  return (
    <div className={`bf-hints${compact ? " is-compact" : ""}${pinMode ? " is-pinning" : ""}`} aria-label="Comandos de voz">
      <span className="bf-hints-label">{pinMode ? "TOQUE NO COMANDO PARA FIXAR" : "DIGA"}</span>
      {hints.map((h) => (
        <button
          key={h.say}
          type="button"
          className="bf-hint"
          onClick={() => {
            if (pinMode) {
              pin(h);
              return;
            }
            // V6.5: tocar em "notícias" abre a janela de notícias (falar "notícias" continua lendo o resumo)
            if (h.say === "notícias") {
              window.dispatchEvent(new CustomEvent("jarvis-open-news"));
              return;
            }
            if (onSay) onSay(h.say);
          }}
          title={`Fale "${h.say}" ou clique`}
          disabled={!onSay}
        >
          <i aria-hidden="true">{h.icon}</i>"{h.say}"
        </button>
      ))}
      {/* V9.4.2: 📜 logs na faixa de dicas: abre a janela com os registros e erros do JARVIS */}
      {!compact && !pinMode && (
        <button type="button" className="bf-hint bf-logs" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-logs"))}
          title="Ver os registros e erros do JARVIS">
          <i aria-hidden="true">📜</i>logs
        </button>
      )}
      {/* V9.6.2: 💡 bloco de ideias também aqui (antes só no painel CONTROLES › Anotar e lembrar) */}
      {!compact && !pinMode && (
        <button type="button" className="bf-hint bf-logs bf-ideas" onClick={() => window.dispatchEvent(new CustomEvent("jarvis-open-ideas"))}
          title="Abrir o bloco de ideias (rascunhos e projetos)">
          <i aria-hidden="true">💡</i>ideias
        </button>
      )}
      {canPin && (
        <button
          type="button"
          className={`bf-hint bf-pin${pinMode ? " is-on" : ""}`}
          onClick={() => setPinMode((v) => !v)}
          aria-pressed={pinMode}
          title="Pôr um comando como ícone na tela inicial do celular"
        >
          <i aria-hidden="true">📌</i>{pinMode ? "cancelar" : "fixar na tela inicial"}
        </button>
      )}
      {pinNote && <span className="bf-pin-note" role="status">{pinNote}</span>}
    </div>
  );
}

// Notícias se distinguem pelo tema; os outros cards, pelo rótulo (o título muda a cada dia)
const cardKey = (c) => (c.kind === "news" ? `news:${c.title}` : c.label);

function loadHidden() {
  try {
    return JSON.parse(localStorage.getItem(HIDDEN_KEY) || "[]");
  } catch {
    return [];
  }
}

function saveHidden(list) {
  try {
    localStorage.setItem(HIDDEN_KEY, JSON.stringify(list));
  } catch {
    /* sem armazenamento: vale só para esta sessão */
  }
}

/**
 * V9.6.1: Radar de notícias da tela final. Um painel com as manchetes agrupadas por tema: título em até 2
 * linhas, fonte, hora e link (abre a matéria). No GERENCIAR, cada tema pode ser escondido, como os cartões.
 */
function NewsRadar({ groups, managing, isHidden, onToggle }) {
  const total = groups.reduce((n, g) => n + g.items.length, 0);
  return (
    <section className="bf-radar" aria-label="Radar de notícias">
      <header className="bf-radar-head">
        <span className="bf-label"><i aria-hidden="true">◉</i> RADAR DE NOTÍCIAS</span>
        <span className="bf-radar-count">{total} {total === 1 ? "manchete" : "manchetes"} · {groups.length} {groups.length === 1 ? "tema" : "temas"}</span>
      </header>
      <div className="bf-radar-scroll">
        {groups.map((g, gi) => {
          const off = isHidden(g);
          return (
            <div key={g.key} className={`bf-radar-group${off ? " is-hidden" : ""}`} style={{ "--i": gi }}>
              <div className="bf-radar-topic">
                <span className="bf-radar-name">{g.topic}</span>
                <span className="bf-radar-n">{g.items.length}</span>
                <button
                  type="button"
                  className={managing ? "bf-pill bf-radar-toggle" : "bf-slot-hide bf-radar-hide"}
                  onClick={() => onToggle(g)}
                  title={off ? "Mostrar este tema" : "Esconder este tema"}
                >
                  {managing ? (off ? "ESCONDIDO" : "VISÍVEL") : "✕"}
                </button>
              </div>
              <ol className="bf-radar-list">
                {g.items.map((it, i) => {
                  const meta = [it.source, it.when].filter(Boolean).join(" · ");
                  const body = (
                    <>
                      <span className="bf-radar-title">{it.title}</span>
                      {meta && <small className="bf-radar-meta">{meta}</small>}
                      {it.link && <span className="bf-radar-go" aria-hidden="true">↗</span>}
                    </>
                  );
                  return (
                    <li key={i} className="bf-radar-item">
                      {it.link ? (
                        <a href={it.link} target="_blank" rel="noopener noreferrer" title="Abrir a matéria">{body}</a>
                      ) : (
                        <div>{body}</div>
                      )}
                    </li>
                  );
                })}
              </ol>
            </div>
          );
        })}
      </div>
    </section>
  );
}

/**
 * V9.6.2: fechamento no modelo do "bom dia" novo (foco e fileira). Antes, o "Balanço do dia" à esquerda e os 4
 * cartões à direita diziam a mesma coisa, num painel achatado e largo. Agora o recado do centro diz o que
 * importa (a sugestão do JARVIS e uma frase com o que está em dia e o que pede atenção), com os atalhos de voz;
 * os assuntos ficam numa fileira embaixo (ClosingTile), cada um com o selo EM DIA / ATENÇÃO.
 */
function ClosingFocus({ focus, onSay }) {
  return (
    <section className={`bf-fech-focus${focus.allOk ? " is-clear" : ""}`} aria-label="Fechamento do dia">
      <span className="bf-label">{focus.kicker}</span>
      {focus.title && <h2 className="bf-fech-title">{focus.title}</h2>}
      {focus.text && <p className="bf-fech-text">{focus.text}</p>}
      {focus.actions.length > 0 && (
        <div className="bf-fech-actions" aria-label="Atalhos de voz">
          {focus.actions.map((a) => (
            <button key={a.say} type="button" className="bf-hint" onClick={() => onSay && onSay(a.say)} disabled={!onSay}
              title={`Fale "${a.say}" ou clique`}>
              <i aria-hidden="true">▸</i>{a.label}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

/** V9.6.2: um assunto da fileira do fechamento (clique amplia o cartão completo). */
function ClosingTile({ tile }) {
  return (
    <article className={`bf-fech-tile is-${tile.state}`} data-kind={tile.kind}>
      <header>
        <span className="bf-fech-tile-label"><i aria-hidden="true">{tile.icon}</i>{tile.label}</span>
        {tile.stamp && <span className="bf-fech-stamp">{tile.stamp}</span>}
      </header>
      <strong>{tile.title}</strong>
      {tile.meter !== null ? (
        <span className="bf-fech-meter" role="img" aria-label={tile.detail}><b style={{ "--p": tile.meter / 100 }} /></span>
      ) : (
        tile.detail && <span className="bf-fech-detail">{tile.detail}</span>
      )}
    </article>
  );
}

function DoneRow({ briefing, onClose, onSay, jarvisState }) {
  const [hidden, setHidden] = useState(loadHidden);
  const [managing, setManaging] = useState(false);
  const [focus, setFocus] = useState(null);
  const cards = briefing.cards || [];
  const hiddenHere = cards.filter((c) => hidden.includes(cardKey(c)));
  const visible = managing ? cards : cards.filter((c) => !hidden.includes(cardKey(c)));
  const { day, news } = splitCards(visible);
  const groups = newsGroups(news);
  // V9.6.2: sem notícias, o lado vazio vira o balanço do dia (com notícias, o Radar já ocupa esse lado)
  const summary = groups.length ? null : daySummary(day, { mode: briefing.mode });
  const withSummary = Boolean(summary && summary.total);
  const focusNote = withSummary ? closeFocus(summary, { closing: briefing.closing, mode: briefing.mode }) : null;

  const toggle = (c) => {
    const key = cardKey(c);
    const next = hidden.includes(key) ? hidden.filter((k) => k !== key) : [...hidden, key];
    setHidden(next);
    saveHidden(next);
  };

  // V9.6.2: 15 s depois de acabar a fala, volta para a tela normal (recomeça a contar quando o senhor solta o HUD)
  const closeIn = autoCloseIn({ phase: briefing.phase, jarvisState, holding: managing || Boolean(focus) });
  const closeRef = useRef(onClose);
  closeRef.current = onClose; // o App recria o onClose a cada render: sem a ref, a contagem recomeçaria sempre
  useEffect(() => {
    if (closeIn == null) return undefined;
    const t = setTimeout(() => closeRef.current?.(), closeIn);
    return () => clearTimeout(t);
  }, [closeIn]);

  useEffect(() => {
    if (!focus) return undefined;
    const onKey = (e) => e.key === "Escape" && setFocus(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [focus]);

  return (
    <div className="bf-stage is-done">
      {briefing.readiness && <ReadinessPanel data={briefing.readiness} />}
      <div className="bf-row-wrap">
        <div className="bf-row-head">
          {/* V9.6.2: no fechamento, só o nome; a contagem e o subtítulo saíram (o recado do centro já diz) */}
          <span className="bf-label">{briefing.title || "BRIEFING"}{withSummary ? "" : ` · ${cards.length - hiddenHere.length} ASSUNTOS`}</span>
          {briefing.closing && !withSummary && <span className="bf-closing">{briefing.closing}</span>}
          <button
            type="button"
            className={`bf-pill${managing ? " is-on" : ""}`}
            onClick={() => setManaging((m) => !m)}
            title="Escolher quais cards ficam na fileira"
          >
            {managing ? "✓ CONCLUIR" : `GERENCIAR HUD${hiddenHere.length ? ` · ${hiddenHere.length} ESCONDIDOS` : ""}`}
          </button>
          <button type="button" className="bf-close" onClick={onClose} title="Fechar o briefing">✕</button>
        </div>
        {/* V9.6.1: "Seu dia" à esquerda e o "Radar de notícias" à direita (antes tudo numa grade só, com as
            manchetes cortadas). Sem notícias, a grade ocupa a largura toda, como antes. */}
        <div className={`bf-done-body${groups.length ? " has-radar" : ""}${withSummary ? " has-summary" : ""}`}>
          {withSummary && <ClosingFocus focus={focusNote} onSay={onSay} />}
          {/* V6.6.4: no PC, colunas pela quantidade de assuntos para caber em 2 fileiras (8 -> 4x2, 10 -> 5x2) */}
          <div
            className={`bf-row${withSummary ? " is-fech" : ""}`}
            aria-label="Seu dia"
            style={{ "--bf-cols": groups.length || withSummary ? dayColumns(day.length) : Math.min(5, Math.max(2, Math.ceil(day.length / 2))) }}
          >
            {day.map((c, i) => {
              const isHidden = hidden.includes(cardKey(c));
              const tile = withSummary ? closeTile(c) : null;
              return (
                <div key={`${cardKey(c)}-${i}`} className={`bf-slot${isHidden ? " is-hidden" : ""}`} style={{ "--i": i }}>
                  {/* div, não button: o card de notícia tem o link "Abrir matéria" dentro */}
                  <div
                    role="button"
                    tabIndex={0}
                    className="bf-slot-open"
                    onClick={(e) => {
                      if (e.target.closest("a")) return;
                      if (managing) toggle(c);
                      else setFocus(c);
                    }}
                    onKeyDown={(e) => {
                      if (e.key !== "Enter" && e.key !== " ") return;
                      e.preventDefault();
                      if (managing) toggle(c);
                      else setFocus(c);
                    }}
                    title={managing ? (isHidden ? "Mostrar este card" : "Esconder este card") : "Ampliar"}
                  >
                    {tile ? <ClosingTile tile={tile} /> : <BriefingCard card={c} mini />}
                  </div>
                  {managing && (
                    <span className="bf-slot-badge">{isHidden ? "ESCONDIDO" : "VISÍVEL"}</span>
                  )}
                  {!managing && (
                    <button type="button" className="bf-slot-hide" onClick={() => toggle(c)} title="Esconder este card">
                      ✕
                    </button>
                  )}
                </div>
              );
            })}
          </div>
          {groups.length > 0 && (
            <NewsRadar groups={groups} managing={managing} isHidden={(g) => hidden.includes(g.key)} onToggle={(g) => toggle(g.card)} />
          )}
        </div>
        {/* V9.6.2: no fechamento, os atalhos certos já estão no recado; a fileira "DIGA" sairia repetida */}
        {!withSummary && <VoiceHints onSay={onSay} compact />}
      </div>
      {focus && (
        <div className="bf-focus" role="dialog" aria-label={focus.title} onClick={() => setFocus(null)}>
          <div className="bf-focus-card" onClick={(e) => e.stopPropagation()}>
            <BriefingCard card={focus} entering wide />
            <button type="button" className="bf-close" onClick={() => setFocus(null)}>✕ FECHAR</button>
          </div>
        </div>
      )}
    </div>
  );
}

/** V9.6.2: largura de um elemento, atualizada quando a tela muda (ResizeObserver; sem ele, mede uma vez). */
function useWidth(ref) {
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const read = () => setW(el.clientWidth || 0);
    read();
    if (typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [ref]);
  return w;
}

/**
 * V9.6.2: fileira dos assuntos já falados, embaixo do cartão em foco (como no vídeo). Uma linha só: quando não
 * cabe, a trilha desliza para a esquerda (transform) e o mais novo fica à vista. O cartão que acabou de sair do
 * foco entra descendo e encolhendo (is-fresh). Antes eram só os 4 últimos, e os outros sumiam.
 */
function FocusRow({ row, final }) {
  const viewRef = useRef(null);
  const viewW = useWidth(viewRef);
  const itemW = rowItemWidth(viewW);
  const x = rowOffset({ count: row.length, itemW, gap: ROW_GAP, viewW });
  return (
    <div ref={viewRef} className={`bf-dock${final ? " is-final" : ""}${viewW ? " is-measured" : ""}`} aria-label="Assuntos já falados">
      <div className="bf-dock-track" style={{ transform: `translate3d(${x}px, 0, 0)`, "--bf-dock-w": `${itemW}px`, "--bf-dock-gap": `${ROW_GAP}px` }}>
        {row.map((r) => (
          <div key={r.key} className={`bf-dock-item${r.fresh ? " is-fresh" : ""}`}>
            <BriefingCard card={r.card} mini />
          </div>
        ))}
      </div>
    </div>
  );
}

/** V9.6.8: quanto já foi e quanto falta, num traço por assunto. */
function Passos({ index, total }) {
  if (total < 2) return null;
  return (
    <div className="bf-passos" aria-hidden="true">
      {Array.from({ length: total }, (_, i) => <i key={i} className={i < index ? "is-lido" : i === index ? "is-agora" : ""} />)}
    </div>
  );
}

function RunningStage({ briefing, onSkip, onContinuar, onEncerrar, atalho, troca }) {
  const { tabs = [], activeTab, index = -1, total = 0, progress, speech, preparando, pausado } = briefing;
  const tabIdx = tabs.findIndex((t) => t.id === activeTab);
  // V9.6.2: modelo do vídeo (focusModel): o assunto falado é o cartão em foco no centro e os já falados descem
  // para a fileira embaixo dele. V9.6.8: na abertura, a ordem é uma frase. Antes eram botõezinhos com os assuntos, e parecia que
  // o senhor precisava escolher um: ele lê tudo sozinho, na ordem.
  const model = focusModel(briefing);
  const ordem = model.opening ? ordemDosAssuntos(tabs) : "";
  const saiu = troca && index > 0 ? (briefing.cards || [])[index - 1] : null; // V9.6.8: na janelinha da segunda tela, um cartão se desfaz enquanto o outro chega
  return (
    <div className={`bf-stage is-running${model.opening ? " is-opening" : ""}${model.final ? " is-final" : ""}${pausado ? " is-pausado" : ""}`} aria-live="polite">
      <div className="bf-head">
        <div className="bf-opening">
          <strong>{briefing.opening}</strong>
          <small>{model.opening ? briefing.opening_sub : progress}</small>
        </div>
        <nav className="bf-tabs" aria-label="Etapas do briefing">
          {tabs.map((t, i) => {
            const state = i < tabIdx ? "is-done" : i === tabIdx ? "is-active" : "";
            return (
              <span key={t.id} className={`bf-tab ${state}`}>
                {t.label}
                <i className="bf-tab-bar">
                  <b key={i === tabIdx ? index : "x"} style={i === tabIdx ? { animationDuration: `${speechMs(speech)}ms` } : undefined} />
                </i>
              </span>
            );
          })}
        </nav>
      </div>

      <div className="bf-focus-area">
        {saiu && <div className="bf-focus-sai" key={`sai${index}`} aria-hidden="true" inert=""><BriefingCard card={saiu} wide /></div>}
        {model.focus && (
          <div className={`bf-focus-slot${model.final ? " is-final" : ""}`} key={index}>
            <BriefingCard card={model.focus} entering wide />
          </div>
        )}
        {!model.opening && model.row.length > 0 && <FocusRow row={model.row} final={model.final} />}
        {ordem && <p className="bf-ordem">{ordem}</p>}
        {preparando && (
          <>
            <p className="bf-ordem">Reunindo as informações do dia…</p>
            <div className="bf-vazios" aria-hidden="true"><i /><i /><i /></div>
          </>
        )}
      </div>

      <div className="bf-bottom">
        <div className="bf-controls">
          {pausado ? <p className="bf-caption" role="status">{textoDaPausa(pausado)}</p> : speech && <p className="bf-caption" key={index}>{speech}</p>}
          <Passos index={index} total={total} />
          <div className="bf-controls-row">
            {pausado && onContinuar && <button type="button" className="bf-pill is-on" onClick={onContinuar}>Continuar</button>}
            {pausado && onEncerrar && <button type="button" className="bf-pill" onClick={onEncerrar}>Encerrar</button>}
            <span className="bf-count">{model.opening ? "ABERTURA" : `${index + 1} / ${total}`}</span>
            {onSkip && !pausado && total > 1 && (
              <button type="button" className="bf-skip" onClick={onSkip} title="Pular para o próximo assunto (→)">
                PRÓXIMO ▸
              </button>
            )}
            {onSkip && atalho && !pausado && total > 1 && <span className="bf-count">ou aperte →</span>}
          </div>
        </div>
      </div>
    </div>
  );
}

export default function BriefingStage({ briefing, onClose, onSkip, onContinuar, onEncerrar, onSay, jarvisState, atalho = true, troca = false }) {
  if (!briefing) return null;
  if (briefing.phase === "done") return <DoneRow briefing={briefing} onClose={onClose} onSay={onSay} jarvisState={jarvisState} />;
  return <RunningStage briefing={briefing} onSkip={onSkip} onContinuar={onContinuar} onEncerrar={onEncerrar} atalho={atalho} troca={troca} />;
}
