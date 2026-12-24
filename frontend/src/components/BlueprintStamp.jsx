import { APP_VERSION } from "../utils/version.js";

// V4.4: carimbo de planta técnica (só aparece com o fundo blueprint; ver blueprint.css). Inicialização e novo perfil.
export default function BlueprintStamp({ sheet }) {
  return (
    <div className="bp-corner">
      <div className="bp-stamp" aria-hidden="true">
        <span className="bp-stamp-title">J.A.R.V.I.S.</span>
        <span>FOLHA · {sheet}</span>
        <span>REV. v{APP_VERSION}</span>
      </div>
    </div>
  );
}
