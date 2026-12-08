import { useCallback, useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { API_URL } from "../utils/api.js";
import { VOICE_SAMPLE, VOICE_STYLES } from "../utils/voiceStyles.js";
import { ABRIR_OPCOES, ABRIR_PADRAO, PASSOS, firstPending, keyHint, progress, summary, usaApp } from "../utils/primeiroUso.js";

// V9.6.2: primeiro uso guiado. Antes era uma apresentação de 3 telas que não gravava nada (nome "Patrick" fixo);
// agora cada passo grava de verdade no PC (/api/setup/*), pode ser pulado e refeito em Configurações › Inicialização.
// As chaves vão direto para o cofre do PC (DPAPI) e nunca ficam guardadas aqui na central.

const box = "w-full rounded border border-cyan-500/30 bg-black/50 p-2 text-xs text-cyan-100 focus:border-cyan-400 focus:outline-none";
const btn = "rounded border border-cyan-500/40 bg-black/30 px-3 py-1.5 text-xs text-cyan-100 hover:bg-cyan-500/20 disabled:opacity-40";
const btnMain = "rounded border border-cyan-300 bg-cyan-500/30 px-4 py-1.5 text-xs font-['Orbitron'] tracking-wider text-white hover:bg-cyan-500/45 disabled:opacity-40";
const label = "text-[10px] font-['Orbitron'] tracking-wider text-cyan-300 block mb-1";

function Passo1({ api, st, onSaved }) {
  const [nome, setNome] = useState(st?.nome || "");
  const [voz, setVoz] = useState("natural");
  const [msg, setMsg] = useState("");
  const ouvir = async (v) => {
    setVoz(v);
    try {
      await api("/api/prefs", { method: "PATCH", body: JSON.stringify({ voice_style: v }) });
      await api("/api/speak", { method: "POST", body: JSON.stringify({ text: VOICE_SAMPLE }) });
    } catch (e) { setMsg(e.message); }
  };
  const salvar = async () => {
    try {
      await api("/api/setup/nome", { method: "POST", body: JSON.stringify({ nome }) });
      onSaved();
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="space-y-4">
      <div>
        <label className={label} htmlFor="pu-nome">COMO DEVO CHAMAR VOCÊ?</label>
        <input id="pu-nome" className={box} value={nome} maxLength={40} onChange={(e) => setNome(e.target.value)} placeholder="Seu nome" />
      </div>
      <div>
        <span className={label}>A MINHA VOZ (toque para ouvir)</span>
        <div className="grid grid-cols-2 gap-2">
          {VOICE_STYLES.map(([id, nomeVoz, desc]) => (
            <button key={id} type="button" onClick={() => ouvir(id)}
              className={`p-2 rounded border text-left text-xs ${voz === id ? "border-cyan-400 bg-cyan-500/25 text-white" : "border-cyan-500/20 bg-black/40 text-cyan-200/70"}`}>
              <b>{nomeVoz}</b><span className="block text-[10px] opacity-70">{desc}</span>
            </button>
          ))}
        </div>
      </div>
      {msg && <p className="text-xs text-amber-300" role="status">{msg}</p>}
      <div className="flex justify-end"><button type="button" className={btnMain} disabled={!nome.trim()} onClick={salvar}>SALVAR E CONTINUAR</button></div>
    </div>
  );
}

function Passo2({ api, st, onSaved }) {
  const video = useRef(null);
  const [cam, setCam] = useState(null);
  const [msg, setMsg] = useState(st?.tem_rosto ? "Seu rosto já está cadastrado. Pode trocar a foto se quiser." : "");
  const [busy, setBusy] = useState(false);
  useEffect(() => () => cam?.getTracks().forEach((t) => t.stop()), [cam]);
  const ligar = async () => {
    try {
      const s = await navigator.mediaDevices.getUserMedia({ video: { width: 640 } });
      setCam(s);
      if (video.current) video.current.srcObject = s;
    } catch {
      setMsg("Não consegui abrir a câmera aqui. Escolha uma foto do seu rosto no botão ao lado.");
    }
  };
  const enviar = async (dataUrl) => {
    setBusy(true);
    setMsg("Conferindo a foto…");
    try {
      await api("/api/profile", { method: "POST", body: JSON.stringify({ name: st?.nome || "", photo: dataUrl }), timeout: 60_000 });
      await api("/api/setup/passo", { method: "POST", body: JSON.stringify({ passo: "rosto", estado: "feito" }) });
      cam?.getTracks().forEach((t) => t.stop());
      onSaved();
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  };
  const tirar = () => {
    const v = video.current;
    if (!v || !v.videoWidth) return;
    const c = document.createElement("canvas");
    c.width = v.videoWidth;
    c.height = v.videoHeight;
    c.getContext("2d").drawImage(v, 0, 0);
    enviar(c.toDataURL("image/jpeg", 0.9));
  };
  const arquivo = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    const r = new FileReader();
    r.onload = () => enviar(String(r.result));
    r.readAsDataURL(f);
  };
  return (
    <div className="space-y-3 text-center">
      <p className="text-xs text-cyan-100/80">Com o seu rosto eu libero a central só para você. Fique de frente, com boa luz, sozinho na imagem.</p>
      <div className="mx-auto h-48 w-64 overflow-hidden rounded border border-cyan-500/30 bg-black/60">
        <video ref={video} autoPlay muted playsInline className="h-full w-full object-cover" />
      </div>
      <div className="flex justify-center gap-2">
        {cam ? <button type="button" className={btnMain} disabled={busy} onClick={tirar}>TIRAR FOTO</button>
          : <button type="button" className={btn} onClick={ligar}>Ligar a câmera</button>}
        <label className={`${btn} cursor-pointer`}>Escolher foto<input type="file" accept="image/*" className="hidden" onChange={arquivo} /></label>
      </div>
      {msg && <p className="text-xs text-amber-200" role="status">{msg}</p>}
    </div>
  );
}

function Passo3({ api, st, onSaved }) {
  const ias = st?.ia?.provedores || [];
  const [prov, setProv] = useState("groq");
  const [chave, setChave] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const atual = ias.find((p) => p.id === prov);
  const dica = keyHint(prov, chave);
  const salvar = async () => {
    setBusy(true);
    setMsg("Testando a chave…");
    try {
      const r = await api("/api/setup/ia", { method: "POST", body: JSON.stringify({ provedor: prov, chave }), timeout: 30_000 });
      setChave(""); // a chave não fica na tela: já está no cofre do PC
      setMsg(r?.teste?.motivo || "Chave guardada.");
      setTimeout(onSaved, 900);
    } catch (e) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  };
  const proteger = async () => {
    try {
      const r = await api("/api/setup/proteger-chaves", { method: "POST" });
      setMsg(r.movidas?.length ? `Guardei no cofre: ${r.movidas.join(", ")}.` : "Nada para guardar.");
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        {ias.map((p) => (
          <button key={p.id} type="button" onClick={() => setProv(p.id)}
            className={`p-2 rounded border text-left text-xs ${prov === p.id ? "border-cyan-400 bg-cyan-500/25 text-white" : "border-cyan-500/20 bg-black/40 text-cyan-200/70"}`}>
            <b>{p.nome}</b>{p.conectada && <span className="ml-1 text-emerald-300">✓ conectada</span>}
            <span className="block text-[10px] opacity-70">{p.papel}</span>
          </button>
        ))}
      </div>
      <div>
        <label className={label} htmlFor="pu-chave">COLE A CHAVE DA {atual?.nome?.toUpperCase() || "IA"}</label>
        <input id="pu-chave" type="password" autoComplete="off" className={box} value={chave} onChange={(e) => setChave(e.target.value)} />
        <div className="mt-1 flex justify-between text-[11px]">
          <span className="text-cyan-200/60">{chave ? dica : "A chave fica só neste PC, cifrada pelo Windows."}</span>
          {atual?.link && <a className="text-cyan-300 underline" href={atual.link} target="_blank" rel="noreferrer">onde consigo uma chave?</a>}
        </div>
      </div>
      {st?.cofre?.no_env?.length > 0 && (
        <p className="text-[11px] text-amber-200">
          Há chaves em texto puro no arquivo .env ({st.cofre.no_env.join(", ")}).{" "}
          <button type="button" className="underline" onClick={proteger}>Guardar no cofre</button>
        </p>
      )}
      {msg && <p className="text-xs text-cyan-100" role="status">{msg}</p>}
      <div className="flex justify-end"><button type="button" className={btnMain} disabled={busy || !!dica} onClick={salvar}>TESTAR E GUARDAR</button></div>
    </div>
  );
}

function Passo4({ api, st, reload }) {
  const [msg, setMsg] = useState("");
  const [auto, setAuto] = useState(null);
  const [abrir, setAbrir] = useState(st?.abrir_ao_entrar?.valor || ABRIR_PADRAO);
  const [app, setApp] = useState({ servico: "", id: "", segredo: "" });
  useEffect(() => { api("/api/system/autostart").then(setAuto).catch(() => setAuto(null)); }, [api]);
  const integ = st?.integracoes || {};
  const conectar = (sid) => {
    const path = sid === "spotify" ? "/api/integrations/spotify/authorize" : "/api/integrations/google-calendar/authorize";
    window.open(`${API_URL}${path}`, "_blank", "width=600,height=720");
    setMsg("Termine na janela que abriu; depois volte aqui.");
    setTimeout(reload, 15_000);
  };
  const salvarApp = async () => {
    try {
      await api("/api/setup/app-oauth", { method: "POST", body: JSON.stringify({ servico: app.servico, client_id: app.id, client_secret: app.segredo }) });
      setApp({ servico: "", id: "", segredo: "" });
      setMsg("Guardado no cofre. Agora toque em Conectar.");
      reload();
    } catch (e) { setMsg(e.message); }
  };
  const torcedor = async (ligado, time) => {
    try {
      await api("/api/prefs", { method: "PATCH", body: JSON.stringify({ fan_mode_enabled: ligado, fan_team: time }) });
      reload();
    } catch (e) { setMsg(e.message); }
  };
  const inicio = async (enabled) => {
    try {
      setAuto(await api("/api/system/autostart", { method: "POST", body: JSON.stringify({ enabled }), timeout: 30_000 }));
    } catch (e) { setMsg(e.message); }
  };
  const escolherAbrir = async (v) => {
    setAbrir(v);
    try { await api("/api/setup/abrir-ao-entrar", { method: "POST", body: JSON.stringify({ valor: v }) }); } catch (e) { setMsg(e.message); }
  };
  const t = st?.torcedor || {};
  return (
    <div className="space-y-3 text-xs text-cyan-100">
      {["spotify", "google"].map((sid) => {
        const s = integ[sid] || {};
        return (
          <div key={sid} className="flex items-center justify-between rounded border border-cyan-500/20 bg-black/40 p-2">
            <span><b>{s.nome || sid}</b> {s.conectado ? <em className="text-emerald-300">✓ conectado</em> : null}</span>
            {s.configurado
              ? <button type="button" className={btn} onClick={() => conectar(sid)}>{s.conectado ? "Conectar de novo" : "Conectar"}</button>
              : <button type="button" className={btn} onClick={() => setApp({ servico: sid, id: "", segredo: "" })}>Configurar</button>}
          </div>
        );
      })}
      {app.servico && (
        <div className="space-y-2 rounded border border-amber-400/30 bg-black/40 p-2">
          <p>Esta instalação não trouxe o app do {integ[app.servico]?.nome}. Crie um em{" "}
            <a className="underline" href={integ[app.servico]?.link} target="_blank" rel="noreferrer">{integ[app.servico]?.link}</a>{" "}
            com o endereço de retorno <code>{integ[app.servico]?.callback}</code> e cole aqui:</p>
          <input className={box} placeholder="Client ID" value={app.id} onChange={(e) => setApp({ ...app, id: e.target.value })} />
          <input className={box} type="password" placeholder="Client Secret" value={app.segredo} onChange={(e) => setApp({ ...app, segredo: e.target.value })} />
          <button type="button" className={btn} onClick={salvarApp}>Guardar no cofre</button>
        </div>
      )}
      <div className="flex items-center justify-between rounded border border-cyan-500/20 bg-black/40 p-2">
        <label className="flex items-center gap-2"><input type="checkbox" checked={!!t.ligado} onChange={(e) => torcedor(e.target.checked, t.time || "palmeiras")} /> <b>Modo Torcedor</b></label>
        <select className="rounded bg-black/60 p-1" value={t.time || ""} onChange={(e) => torcedor(true, e.target.value)}>
          {(t.times || []).map((x) => <option key={x.id} value={x.id}>{x.nome}</option>)}
        </select>
      </div>
      <div className="rounded border border-cyan-500/20 bg-black/40 p-2 space-y-2">
        <label className={`flex items-center gap-2${auto && !auto.available ? " opacity-50" : ""}`}>
          <input type="checkbox" checked={!!auto?.enabled} disabled={!auto?.available} onChange={(e) => inicio(e.target.checked)} />
          <b>Ligar o JARVIS junto com o Windows</b>
        </label>
        <div className={auto?.enabled ? "" : "opacity-50"}>
          <span className={label}>AO ENTRAR NO WINDOWS, ABRIR</span>
          {ABRIR_OPCOES.map(([id, nome, desc]) => (
            <label key={id} className="flex items-start gap-2 py-0.5">
              <input type="radio" name="pu-abrir" checked={abrir === id} disabled={!auto?.enabled} onChange={() => escolherAbrir(id)} />
              <span><b>{nome}</b> <span className="opacity-70">{desc}</span>
                {usaApp(id) && st?.abrir_ao_entrar && !st.abrir_ao_entrar.app_instalado && <em className="block text-amber-200/80">O app ainda não está neste PC: até lá, abre a central.</em>}
              </span>
            </label>
          ))}
        </div>
      </div>
      {msg && <p role="status">{msg}</p>}
    </div>
  );
}

function Passo5({ api, st }) {
  const [info, setInfo] = useState(null);
  const [pin, setPin] = useState("");
  const [msg, setMsg] = useState("");
  const [temPin, setTemPin] = useState(!!st?.celular?.pin);
  useEffect(() => { api("/api/mobile/info").then(setInfo).catch(() => setInfo(null)); }, [api]);
  const criarPin = async () => {
    try {
      await api("/api/auth/pin/set", { method: "POST", body: JSON.stringify({ new_pin: pin }) });
      setPin("");
      setTemPin(true);
      setMsg("PIN criado. É ele que você digita no celular.");
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="space-y-3 text-center text-xs text-cyan-100">
      {!temPin ? (
        <div className="space-y-2">
          <p>Para parear o celular, crie um PIN (4 a 8 números). Ele também libera a central se a câmera falhar.</p>
          <div className="flex justify-center gap-2">
            <input className={`${box} w-32 text-center`} type="password" inputMode="numeric" maxLength={8} value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, ""))} />
            <button type="button" className={btn} disabled={pin.length < 4} onClick={criarPin}>Criar PIN</button>
          </div>
        </div>
      ) : info?.network_mode && info?.download_url ? (
        <>
          <div className="mx-auto w-fit rounded bg-white p-2"><QRCodeSVG value={info.download_url} size={150} fgColor="#0d3170" level="M" /></div>
          <p>Aponte a câmera do celular (mesma Wi-Fi), instale o app e toque em <b>ABRIR O JARVIS</b>; depois digite o seu PIN.</p>
        </>
      ) : (
        <p>O celular só alcança o PC com o modo rede ligado (o JARVIS instalado já liga assim). Volte aqui depois de religar o JARVIS.</p>
      )}
      {st?.celular?.aparelhos > 0 && <p className="text-emerald-300">✓ {st.celular.aparelhos} aparelho(s) pareado(s).</p>}
      {msg && <p role="status">{msg}</p>}
    </div>
  );
}

export default function Onboarding({ aiName, onDone, api }) {
  const [st, setSt] = useState(null);
  const [step, setStep] = useState(0);
  const [fim, setFim] = useState(false);
  const started = useRef(false);

  const reload = useCallback(() => api("/api/setup/status").then((s) => { setSt(s); return s; }).catch(() => null), [api]);
  useEffect(() => {
    reload().then((s) => {
      if (s && !started.current) {
        started.current = true;
        setStep(firstPending(s.passos));
      }
    });
  }, [reload]);

  const marcar = (estado) => api("/api/setup/passo", { method: "POST", body: JSON.stringify({ passo: PASSOS[step].id, estado }) }).catch(() => null);
  const avancar = async () => {
    const s = await reload();
    if (step >= PASSOS.length - 1) {
      await api("/api/setup/concluir", { method: "POST" }).catch(() => null);
      setSt((await reload()) || s);
      setFim(true);
      return;
    }
    setStep(step + 1);
  };
  const pular = async () => { await marcar("pulado"); avancar(); };
  const proximo = async () => { if (["ligar", "celular"].includes(PASSOS[step].id)) await marcar("feito"); avancar(); };
  const props = { api, st, onSaved: avancar, reload };
  const res = summary(st?.passos);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/85 p-6 select-none animate-fadeIn" role="dialog" aria-label="Primeiro uso do JARVIS">
      <div className="relative w-full max-w-2xl max-h-[92vh] overflow-y-auto rounded-xl border border-cyan-500/40 bg-gradient-to-b from-[#082037]/95 via-[#031124]/95 to-[#020813]/98 p-8 shadow-[0_0_50px_rgba(31,194,245,0.3)]">
        <header className="mb-5 border-b border-cyan-500/20 pb-4">
          <div className="flex items-center justify-between mb-2">
            <div>
              <h1 className="font-['Orbitron'] text-xl font-bold tracking-widest text-white">BEM-VINDO AO {(aiName || "JARVIS").toUpperCase()}</h1>
              <span className="text-[10px] text-cyan-300/70 font-['Orbitron'] tracking-[0.2em]">
                {fim ? "TUDO PRONTO" : `PASSO ${step + 1} DE ${PASSOS.length} · ${PASSOS[step].titulo.toUpperCase()}`}
              </span>
            </div>
            <button type="button" className={btn} onClick={onDone} aria-label="Fechar">✕</button>
          </div>
          <div className="w-full h-1.5 bg-cyan-950 rounded-full overflow-hidden border border-cyan-500/30">
            <div className="h-full bg-gradient-to-r from-cyan-500 to-[#5eead4] transition-[width] duration-500" style={{ width: `${fim ? 100 : progress(step)}%` }} />
          </div>
          {!fim && (
            <ol className="mt-2 flex gap-2 text-[10px] text-cyan-200/60">
              {PASSOS.map((p, i) => {
                const e = st?.passos?.find((x) => x.id === p.id)?.estado;
                return <li key={p.id} className={i === step ? "text-white" : ""}>{e === "feito" ? "✓" : e === "pulado" ? "–" : "·"} {p.titulo}</li>;
              })}
            </ol>
          )}
        </header>

        {!st && <p className="text-xs text-cyan-100">Conferindo o PC…</p>}
        {st && !fim && (
          <>
            {step === 0 && <Passo1 {...props} />}
            {step === 1 && <Passo2 {...props} />}
            {step === 2 && <Passo3 {...props} />}
            {step === 3 && <Passo4 {...props} />}
            {step === 4 && <Passo5 {...props} />}
            <footer className="mt-5 flex justify-between border-t border-cyan-500/15 pt-3">
              <button type="button" className={btn} disabled={step === 0} onClick={() => setStep(step - 1)}>◂ Voltar</button>
              <div className="flex gap-2">
                <button type="button" className={btn} onClick={pular}>Pular este passo</button>
                {["ligar", "celular"].includes(PASSOS[step].id) && <button type="button" className={btnMain} onClick={proximo}>{step === PASSOS.length - 1 ? "CONCLUIR" : "CONTINUAR"}</button>}
              </div>
            </footer>
          </>
        )}
        {fim && (
          <div className="space-y-3 text-center text-xs text-cyan-100">
            <p className="text-sm text-white">Tudo pronto{st?.nome ? `, ${st.nome}` : ""}. Pode falar comigo.</p>
            {res.feitos.length > 0 && <p>Feito: {res.feitos.join(", ")}.</p>}
            {res.pulados.length > 0 && <p className="opacity-70">Pulado: {res.pulados.join(", ")}. Dá para fazer depois em Configurações › Inicialização › Refazer o primeiro uso.</p>}
            <button type="button" className={btnMain} onClick={onDone}>ENTRAR NO JARVIS</button>
          </div>
        )}
      </div>
    </div>
  );
}
