import { useEffect, useState } from "react";
import { QRCodeCanvas } from "qrcode.react";
import { SE_FALHAR, foraDeCasa, passos, versoes } from "../utils/conectarCelular.js";
import { startPolling } from "../utils/polling.js";

// V9.6.5: o passo a passo de verdade para conectar o celular. Só lê: quem permite o aparelho é o cartão de sempre.
export default function ConectarCelular({ api, qr }) {
  const [s, setS] = useState(null);
  const [erro, setErro] = useState(false);
  useEffect(() => startPolling(
    () => api("/api/mobile/ajuda", { timeout: 6000 }).then((d) => { setS(d); setErro(false); }).catch(() => setErro(true)),
    5000,
  ), [api]);
  if (!s) return <p className="cc-nota" role="status">{erro ? "O PC não respondeu. Confira se o JARVIS está ligado." : "Conferindo…"}</p>;
  const v = versoes(s);
  return (
    <div className="cc">
      {erro && <p className="cc-nota" role="status">O PC parou de responder: estes dados são da última leitura.</p>}
      <ol className="cc-passos">
        {passos(s).map((p, i) => (
          <li key={p.id} className={p.ok ? "is-ok" : p.ok === false ? "is-falta" : ""}>
            <span className="cc-num" aria-hidden="true">{p.ok ? "✓" : i + 1}</span>
            <div>
              <b>{p.titulo}{p.ok ? <span className="sr-only"> (feito)</span> : null}</b>
              <p>{p.texto}</p>
              {p.qr && qr && (
                <>
                  <div className="cc-qr"><QRCodeCanvas value={qr} size={168} includeMargin /></div>
                  <p className="cc-nota">Este código tem a chave de acesso: mostre só para o seu celular.</p>
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
      <h3>Versões</h3>
      <dl>{v.linhas.map(([a, b]) => <div key={a}><dt>{a}</dt><dd>{b}</dd></div>)}</dl>
      {v.aviso && <p className={s.atualizar ? "cc-nova" : "cc-nota"}>{v.aviso}</p>}
      <h3>Fora de casa</h3>
      <p>{foraDeCasa(s)}</p>
      <details>
        <summary>Não funcionou?</summary>
        <dl className="cc-falhas">{SE_FALHAR.map(([a, b]) => <div key={a}><dt>{a}</dt><dd>{b}</dd></div>)}</dl>
      </details>
    </div>
  );
}
