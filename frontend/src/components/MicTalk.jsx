// V9.6.3: o microfone da tela de bloqueio: fala UM pedido (tecla P) e mostra o estado de verdade ao lado. Antes o botão
// ligava uma escuta contínua do navegador, que transcrevia tudo o que se falava perto do PC.
export default function MicTalk({ mic, className }) {
  return (
    <>
      <button type="button" className={`${className} ${mic.listening ? "on" : ""}`} onClick={(e) => { e.stopPropagation(); e.currentTarget.blur(); mic.onToggle(); }}
        aria-pressed={Boolean(mic.listening)} title={mic.listening ? "Terminei de falar" : "Falar um pedido, sem dizer “Jarvis”"}>
        <span aria-hidden="true">🎙</span> {mic.listening ? "OUVINDO · TOQUE P/ ENVIAR" : mic.opening ? "ABRINDO…" : "FALAR"} <kbd>P</kbd>
      </button>
      {mic.status}
    </>
  );
}
