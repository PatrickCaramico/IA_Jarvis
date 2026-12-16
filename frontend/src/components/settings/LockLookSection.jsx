// V9.6.2: Configurações › Bloqueio › APARÊNCIA. Temas prontos, cor de destaque, fundo (com foto própria), relógio,
// frase de boas-vindas e intensidade da animação, com uma prévia que muda na hora. O usuário pediu para deixar a tela
// de bloqueio "com a cara dele" (a ideia veio de um vídeo de personalização da tela de desbloqueio).
import { useEffect, useRef, useState } from "react";
import { API_URL, BACKEND_ON_THIS_PC, getJarvisToken } from "../../utils/api.js";
import {
  ACCENTS, BACKGROUNDS, CLOCK_STYLES, MOTIONS, PHRASE_MAX, PRESETS, lockLook, lockLookProps, matchingPreset, readAsDataUrl,
} from "../../utils/lockAppearance.js";
import { Note, Section, SelectRow } from "./SettingsControls.jsx";

export default function LockLookSection({ api, prefs, onPatch }) {
  const look = lockLook(prefs);
  const [phrase, setPhrase] = useState(look.phrase);
  const [photoMsg, setPhotoMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);
  useEffect(() => { setPhrase(look.phrase); }, [look.phrase]);

  const token = !BACKEND_ON_THIS_PC && getJarvisToken() ? `&token=${encodeURIComponent(getJarvisToken())}` : "";
  const photoUrl = `${API_URL}/api/lock/background?v=${prefs.lock_background_v || 0}${token}`;
  const preview = lockLookProps({ ...prefs, lock_phrase: phrase }, photoUrl);
  const preset = matchingPreset(prefs);
  const now = new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });

  const uploadPhoto = async (file) => {
    if (!file) return;
    if (!file.type.startsWith("image/")) { setPhotoMsg("Escolha um arquivo de imagem (JPG ou PNG)."); return; }
    setBusy(true);
    setPhotoMsg("Enviando…");
    try {
      const image = await readAsDataUrl(file);
      const r = await api("/api/lock/background", { method: "POST", body: JSON.stringify({ image }), timeout: 30000 });
      onPatch({ lock_background: "foto", lock_background_v: r?.version || Date.now() });
      setPhotoMsg("Foto aplicada. Ela fica só no PC.");
    } catch (e) {
      setPhotoMsg(e?.message || "Não consegui enviar a foto. Tente outra imagem.");
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const removePhoto = async () => {
    setBusy(true);
    try {
      await api("/api/lock/background", { method: "DELETE" });
      onPatch({ lock_background: "padrao" });
      setPhotoMsg("Foto removida.");
    } catch {
      setPhotoMsg("Não consegui remover a foto agora.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section title="APARÊNCIA DA TELA DE BLOQUEIO">
      <div {...preview} className="lk-preview" aria-label="Prévia da tela de bloqueio">
        <div className="lk-preview-orb" />
        <div className="lk-preview-clock">{now}</div>
        {phrase.trim() && <div className="lk-preview-phrase">{phrase.trim()}</div>}
      </div>

      <span className="block text-xs font-['Orbitron'] text-cyan-200 pt-2">Temas prontos</span>
      <div className="lk-presets">
        {PRESETS.map((p) => (
          <button key={p.id} type="button" className={`lk-preset${preset === p.id ? " is-on" : ""}`}
            style={{ "--sw": ACCENTS[p.look.lock_accent].rgb }} onClick={() => onPatch({ ...p.look })}>
            <b>{p.label}</b><small>{p.hint}</small>
          </button>
        ))}
      </div>

      <span className="block text-xs font-['Orbitron'] text-cyan-200 pt-2">Cor de destaque</span>
      <div className="lk-swatches" role="radiogroup" aria-label="Cor de destaque">
        {Object.entries(ACCENTS).map(([key, a]) => (
          <button key={key} type="button" role="radio" aria-checked={look.accent === key} title={a.label} aria-label={a.label}
            className={`lk-swatch${look.accent === key ? " is-on" : ""}`} style={{ "--sw": a.rgb }}
            onClick={() => onPatch({ lock_accent: key })} />
        ))}
      </div>

      <SelectRow label="Fundo" value={look.background}
        onChange={(v) => (v === "foto" && !prefs.lock_background_v ? fileRef.current?.click() : onPatch({ lock_background: v }))}
        options={Object.entries(BACKGROUNDS)} />
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={busy} onClick={() => fileRef.current?.click()}
          className="rounded border border-cyan-500/40 px-2 py-1 text-xs text-cyan-100 hover:bg-cyan-500/10 disabled:opacity-50">
          {prefs.lock_background_v ? "TROCAR A FOTO DE FUNDO" : "ESCOLHER UMA FOTO DE FUNDO"}
        </button>
        {Boolean(prefs.lock_background_v) && (
          <button type="button" disabled={busy} onClick={removePhoto}
            className="rounded border border-red-400/40 px-2 py-1 text-xs text-red-200 hover:bg-red-500/10 disabled:opacity-50">
            REMOVER A FOTO
          </button>
        )}
        <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => uploadPhoto(e.target.files?.[0])} />
        {photoMsg && <span className="text-xs text-cyan-200/80">{photoMsg}</span>}
      </div>

      <SelectRow label="Relógio" value={look.clock} onChange={(v) => onPatch({ lock_clock_style: v })} options={Object.entries(CLOCK_STYLES)} />
      <SelectRow label="Animação" value={look.motion} onChange={(v) => onPatch({ lock_motion: v })} options={Object.entries(MOTIONS)} />

      <label className="block text-xs font-['Orbitron'] text-cyan-200 pt-1" htmlFor="lk-phrase">Frase de boas-vindas</label>
      <input id="lk-phrase" value={phrase} maxLength={PHRASE_MAX} onChange={(e) => setPhrase(e.target.value)}
        onBlur={() => phrase.trim() !== look.phrase && onPatch({ lock_phrase: phrase.trim() })}
        placeholder="Ex.: Bem-vindo de volta, senhor."
        className="w-full rounded border border-cyan-500/30 bg-black/50 px-2 py-1.5 text-xs text-cyan-100" />
      <Note>Aparece embaixo do nome (ou do relógio, no Modo Sentinela). Vazio = sem frase. A foto de fundo e as escolhas ficam só no PC.</Note>
    </Section>
  );
}
