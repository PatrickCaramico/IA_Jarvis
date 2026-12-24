// V9.6.3: o cabeçalho de toda janela da central: ícone, título, uma linha do que ela mostra, ações e fechar, sempre nesta ordem.
// Antes cada janela tinha o seu (onze estilos, quatro jeitos de fechar). A moldura comum está em telas.css.
export default function ScreenHead({ icon = "", title, sub = "", onClose, closeLabel = "Fechar", autoFocus = false, children = null }) {
  return (
    <header className="jh">
      {icon && <span className="jh-icon" aria-hidden="true">{icon}</span>}
      <div className="jh-txt">
        <h2>{title}</h2>
        {sub && <small>{sub}</small>}
      </div>
      {children && <div className="jh-acts">{children}</div>}
      <button type="button" className="jh-x" onClick={onClose} title="Fechar (Esc)" aria-label={closeLabel} autoFocus={autoFocus}>✕</button>
    </header>
  );
}
