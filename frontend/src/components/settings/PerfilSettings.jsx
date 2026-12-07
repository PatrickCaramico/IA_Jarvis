import { useEffect, useMemo, useState } from "react";
import { Note, Section, Toggle } from "./SettingsControls.jsx";
import {
  VOICE_HINTS, confidenceLabel, countFacts, filterGroups, originText, pendingStatus, saidWhen, validateFact,
} from "../../utils/perfilVivo.js";

const TONE = { ok: "text-emerald-300", high: "text-cyan-200", mid: "text-amber-200", low: "text-rose-200" };
const BTN = "rounded border px-2 py-1 text-[10px] font-['Orbitron']";

// V9.6.2: "O que eu sei de você" — o perfil vivo do JARVIS: ver, buscar, corrigir, apagar e "não guardar mais isso".
// Tudo fica só neste PC; com a central bloqueada ou no modo visitante, o backend recusa (nada aparece).
export default function PerfilSettings({ api }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState(null); // {id, texto, categoria}
  const [newText, setNewText] = useState("");
  const [newCat, setNewCat] = useState("");
  const [asking, setAsking] = useState(null); // id do fato que pede confirmação de "não guardar mais"

  const call = async (path, opts) => {
    setError("");
    try {
      const res = await api(path, opts);
      if (res?.grupos) setData(res);
      return res;
    } catch (e) {
      setError(e.message || "Não consegui falar com o JARVIS.");
      return null;
    }
  };
  const load = () => call("/api/perfil");
  useEffect(() => { load(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const groups = useMemo(() => filterGroups(data?.grupos, query, category), [data, query, category]);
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
  const del = (id) => call(`/api/perfil/${encodeURIComponent(id)}`, { method: "DELETE" });
  const ok = (id) => call(`/api/perfil/${encodeURIComponent(id)}/confirmar`, { method: "POST" });
  const block = async (id) => { await call(`/api/perfil/${encodeURIComponent(id)}/bloquear`, { method: "POST" }); setAsking(null); };
  const unblock = (id) => call(`/api/perfil/bloqueios/${encodeURIComponent(id)}`, { method: "DELETE" });
  const suggestions = (on) => call("/api/perfil/sugestoes", { method: "POST", body: JSON.stringify({ ligado: on }) });

  const cats = data?.categorias || [];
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
                  <div className="text-sm text-cyan-100">{f.texto}</div>
                )}
                <div className="text-[10px] text-cyan-400/70">
                  <span className={TONE[conf.tone]}>{conf.text}</span> · {originText(f)}
                  {f.aniversario && <span> · 🎂 aviso uns dias antes</span>}
                </div>
                {!isEditing && (
                  <div className="flex flex-wrap gap-1 pt-0.5">
                    {!f.confirmado_em && (
                      <button type="button" onClick={() => ok(f.id)} className={`${BTN} border-emerald-400/50 text-emerald-200`}>✓ ESTÁ CERTO</button>
                    )}
                    <button type="button" onClick={() => setEditing({ id: f.id, texto: f.texto, categoria: f.categoria })}
                      className={`${BTN} border-cyan-500/40 text-cyan-200`}>EDITAR</button>
                    <button type="button" onClick={() => del(f.id)} className={`${BTN} border-cyan-500/40 text-cyan-200 hover:border-rose-400/70`}>APAGAR</button>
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

      <Section title="POR VOZ">
        <Note>{VOICE_HINTS.map((h) => `“${h}”`).join(" · ")}</Note>
      </Section>
      {error && <Note tone="warn">{error}</Note>}
    </div>
  );
}
