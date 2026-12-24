import { useEffect, useState } from "react";
import { api } from "../utils/api.js";
import { micView } from "../utils/micMode.js";
import "../mic-status.css";

// V9.6.3: o indicador do microfone, igual em todas as telas: palavra e cor, com o botão de ligar/desligar a espera pelo
// nome. Mostra o que o ouvido do PC está fazendo de verdade (/api/voice/mic), não a preferência salva.
export default function MicStatus({ mic, connected = true, listening = false, remoto = false, soVer = false, className = "" }) { // soVer: bloqueio, onde nada liga o microfone
  const [erro, setErro] = useState("");
  const [mudando, setMudando] = useState(false);
  const v = micView(mic, { connected, listening });
  useEffect(() => {
    if (!erro) return undefined;
    const t = setTimeout(() => setErro(""), 7000);
    return () => clearTimeout(t);
  }, [erro]);
  const trocar = async (e) => {
    e.stopPropagation();
    e.currentTarget.blur(); // o espaço seguinte é para falar, não para apertar este botão de novo
    setMudando(true);
    setErro("");
    try {
      await api("/api/voice/mic/espera", { method: "POST", body: JSON.stringify({ ligada: !v.espera }), timeout: 8000 });
    } catch (err) {
      setErro(err.message || "Não consegui trocar agora.");
    } finally {
      setMudando(false);
    }
  };
  return (
    <span className={`mic-st ${className}`} data-mic={v.id} title={v.detail || v.label}>
      <span role="status"><i aria-hidden="true" /><b>{remoto ? `PC: ${v.label}` : v.label}</b></span>
      {!soVer && v.id !== "sem_resposta" && (
        <button type="button" onClick={trocar} disabled={mudando}
          title={v.espera ? "Fecha o microfone. Para voltar, use este botão." : "Abre o microfone só para reconhecer “Jarvis”"}>
          {v.espera ? "Desligar" : "Ligar espera"}
        </button>
      )}
      {erro && <small role="alert">{erro}</small>}
    </span>
  );
}
