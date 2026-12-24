import { useEffect, useState } from "react";

// V9.5.6: AVISO DE LEMBRETE. Quando um lembrete vence, a central abre este aviso (fica até o senhor tocar em OK ou
// ADIAR) e toca um sinal. Antes o lembrete vencido virava só uma linha no Canal Ativo e, se a voz não saísse,
// passava despercebido. Com a central bloqueada, ele espera: só aparece depois de entrar.
export default function ReminderDue({ api, items = [], onDone }) {
  const item = items[0];
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const [texto, setTexto] = useState("");
  // V9.6.3: o lembrete que venceu com a central bloqueada chega sem o texto e não aparece no bloqueio; ao entrar, busca o texto
  const id = item?.id;
  const semTexto = Boolean(item && !item.texto && id != null);
  useEffect(() => {
    setNote("");
    setBusy(false);
    setTexto("");
    if (!semTexto) return undefined;
    let vivo = true;
    api("/api/reminders").then((r) => vivo && setTexto((r.reminders || []).find((x) => x.id === id)?.texto || "")).catch(() => {});
    return () => { vivo = false; };
  }, [item?.key, id, semTexto, api]);
  if (!item) return null;

  const postpone = async (minutos) => {
    if (item.id == null) {
      onDone(item.key);
      return;
    }
    setBusy(true);
    try {
      await api(`/api/reminders/${item.id}/postpone`, { method: "POST", body: JSON.stringify({ minutos }) });
      onDone(item.key);
    } catch {
      setNote("Não consegui adiar agora. Tente de novo.");
      setBusy(false);
    }
  };

  return (
    <div className="rdu-wrap" role="alertdialog" aria-live="assertive" aria-label="Lembrete">
      <section className="rdu">
        <span className="rdu-bell" aria-hidden="true">⏰</span>
        <div className="rdu-main">
          <span className="rdu-tag">LEMBRETE{item.hora ? ` · ${item.hora}` : ""}{item.atrasado ? " · VENCEU COM O PC DESLIGADO" : ""}</span>
          <p className="rdu-text">{item.texto || texto || "Um lembrete venceu com a central bloqueada. Veja em Lembretes."}</p>
          {note && <p className="rdu-note" role="status">{note}</p>}
          <div className="rdu-actions">
            <button type="button" className="rdu-btn" disabled={busy} onClick={() => postpone(10)}>ADIAR 10 MIN</button>
            <button type="button" className="rdu-btn" disabled={busy} onClick={() => postpone(60)}>ADIAR 1 H</button>
            <button type="button" className="rdu-btn is-main" disabled={busy} onClick={() => onDone(item.key)} autoFocus>OK</button>
          </div>
        </div>
        {items.length > 1 && <span className="rdu-more">+{items.length - 1}</span>}
      </section>
    </div>
  );
}
