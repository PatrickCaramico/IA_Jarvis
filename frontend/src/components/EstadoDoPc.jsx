import { useCallback, useEffect, useRef, useState } from "react";
import { versaoInstalada } from "../utils/appVersao.js";
import { ROTULO, horaDe, linhasDoRegistro, nomeDaFonte, resumoDoPc } from "../utils/estadoPc.js";
import { appMede, lerDoApp, medirNaPagina } from "../utils/medirPc.js";

// V9.6.7: PC ligado, sem contato ou não confirmado, com a hora da última confirmação e o botão que mede na hora.
// O app avisa cada medição pelo evento jarvis-app-pc: o estado se corrige sozinho quando o PC volta.
const PRAZO_MS = 45_000;

export default function EstadoDoPc() {
  const [info, setInfo] = useState(lerDoApp);
  const [medindo, setMedindo] = useState(false);
  const prazo = useRef(0);
  const vivo = useRef(true);

  const conferir = useCallback(async () => {
    setMedindo(true);
    if (appMede()) {
      window.clearTimeout(prazo.current);
      prazo.current = window.setTimeout(() => setMedindo(false), PRAZO_MS); // o app não respondeu: o botão não fica preso
      window.JarvisApp.conferirPc();
      return;
    }
    const r = await medirNaPagina();
    if (!vivo.current) return;
    setInfo((a) => ({ ...r, visto_em: r.visto_em || a?.visto_em || 0, pc_versao: r.pc_versao || a?.pc_versao || "" }));
    setMedindo(false);
  }, []);

  useEffect(() => {
    vivo.current = true;
    const chegou = (e) => {
      window.clearTimeout(prazo.current);
      setInfo(lerDoApp() || e.detail);
      setMedindo(false);
    };
    window.addEventListener("jarvis-app-pc", chegou);
    conferir();
    return () => {
      vivo.current = false;
      window.clearTimeout(prazo.current);
      window.removeEventListener("jarvis-app-pc", chegou);
    };
  }, [conferir]);

  const r = info?.medido_em ? resumoDoPc(info) : null; // nunca medido não é "não confirmado"
  const app = versaoInstalada(navigator.userAgent);
  const trocas = linhasDoRegistro(info?.registro).slice(0, 10);
  return (
    <div className="epc">
      <div role="status">
        <p className={`epc-titulo is-${info?.estado || "nao_confirmado"}`}>{r ? r.titulo : "Conferindo o PC…"}</p>
        {r && <p>{r.texto}</p>}
        {r?.fazer && <p className="epc-fazer">{r.fazer}</p>}
      </div>
      <dl>
        <dt>PC</dt><dd>{ROTULO[info?.estado] || "Não confirmado"}</dd>
        <dt>Última confirmação</dt><dd>{horaDe(info?.visto_em) || "nenhuma"}</dd>
        <dt>Avisos vêm de</dt><dd>{nomeDaFonte(info?.fonte)}</dd>
        <dt>Aplicativo</dt><dd>{app || "aberto no navegador"}</dd>
        <dt>JARVIS no PC</dt><dd>{info?.pc_versao || "ainda não sei"}</dd>
      </dl>
      <button type="button" className="hj-atalho" disabled={medindo} onClick={conferir}>{medindo ? "Conferindo…" : "Conferir agora"}</button>
      {trocas.length > 0 && (
        <details>
          <summary>Últimas trocas de estado</summary>
          <ul>{trocas.map((t, i) => <li key={`${t.hora}-${i}`}><span>{t.hora}</span> {t.texto}</li>)}</ul>
        </details>
      )}
    </div>
  );
}
