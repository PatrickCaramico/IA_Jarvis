import { useCallback, useEffect, useState } from "react";
import {
  LEVELS, lastFall, loginMarks, loginNote, loginSummary, processLine, speedLine, speedTrend, stageBars,
  startupLine, startupStats, uptimeBar, uptimeLine,
} from "../utils/healthPanel.js";

// V9.6.2: aba 🩺 SAÚDE da Central de Agentes. Mostra, dos registros que já existem, se o JARVIS ligou com o
// Windows nos últimos 7 logins, se ficou de pé, se está rápido e a última subida. "VER REGISTROS" abre as últimas
// linhas que importam de cada registro (ligar.log, subida.log, guardião, erro e jarvis.log).

const LOG_NAMES = { ligar: "ligar.log", subida: "subida.log", guardiao: "guardiao.log", erro: "backend-erro.log", jarvis: "jarvis.log" };

export default function HealthPanel({ api, onSend }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [logs, setLogs] = useState(null);
  const [loadingLogs, setLoadingLogs] = useState(false);

  const load = useCallback(() => {
    api("/api/health/report", { timeout: 30_000 })
      .then((d) => {
        if (d.erro) setError(d.erro);
        else { setData(d); setError(""); }
      })
      .catch((err) => setError(err.message || "Não consegui ler a saúde do JARVIS."));
  }, [api]);

  useEffect(() => {
    load();
    const id = setInterval(load, 60_000);
    return () => clearInterval(id);
  }, [load]);

  const toggleLogs = async () => {
    if (logs) { setLogs(null); return; }
    setLoadingLogs(true);
    try {
      const d = await api("/api/health/report?registros=true", { timeout: 30_000 });
      setLogs(d.registros || {});
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingLogs(false);
    }
  };

  if (!data) {
    return (
      <div className="hp" aria-label="Saúde do JARVIS">
        {error ? <p className="agh-error" role="alert">{error}</p> : <p className="agh-muted">Lendo os registros…</p>}
      </div>
    );
  }

  const level = LEVELS[data.nivel] || LEVELS.ok;
  const { logins, no_ar: noAr, pedidos } = data;
  const note = loginNote(logins);
  const bars = stageBars(pedidos.etapas_medias);

  return (
    <div className="hp" aria-label="Saúde do JARVIS">
      <div className="hp-top">
        <div>
          <b>🩺 SAÚDE DO JARVIS</b>
          <small>últimos {data.dias} dias · lido dos registros às {data.gerado_em.slice(11, 16)}</small>
        </div>
        <span className={`hp-level ${level.cls}`}>{level.label}</span>
      </div>
      {error && <p className="agh-error" role="alert">{error}</p>}

      <div className="hp-grid">
        <section className="hp-block" aria-label="Ligou com o Windows">
          <h4>LIGOU COM O WINDOWS</h4>
          <div className="hp-marks" role="list">
            {loginMarks(logins.items).map((m) => (
              <span key={m.key} role="listitem" title={m.title} aria-label={m.title}>{m.icon}</span>
            ))}
            <em>{loginSummary(logins)}</em>
          </div>
          {note && <p className="hp-note">└ {note}</p>}
        </section>

        <section className="hp-block" aria-label="No ar">
          <h4>NO AR</h4>
          <div className="hp-bar" role="img" aria-label={`${uptimeBar(noAr)}% do tempo no ar`}><i style={{ transform: `scaleX(${uptimeBar(noAr) / 100})` }} /></div>
          <p className="hp-line">{uptimeLine(noAr)}</p>
          {lastFall(noAr) && <p className="hp-note">└ {lastFall(noAr)}</p>}
          {noAr.desistiu && <p className="hp-note is-bad">└ o guardião desistiu de religar{noAr.desistiu_em ? ` em ${noAr.desistiu_em}` : ""}</p>}
        </section>

        <section className="hp-block" aria-label="Pedidos">
          <h4>PEDIDOS</h4>
          <p className="hp-line">{speedLine(pedidos)}</p>
          {bars.length > 0 && (
            <div className="hp-stages" role="img" aria-label={bars.map((b) => `${b.label} ${b.s} s`).join(", ")}>
              {bars.map((b) => <span key={b.key} className={`is-${b.key}`} style={{ flexGrow: Math.max(b.pct, 4) }} title={`${b.label}: ${b.s} s`}>{b.pct >= 14 ? b.label : ""}</span>)}
            </div>
          )}
          {speedTrend(pedidos) && <p className="hp-note is-warn">└ {speedTrend(pedidos)}</p>}
        </section>

        <section className="hp-block" aria-label="Última subida">
          <h4>ÚLTIMA SUBIDA</h4>
          <p className="hp-line">{startupLine(logins)}</p>
          {startupStats(logins) && <p className="hp-note">└ {startupStats(logins)}</p>}
          {processLine(data.processo) && <p className="hp-note">└ {processLine(data.processo)}</p>}
        </section>
      </div>

      <div className="hp-actions">
        <button type="button" onClick={() => onSend?.("Jarvis, como você está?")}>🔊 PERGUNTAR AO JARVIS</button>
        <button type="button" onClick={toggleLogs} disabled={loadingLogs} aria-expanded={!!logs}>
          {loadingLogs ? "LENDO…" : logs ? "FECHAR REGISTROS" : "VER REGISTROS"}
        </button>
      </div>

      {logs && (
        <div className="hp-logs">
          {Object.entries(LOG_NAMES).map(([key, name]) => (
            <details key={key} open={key === "ligar"}>
              <summary>{name} <small>({(logs[key] || []).length} linhas)</small></summary>
              <pre>{(logs[key] || []).join("\n") || "vazio"}</pre>
            </details>
          ))}
        </div>
      )}
    </div>
  );
}
