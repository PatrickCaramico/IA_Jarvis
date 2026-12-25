import { useState } from "react";

// Um campo curto com o botão ANOTAR (diário de saúde).
export default function Escreve({ rotulo, limite, onEnviar, inicial = "" }) {
  const [texto, setTexto] = useState(inicial);
  return (
    <form className="ds-linha" onSubmit={(e) => { e.preventDefault(); if (texto.trim()) onEnviar(texto.trim()); }}>
      <input value={texto} maxLength={limite} onChange={(e) => setTexto(e.target.value)} placeholder={rotulo} aria-label={rotulo} />
      <button type="submit" className="lgw-btn" disabled={!texto.trim()}>ANOTAR</button>
    </form>
  );
}
