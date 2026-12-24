import { useEffect, useMemo, useState } from "react";
import SaudeMemoria from "./SaudeSettings.jsx";
import { Note, Section, Toggle } from "./SettingsControls.jsx";
import {
  SHOW, VOICE_HINTS, WIPE_WORDS, confidenceLabel, countFacts, filterGroups, originText, pendingStatus, picked, saidWhen, showGroups,
  shownText, validateFact,
  validityPatch, validityText,
} from "../../utils/perfilVivo.js";

const TONE = { ok: "text-emerald-300", high: "text-cyan-200", mid: "text-amber-200", low: "text-rose-200" };
const BTN = "rounded border px-2 py-1 text-[10px] font-['Orbitron']";

// V9.6.2: "O que eu sei de você" — o perfil vivo do JARVIS: ver, buscar, corrigir, apagar e "não guardar mais isso".
// Tudo fica só neste PC; com a central bloqueada ou no modo visitante, o backend recusa (nada aparece).
export default function PerfilSettings({ api }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(""); // V9.6.3: o prazo que saiu numa correção ou confirmação
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState(null); // {id, texto, categoria}
  const [newText, setNewText] = useState("");
  const [newCat, setNewCat] = useState("");
  const [dating, setDating] = useState(null); // V9.6.3: id do fato que está escolhendo a data de validade
  const [wipe, setWipe] = useState("");
  const [show, setShow] = useState("todas"); // V9.6.3: filtro, privadas à vista, escolhidas e a prévia do que vai sair
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState([]);
  const [preview, setPreview] = useState(null);
  const [wiped, setWiped] = useState(0); // V9.6.3: apagar tudo também esvazia o diário de saúde: a lista dele relê
  const [asking, setAsking] = useState(null); // id do fato que pede confirmação de "não guardar mais"

  const call = async (path, opts) => {
    setError("");
    setNotice("");
    try {
      const res = await api(path, opts);
      if (res?.fato?.prazo_saiu) setNotice("O prazo dessa memória já tinha passado: agora ela está sem prazo.");
      if (res?.grupos) setData(res);
      return res;
    } catch (e) {
      setError(e.message || "Não consegui falar com o JARVIS.");
      return null;
    }
  };
  const load = () => call("/api/perfil");
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => showGroups(filterGroups(data?.grupos, query, category, open), show), [data, query, category, open, show]);
  const total = data?.total ?? 0;
  const shown = countFacts(groups);

  const save = async () => {
    const problem = validateFact(editing.texto);
    if (problem) return setError(problem);
    const res = await call(`/api/perfil/${encodeURIComponent(editing.id)}`, {
      method: "PATCH", body: JSON.stringify({ texto: editing.texto, categoria: editing.categoria }),
    });
    if (res) setEditing(null);
  };
  const add = async (e) => {
    e.preventDefault();
    const problem = validateFact(newText);
    if (problem) return setError(problem);
    const res = await call("/api/perfil", { method: "POST", body: JSON.stringify({ texto: newText, categoria: newCat || null }) });
    if (res) setNewText("");
  };
  // V9.6.3: apagar não tem volta: uma ou várias, sempre com a prévia do conjunto exato antes
  const askDelete = (ids) => { setNotice(""); setPreview(picked(data?.grupos, ids)); };
  const toggleSel = (id) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const deletePreview = async () => {
    const ids = preview.map((f) => f.id);
    const res = await call("/api/perfil/apagar-lote", { method: "POST", body: JSON.stringify({ ids, confirmar: ids.length }) });
    setPreview(null);
    setSel([]);
    if (res) setNotice(res.apagadas === 1 ? "Uma memória apagada." : `${res.apagadas} memórias apagadas.`);
    else load().then(() => setError("Não apaguei nada: a lista mudou ou eu não respondi. Escolha de novo."));
  };
  const ok = (id) => call(`/api/perfil/${encodeURIComponent(id)}/confirmar`, { method: "POST" });
  const block = async (id) => { await call(`/api/perfil/${encodeURIComponent(id)}/bloquear`, { method: "POST" }); setAsking(null); };
  const unblock = (id) => call(`/api/perfil/bloqueios/${encodeURIComponent(id)}`, { method: "DELETE" });
  const suggestions = (on) => call("/api/perfil/sugestoes", { method: "POST", body: JSON.stringify({ ligado: on }) });

  // V9.6.3: validade, privacidade e tipo (não contam como confirmação)
  const adjust = (id, body) => call(`/api/perfil/${encodeURIComponent(id)}/ajustes`, { method: "PATCH", body: JSON.stringify(body) });
  const pickValidity = (id, kind) => {
    if (kind === "ate") return setDating(id);
    setDating(null);
    return adjust(id, validityPatch(kind));
  };
  const pickDate = async (id, date) => {
    const body = validityPatch("ate", date);
    if (body && await adjust(id, body)) setDating(null);
  };
  const exportAll = async () => {
    const res = await call("/api/perfil/exportar");
    if (!res) return;
    const url = URL.createObjectURL(new Blob([JSON.stringify(res, null, 2)], { type: "application/json" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: `jarvis-memorias-${res.exportado_em.slice(0, 10)}.json` });
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
  const wipeAll = async () => {
    const res = await call("/api/perfil/apagar-tudo", { method: "POST", body: JSON.stringify({ confirmar: wipe }) });
    if (res) { setWipe(""); setWiped((n) => n + 1); }
  };

  const cats = data?.categorias || [];
  const types = data?.tipos || [];
  const input = "rounded border border-cyan-500/30 bg-black/60 p-1.5 text-xs text-cyan-100";

  return (
    <div className="space-y-3">
      <Section title={`O QUE EU SEI DE VOCÊ ${data ? `· ${total} ${total === 1 ? "fato" : "fatos"}` : ""}`}>
        <Note>
          Gostos, rotina, pessoas, lugares e como o senhor prefere o JARVIS, aprendidos nas conversas ou anotados por voz.
          Cada fato mostra de onde veio e se já foi confirmado. Tudo fica só neste computador.
        </Note>
        <div className="flex flex-wrap gap-2 pt-1">
          <input
            type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar (ex.: café, mãe, treino)"
            aria-label="Buscar no que o JARVIS sabe" className={`${input} min-w-0 flex-1`}
          />
          <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label="Categoria" className={input}>
            <option value="">Todas</option>
            {cats.map((c) => <option key={c.id} value={c.id}>{c.icone} {c.rotulo}</option>)}
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <select value={show} onChange={(e) => setShow(e.target.value)} aria-label="Quais memórias mostrar" className={input}>
            {Object.entries(SHOW).map(([id, s]) => <option key={id} value={id}>{s.label}</option>)}
          </select>
          <button type="button" onClick={() => setOpen(!open)} aria-pressed={open} className={`${BTN} border-cyan-500/40 text-cyan-200`}>{open ? "COBRIR AS PRIVADAS" : "MOSTRAR AS PRIVADAS"}</button>
          <button type="button" onClick={() => askDelete(sel)} disabled={!sel.length} className={`${BTN} border-rose-400/50 text-rose-200 disabled:opacity-40`}>APAGAR ESCOLHIDAS ({sel.length})</button>
        </div>
        {preview && (
          <div role="alertdialog" aria-label="Confirmar o que vai ser apagado" className="mt-2 rounded border border-rose-400/60 bg-black/50 p-2 space-y-1">
            <div className="text-xs text-rose-200">{preview.length === 1 ? "Esta memória vai ser apagada" : `Estas ${preview.length} memórias vão ser apagadas`}. Não tem volta.</div>
            <ul className="space-y-0.5 text-xs text-cyan-100" style={{ maxHeight: 180, overflowY: "auto" }}>
              {preview.map((f) => <li key={f.id}>• {shownText(f, open)}{f.privada && !open ? ` (${originText({ origem: { ...f.origem, frase: "" } })})` : ""}</li>)}
            </ul>
            <div className="flex flex-wrap gap-2 pt-1">
              <button type="button" onClick={deletePreview} disabled={!preview.length} className={`${BTN} border-rose-400/70 text-rose-200`}>SIM, APAGAR</button>
              <button type="button" onClick={() => setPreview(null)} className={`${BTN} border-cyan-500/40 text-cyan-200`} autoFocus>NÃO</button>
            </div>
          </div>
        )}
        {!data && !error && <Note>Carregando…</Note>}
        {data && total === 0 && <Note>Ainda não sei nada do senhor. Diga “anota que eu gosto de…” ou escreva abaixo.</Note>}
        {data && total > 0 && shown === 0 && <Note>Nada encontrado com essa busca.</Note>}
      </Section>

      {groups.map((g) => (
        <Section key={g.id} title={`${g.icone} ${g.rotulo.toUpperCase()} · ${g.fatos.length}`}>
          {g.fatos.map((f) => {
            const conf = confidenceLabel(f);
            const isEditing = editing?.id === f.id;
            return (
              <div key={f.id} className="rounded border border-cyan-500/20 bg-black/30 px-2.5 py-2 space-y-1">
                {isEditing ? (
                  <div className="flex flex-wrap gap-2">
                    <input
                      value={editing.texto} onChange={(e) => setEditing({ ...editing, texto: e.target.value })}
                      aria-label="Corrigir o fato" className={`${input} min-w-0 flex-1`} autoFocus
                    />
                    <select value={editing.categoria} onChange={(e) => setEditing({ ...editing, categoria: e.target.value })}
                      aria-label="Categoria do fato" className={input}>
                      {cats.map((c) => <option key={c.id} value={c.id}>{c.icone} {c.rotulo}</option>)}
                    </select>
                    <button type="button" onClick={save} className={`${BTN} border-emerald-400/60 text-emerald-200`}>SALVAR</button>
                    <button type="button" onClick={() => setEditing(null)} className={`${BTN} border-cyan-500/40 text-cyan-200`}>CANCELAR</button>
                  </div>
                ) : (
                  <label className="flex items-start gap-2 text-sm text-cyan-100">
                    <input type="checkbox" className="mt-1" checked={sel.includes(f.id)} onChange={() => toggleSel(f.id)} aria-label={`Escolher: ${shownText(f, open)}`} />
                    <span>{shownText(f, open)}</span>
                  </label>
                )}
                <div className="text-[10px] text-cyan-400/70">
                  <span className={TONE[conf.tone]}>{conf.text}</span> · {originText(f.privada && !open ? { origem: { ...f.origem, frase: "" } } : f)}
                  {f.aniversario && <span> · 🎂 aviso uns dias antes</span>}
                  {validityText(f) && <span className={f.vencida ? "text-amber-200" : ""}> · {validityText(f)}</span>}
                  <span> · {f.privada ? "🔒 privada" : "🔓 normal"}</span>
                </div>
                {!isEditing && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {(!f.confirmado_em || f.vencida) && (
                      <button type="button" onClick={() => ok(f.id)} className={`${BTN} border-emerald-400/50 text-emerald-200`}>{f.vencida ? "✓ AINDA VALE" : "✓ ESTÁ CERTO"}</button>
                    )}
                    <button type="button" disabled={f.privada && !open} title={f.privada && !open ? "Mostre as privadas para corrigir" : undefined}
                      onClick={() => setEditing({ id: f.id, texto: f.texto, categoria: f.categoria })}
                      className={`${BTN} border-cyan-500/40 text-cyan-200`}>EDITAR</button>
                    <button type="button" onClick={() => askDelete([f.id])} className={`${BTN} border-cyan-500/40 text-cyan-200 hover:border-rose-400/70`}>APAGAR</button>
                    <select value={f.tipo} onChange={(e) => adjust(f.id, { tipo: e.target.value })} aria-label="Tipo da memória"
                      className={`${BTN} border-cyan-500/40 bg-black/60 text-cyan-200`}>
                      {types.map((t) => <option key={t.id} value={t.id}>{t.rotulo}</option>)}
                    </select>
                    <select value={dating === f.id ? "ate" : f.validade?.tipo === "reconfirmar" ? String(f.validade.dias) : f.validade?.tipo || "permanente"}
                      onChange={(e) => pickValidity(f.id, e.target.value)} aria-label="Validade da memória"
                      className={`${BTN} border-cyan-500/40 bg-black/60 text-cyan-200`}>
                      <option value="permanente">Sem prazo</option>
                      <option value="ate">Vale até…</option>
                      {[...new Set([30, 90, 180, 365, ...(f.validade?.dias ? [f.validade.dias] : [])])].map((d) => <option key={d} value={d}>Reconfirmar em {d} dias</option>)}
                    </select>
                    {(dating === f.id || f.validade?.tipo === "ate") && (
                      <input type="date" value={dating === f.id ? undefined : f.validade?.data} onChange={(e) => pickDate(f.id, e.target.value)}
                        aria-label="Vale até" className={`${BTN} border-cyan-500/40 bg-black/60 text-cyan-200`} />
                    )}
                    <button type="button" onClick={() => adjust(f.id, { privada: !f.privada })} aria-pressed={!!f.privada}
                      className={`${BTN} border-cyan-500/40 text-cyan-200`}>{f.privada ? "🔒 PRIVADA" : "🔓 NORMAL"}</button>
                    {asking === f.id ? (
                      <>
                        <button type="button" onClick={() => block(f.id)} className={`${BTN} border-rose-400/70 text-rose-200`}>APAGAR E NÃO GUARDAR MAIS</button>
                        <button type="button" onClick={() => setAsking(null)} className={`${BTN} border-cyan-500/40 text-cyan-200`}>Não</button>
                      </>
                    ) : (
                      <button type="button" onClick={() => setAsking(f.id)} className={`${BTN} border-amber-400/50 text-amber-200`}>NÃO GUARDAR MAIS ISSO</button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </Section>
      ))}

      <SaudeMemoria key={wiped} api={api} />

      <Section title="ANOTAR ALGO SOBRE MIM">
        <form onSubmit={add} className="flex flex-wrap gap-2">
          <input value={newText} onChange={(e) => setNewText(e.target.value)} placeholder="Ex.: Prefere café sem açúcar"
            aria-label="Novo fato" className={`${input} min-w-0 flex-1`} />
          <select value={newCat} onChange={(e) => setNewCat(e.target.value)} aria-label="Categoria do novo fato" className={input}>
            <option value="">Categoria automática</option>
            {cats.map((c) => <option key={c.id} value={c.id}>{c.icone} {c.rotulo}</option>)}
          </select>
          <button type="submit" className={`${BTN} border-emerald-400/60 text-emerald-200`}>ANOTAR</button>
        </form>
      </Section>

      <Section title="SUGESTÕES DO JARVIS">
        <Toggle
          checked={data?.sugestoes?.ligado !== false}
          onChange={suggestions}
          label="Sugerir por conta própria"
          hint="No máximo uma por hora, sempre perguntando antes. Nunca em reunião, jogo ou gravação. Ligar de novo também desfaz os “para de sugerir isso”."
        />
        {(data?.sugestoes?.nunca || []).length > 0 && (
          <Note tone="warn">Desligadas por voz: {data.sugestoes.nunca.map((k) => (k === "pendencia" ? "pendências esquecidas" : "aniversários")).join(", ")}.</Note>
        )}
        {(data?.pendencias || []).length > 0 && (
          <div className="pt-1 space-y-1">
            <div className="text-[10px] font-['Orbitron'] text-cyan-300/80">O QUE O SENHOR DISSE QUE IA FAZER</div>
            {data.pendencias.map((p) => (
              <div key={p.id} className="text-xs text-cyan-100">
                {p.acao} <span className="text-[10px] text-cyan-400/70">· {saidWhen(p.data)} · {pendingStatus(p)}</span>
              </div>
            ))}
          </div>
        )}
      </Section>

      {(data?.bloqueios || []).length > 0 && (
        <Section title="NÃO GUARDAR MAIS" tone="amber">
          {data.bloqueios.map((b) => (
            <div key={b.id} className="flex items-center justify-between gap-2 text-xs text-cyan-100">
              <span className="min-w-0 truncate">{b.texto}</span>
              <button type="button" onClick={() => unblock(b.id)} className={`${BTN} border-cyan-500/40 text-cyan-200`}>LIBERAR</button>
            </div>
          ))}
          <Note>Esses assuntos não são guardados, nem pelo que eu aprendo sozinho nas conversas.</Note>
        </Section>
      )}

      <Section title="EXPORTAR E APAGAR">
        <Note>
          Memória vencida não é afirmada: eu pergunto antes. A privada só é usada quando o senhor pergunta dela e não vai
          para a nuvem; saúde, religião, política e finanças já nascem privadas.
        </Note>
        <button type="button" onClick={exportAll} disabled={!total} className={`${BTN} border-cyan-500/40 text-cyan-200 disabled:opacity-40`}>EXPORTAR TUDO</button>
        <Note tone="warn">Apagar tudo não tem volta e inclui o diário de saúde. Para confirmar, escreva {WIPE_WORDS}. Os backups dos últimos dias ainda guardam uma cópia até serem trocados.</Note>
        <div className="flex flex-wrap gap-2">
          <input value={wipe} onChange={(e) => setWipe(e.target.value)} placeholder={WIPE_WORDS} aria-label="Escreva APAGAR TUDO para confirmar"
            className={`${input} min-w-0 flex-1`} />
          <button type="button" onClick={wipeAll} disabled={wipe !== WIPE_WORDS} className={`${BTN} border-rose-400/70 text-rose-200 disabled:opacity-40`}>APAGAR TUDO</button>
        </div>
      </Section>

      <Section title="POR VOZ">
        <Note>{VOICE_HINTS.map((h) => `“${h}”`).join(" · ")}</Note>
      </Section>
      {error && <Note tone="warn">{error}</Note>}
      {notice && <p role="status">{notice}</p>}
    </div>
  );
}
