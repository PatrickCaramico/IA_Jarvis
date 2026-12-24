import { useCallback, useEffect, useState } from "react";
import { CONSENT, byGroup, checkedText, sentence, stateOf } from "../utils/dataSources.js";

// V9.6.3: antes era um catálogo fixo que dizia "conectado" sem conferir. Agora cada cartão diz se a fonte responde, quando foi
// a última conferência e o que o senhor perde se ela cair. Conectar pede permissão antes, com o uso explicado.

// V5.6: agenda pelo "endereço secreto no formato iCal" do Google Agenda (sem criar projeto no Google Cloud)
export function IcsConnect({ api, onDone, hideHelp = false }) {
  const [url, setUrl] = useState("");
  const [state, setState] = useState({ busy: false, msg: "", ok: false });
  const save = async () => {
    setState({ busy: true, msg: "Lendo a agenda…", ok: false });
    try {
      const r = await api("/api/calendar/ics", { method: "POST", body: JSON.stringify({ url: url.trim() }), timeout: 25_000 });
      setState({ busy: false, ok: true, msg: `Agenda conectada: ${r.next_30_days ?? 0} compromissos nos próximos 30 dias.` });
      onDone?.();
    } catch (err) {
      setState({ busy: false, ok: false, msg: err.message });
    }
  };
  return (
    <div className="hs-ics">
      {!hideHelp && <p className="hs-ds-desc">
        Ou cole o <b>endereço secreto no formato iCal</b>: no Google Agenda (computador), Configurações › sua agenda ›
        Integrar agenda › <i>Endereço secreto no formato iCal</i>.
      </p>}
      <div className="hs-ics-row">
        <input
          type="url"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://calendar.google.com/calendar/ical/…/basic.ics"
          aria-label="Endereço iCal da agenda"
          autoComplete="off"
          spellCheck={false}
        />
        <button type="button" className="hl-btn" onClick={save} disabled={state.busy || !url.trim()}>
          {state.busy ? "LENDO…" : "USAR ESTA AGENDA"}
        </button>
      </div>
      {state.msg && <p className={`hs-ics-msg${state.ok ? " is-ok" : ""}`} role="status">{state.msg}</p>}
    </div>
  );
}

export default function DataSourcesScreen({ api }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [asking, setAsking] = useState(null); // V9.6.3: a fonte que o senhor está para conectar (lê antes, depois permite)

  const load = useCallback(async (agora = false) => {
    setBusy(true);
    setError("");
    try {
      setData(await api(`/api/datasources${agora ? "?agora=1" : ""}`, { timeout: 25_000 }));
    } catch (err) {
      setError(err.message || "Não consegui ler as fontes agora.");
    } finally {
      setBusy(false);
    }
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const authorize = (path) => {
    window.open(`${api.baseUrl || "http://localhost:8000"}${path}`, "_blank");
    setAsking(null);
  };

  return (
    <div className="hs-stack">
      <div className="fd-top">
        <p role="status">{error || data?.resumo || "Conferindo as fontes…"}</p>
        <button type="button" className="hl-btn" onClick={() => load(true)} disabled={busy}>{busy ? "CONFERINDO…" : "CONFERIR AGORA"}</button>
      </div>

      {byGroup(data?.sources).map((g) => (
        <section key={g.name} aria-label={g.name}>
          <h3 className="fd-group">{g.name.toUpperCase()}</h3>
          <div className="fd-grid">
            {g.items.map((f) => {
              const st = stateOf(f);
              return (
                <div key={f.id} className={`hl-panel hs-ds-card fd-card is-${st.tone}`}>
                  <div className="hl-panel-head"><span>{f.nome}</span><em>{st.icon} {st.label}</em></div>
                  <div className="hl-panel-body">
                    <p className="fd-now">{sentence(f.detalhe)}{f.acao && ` ${f.acao}`}</p>
                    {st.down && <p className="fd-impact">{f.impacto}</p>}
                    <p className="hs-ds-desc"><b>O que eu uso:</b> {f.uso}{!st.down && <><br /><b>Se cair:</b> {f.impacto}</>}</p>
                    <div className="hs-ds-meta">
                      <span className="hs-ds-cat">{checkedText(f.conferido)}</span>
                      {f.conectar && asking !== f.id && (
                        <button type="button" className="hl-btn" onClick={() => setAsking(f.id)}>{f.estado === "fora" ? "RECONECTAR" : "CONECTAR"}</button>
                      )}
                    </div>
                    {asking === f.id && (
                      <div className="hs-ics" role="group" aria-label={`Conectar ${f.nome}`}>
                        <p className="hs-ds-desc"><b>Antes de conectar.</b> {CONSENT[f.conectar]}</p>
                        <div className="fd-actions">
                          {f.conectar === "agenda" && <button type="button" className="hl-btn" onClick={() => authorize("/api/integrations/google-calendar/authorize")}>PERMITIR PELO GOOGLE</button>}
                          {f.conectar === "spotify" && <button type="button" className="hl-btn" onClick={() => authorize("/api/integrations/spotify/authorize")}>PERMITIR PELO SPOTIFY</button>}
                          <button type="button" className="hl-btn" onClick={() => setAsking(null)}>AGORA NÃO</button>
                        </div>
                        {f.conectar === "agenda" && <IcsConnect api={api} onDone={() => { setAsking(null); load(); }} />}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
