import { useCallback, useEffect, useRef, useState } from "react";
import { QRCodeCanvas } from "qrcode.react";
import ScreenHead from "./ui/ScreenHead.jsx";
import useEscape from "../hooks/useEscape.js";
import ConectarCelular from "./ConectarCelular.jsx";
import { aoAbrir } from "../utils/conectarCelular.js";
import { startPolling } from "../utils/polling.js";

// JARVIS no celular. V4.5: duas abas — "App" (pareamento do app Android, recomendado) e
// "Navegador" (abre a central no navegador do celular, como antes).
export default function NetworkQrModal({ api, initialUrl = "", passoAPasso = false, onClose }) {
  const [data, setData] = useState(initialUrl ? { url: initialUrl } : null);
  useEscape(onClose);
  const [tab, setTab] = useState(passoAPasso ? "passos" : "app"); // V9.6.5: "como conecto no aplicativo?" abre no passo a passo
  const [status, setStatus] = useState("Descobrindo o endereço da rede…");

  const [ajuda, setAjuda] = useState(null);
  const [inicio, setInicio] = useState(null);
  const [erro, setErro] = useState(false);
  const temRef = useRef(false); // já tem o código completo: para de pedir

  const buscarCodigo = useCallback(() => api("/api/network-access", { timeout: 6000 })
    .then((d) => {
      if (!d.url) throw new Error("O código não está pronto: o PC está sem endereço de rede. Confira o Wi-Fi ou o cabo.");
      temRef.current = true;
      setData(d);
      setStatus("");
    })
    .catch((error) => setStatus(
      error.message === "Not Found"
        ? "Reinicie o JARVIS para atualizar o backend e tente novamente."
        : error.message,
    )), [api]);

  // V9.6.5: o código que não veio é pedido de novo sozinho; antes a tela mandava apontar para um código que não estava nela
  useEffect(() => startPolling(() => { if (!temRef.current) buscarCodigo(); }, 5000), [buscarCodigo]);
  useEffect(() => startPolling(
    () => api("/api/mobile/ajuda", { timeout: 6000 })
      .then((d) => { setAjuda(d); setInicio((i) => i || aoAbrir(d)); setErro(false); })
      .catch(() => setErro(true)),
    5000,
  ), [api]);

  // Bloqueou ou chegou visita com a janela aberta: o código (que é a chave) sai da tela na primeira recusa do PC, sem depender do aviso ao vivo
  useEffect(() => {
    window.addEventListener("jarvis_access_denied", onClose);
    return () => window.removeEventListener("jarvis_access_denied", onClose);
  }, [onClose]);

  const value = tab === "app" ? data?.app_pair_url || "" : data?.url || "";
  const offline = data && data.network_mode === false;

  return (
    <div className="jm-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section className="jm text-center" role="dialog" aria-modal="true" aria-label="Abrir JARVIS no celular">
        <ScreenHead icon="📱" title="Conectar celular" sub="Pela rede Wi-Fi de casa" onClose={onClose} />

        <div className="mb-4 grid grid-cols-3 gap-1.5 rounded border border-cyan-500/20 bg-black/40 p-1" role="tablist">
          {[["passos", "Passo a passo"], ["app", "Só o código"], ["browser", "Navegador"]].map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={`rounded py-1.5 font-display text-[11px] tracking-wider ${tab === key ? "border border-cyan-400/60 bg-cyan-500/30 text-white" : "text-cyan-300/60 hover:text-cyan-200"}`}
            >
              {label}
            </button>
          ))}
        </div>

        {offline && tab !== "passos" && (
          <p className="mb-3 rounded border border-amber-400/50 bg-amber-500/10 p-2 text-xs text-amber-200">
            O modo rede está desligado: o celular não alcança o PC. Abra o JARVIS pelo Iniciar-JARVIS-Rede.bat.
          </p>
        )}

        {tab === "passos" ? <ConectarCelular s={ajuda} inicio={inicio} erro={erro} qr={data?.app_pair_url || ""} aviso={status || "Preparando o código…"} onTentar={() => { setStatus(""); buscarCodigo(); }} /> : value ? (
          <>
            <div className="mx-auto flex w-fit rounded bg-white p-3">
              <QRCodeCanvas value={value} size={220} includeMargin />
            </div>
            {tab === "app" ? (
              <ol className="mt-4 space-y-1 text-left text-xs leading-relaxed text-arc-200">
                {/* V5.4: o QR abre o app sozinho, já conectado: sem digitar endereço nem PIN */}
                <li>1. Aponte a câmera do celular para este QR e toque no link.</li>
                <li>2. O app <b>abre sozinho, já conectado</b> a este PC: sem digitar endereço nem PIN.</li>
                <li>3. Ainda sem o app? A mesma página oferece baixar o JARVIS.apk; instale e leia o QR de novo.</li>
              </ol>
            ) : (
              <p className="mt-4 break-all text-xs text-arc-200">{value}</p>
            )}
            <p className="mt-3 text-[11px] text-amber-200/80">Este QR tem a chave de acesso: mostre só para o seu celular.</p>
            {/* V6.0: acesso fora de casa (Tailscale) */}
            <p className={`mt-2 text-[11px] ${data?.remote_host ? "text-emerald-300" : "text-arc-300/60"}`}>
              {data?.remote_host
                ? `🌐 Fora de casa: ativo pelo Tailscale (${data.remote_host}). O app usa sozinho quando sair da Wi-Fi.`
                : "🌐 Fora de casa: instale o Tailscale no PC e no celular (guia em docs/ACESSO-FORA-DE-CASA.md)."}
            </p>
          </>
        ) : (
          <div className="cc-sem py-12" role="status">
            <p>{status}</p>
            <button type="button" className="hj-atalho" onClick={() => { setStatus("Procurando…"); buscarCodigo(); }}>Tentar de novo</button>
          </div>
        )}

        <p className="mt-5 text-xs leading-relaxed text-arc-300/60">
          O computador precisa manter o JARVIS aberto. O acesso não é publicado na internet.
        </p>
        <button type="button" onClick={onClose} className="mt-5 w-full rounded border border-arc-400/60 px-4 py-2 font-display text-xs tracking-widest text-arc-200 hover:bg-arc-500/20">
          Fechar
        </button>
      </section>
    </div>
  );
}
