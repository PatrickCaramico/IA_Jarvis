import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import useCalendario from "../hooks/useCalendario.js";
import useEscape from "../hooks/useEscape.js";
import usePrendeFoco from "../hooks/usePrendeFoco.js";
import { SEMANA, VISTAS, anda, diaDaSemana, diasDaVista, doDia, ehDia, hojeAqui, horaDo, leitura, lembreteDo, mais, notaDoDia, paginaDoGoogle, rotuloDoDia, situacao, tituloDa } from "../utils/calendario.js";
import ScreenHead from "./ui/ScreenHead.jsx";
import "../calendario.css";

const PASSO = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

// V9.6.5: o Google Agenda dentro da central: mês, semana e dia. Só lê; criar abre a página do Google com tudo preenchido, e quem salva é o senhor.
export default function Calendario({ api, pedido, onAbrir, onClose }) {
  useEscape(onClose);
  const caixa = usePrendeFoco();
  const [vista, setVista] = useState(pedido?.vista || "mes");
  const [dia, setDia] = useState(ehDia(pedido?.dia) ? pedido.dia : hojeAqui());
  const [novo, setNovo] = useState(false);
  useEffect(() => {
    setVista(pedido?.vista || "mes");
    setDia(ehDia(pedido?.dia) ? pedido.dia : hojeAqui());
    setNovo(false);
  }, [pedido]);
  const dias = diasDaVista(vista, dia);
  const { dados, falha, lendo, ler } = useCalendario(api, dias[0], dias[dias.length - 1]);
  const estado = falha ? { texto: falha, erro: true } : situacao(dados);
  const hoje = hojeAqui();
  const ir = (para) => { setDia(para); setNovo(false); };
  const tecla = (e) => {
    const n = PASSO[e.key];
    if (!n) return;
    e.preventDefault();
    const para = mais(dia, n);
    ir(para);
    requestAnimationFrame(() => document.querySelector(`.cal-grade [data-dia="${para}"]`)?.focus());
  };
  return createPortal(
    <div className="lgw-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <section ref={caixa} className={`lgw cal is-${vista}`} role="dialog" aria-modal="true" aria-label="Calendário">
        <ScreenHead icon="▦" title="Calendário" sub={dados?.reservado ? "Só as datas festivas" : "O que está no Google Agenda"} onClose={onClose}>
          <div className="lgw-tabs">{VISTAS.map(([id, nome]) => <button key={id} type="button" className={vista === id ? "is-on" : ""} aria-pressed={vista === id} onClick={() => setVista(id)}>{nome}</button>)}</div>
        </ScreenHead>
        <div className="cal-barra">
          <button type="button" className="cal-seta" onClick={() => ir(anda(vista, dia, -1))} aria-label="Anterior">‹</button>
          <h3 aria-live="polite">{tituloDa(vista, dia)}</h3>
          <button type="button" className="cal-seta" onClick={() => ir(anda(vista, dia, 1))} aria-label="Próximo">›</button>
          <button type="button" className="lgw-btn" disabled={dia === hoje} onClick={() => ir(hoje)}>HOJE</button>
          <span className="cal-vao" />
          <button type="button" className="lgw-btn" disabled={lendo} onClick={() => ler(true)}>{lendo ? "LENDO…" : "ATUALIZAR"}</button>
        </div>
        <p className={`cal-estado${estado.erro ? " is-erro" : ""}`} role={estado.erro ? "alert" : "status"}>{estado.texto}</p>
        <div className="cal-corpo">
          {vista !== "dia" && (
            <div className="cal-grade" role="group" aria-label={tituloDa(vista, dia)} onKeyDown={tecla}>
              {SEMANA.map((s) => <span key={s} className="cal-sem" aria-hidden="true">{s}</span>)}
              {dias.map((d) => <Casa key={d} d={d} dados={dados} vista={vista} fora={vista === "mes" && d.slice(0, 7) !== dia.slice(0, 7)} hoje={d === hoje} escolhido={d === dia} onClick={() => ir(d)} />)}
            </div>
          )}
          <aside className="cal-dia">
            {vista !== "dia" && <h4>{tituloDa("dia", dia)}</h4>}
            <Dia dados={dados} dia={dia} onAbrir={onAbrir} />
            {novo ? <Novo api={api} dia={dia} onAbrir={onAbrir} onFim={() => setNovo(false)} /> : dados && !dados.reservado && (
              <div className="cal-acoes">
                {!dados.so_leitura && <button type="button" className="lgw-btn is-sim" onClick={() => setNovo(true)}>NOVO COMPROMISSO</button>}
                <button type="button" className="lgw-btn" onClick={() => onAbrir(paginaDoGoogle(dia))}>ABRIR O DIA NO GOOGLE</button>
              </div>
            )}
          </aside>
        </div>
      </section>
    </div>,
    document.body,
  );
}

function Casa({ d, dados, vista, fora, hoje, escolhido, onClick }) {
  const { datas, eventos } = doDia(dados, d);
  const cabem = vista === "semana" ? 6 : 2;
  const classes = ["cal-casa", fora && "is-fora", hoje && "is-hoje", datas.length && "is-data", datas.some((x) => x.tipo === "festa") && "is-festa", [0, 6].includes(diaDaSemana(d)) && "is-fds",
    dados?.conectado && dados.em && leitura(dados, d) === "nao" && "is-nao-li"];
  return (
    <button type="button" data-dia={d} className={classes.filter(Boolean).join(" ")} aria-pressed={escolhido} aria-current={hoje ? "date" : undefined} aria-label={rotuloDoDia(dados, d)}
      tabIndex={escolhido ? 0 : -1} onClick={onClick}>
      <b>{Number(d.slice(8))}</b>
      {datas.slice(0, 1).map((x) => <span key={x.nome} className="cal-data">{x.nome}</span>)}
      {eventos.slice(0, cabem).map((e) => <span key={e.id} className="cal-ev">{!e.dia_todo && e.de === d && <i>{e.inicio}</i>}{e.titulo}</span>)}
      {eventos.length > cabem && <span className="cal-mais">+{eventos.length - cabem}</span>}
      {eventos.length > 0 && <span className="cal-pontos" aria-hidden="true">{eventos.slice(0, 3).map((e) => <i key={e.id} />)}</span>}
    </button>
  );
}

function Dia({ dados, dia, onAbrir }) {
  if (!dados) return null;
  const { datas, eventos } = doDia(dados, dia);
  const nota = notaDoDia(dados, dia);
  return (
    <ul className="cal-lista">
      {datas.map((x) => <li key={`${x.tipo}${x.nome}`} className="is-data"><span aria-hidden="true">{x.tipo === "aniversario" ? "🎂" : "★"}</span><b>{x.nome}</b></li>)}
      {eventos.map((e) => (
        <li key={e.id}>
          <span className="cal-hora">{horaDo(e, dia)}</span>
          <b>{e.titulo}</b>
          {e.local && <small>{e.local}</small>}
          {lembreteDo(e) && <small>{lembreteDo(e)}</small>}
          {e.link && <button type="button" className="lgw-btn cal-editar" aria-label={`Editar ${e.titulo} no Google`} onClick={() => onAbrir(e.link)}>EDITAR</button>}
        </li>
      ))}
      {nota && <li className="is-vazio">{nota}</li>}
    </ul>
  );
}

const VAZIO = { titulo: "", hora: "", minutos: 60, local: "" };

/** Dois passos: preencher e conferir. Só o segundo abre o Google, e nada é gravado por aqui. */
function Novo({ api, dia, onAbrir, onFim }) {
  const [f, setF] = useState(VAZIO);
  const [previa, setPrevia] = useState(null);
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);
  const muda = (campo) => (e) => setF((x) => ({ ...x, [campo]: e.target.value }));
  const conferir = async (e) => {
    e.preventDefault();
    setIndo(true);
    setErro("");
    try {
      setPrevia(await api("/api/calendario/preparar", { method: "POST", body: JSON.stringify({ ...f, minutos: Number(f.minutos), dia }) }));
    } catch (falha) {
      setErro(falha.message || "Não consegui preparar o compromisso.");
    } finally {
      setIndo(false);
    }
  };
  if (previa) {
    return (
      <div className="cal-novo" role="group" aria-label="Conferir o compromisso">
        <b>{previa.titulo}</b>
        <span>{previa.quando}{previa.local ? ` · ${previa.local}` : ""}</span>
        {previa.choque.length > 0 && <small className="is-choque">Bate com {previa.choque.join("; ")}.</small>}
        {previa.sem_conferir && <small className="is-choque" role="status">{previa.sem_conferir}</small>}
        <small>Abro o Google Agenda preenchido. Só entra na agenda quando o senhor tocar em Salvar.</small>
        <div className="cal-acoes">
          <button type="button" className="lgw-btn is-sim" autoFocus onClick={() => { onAbrir(previa.url); onFim(); }}>ABRIR NO GOOGLE</button>
          <button type="button" className="lgw-btn" onClick={() => setPrevia(null)}>MUDAR</button>
          <button type="button" className="lgw-btn" onClick={onFim}>CANCELAR</button>
        </div>
      </div>
    );
  }
  return (
    <form className="cal-novo" onSubmit={conferir}>
      <label>Compromisso<input value={f.titulo} onChange={muda("titulo")} maxLength={120} required autoFocus /></label>
      <div className="cal-dupla">
        <label>Hora<input type="time" value={f.hora} onChange={muda("hora")} /></label>
        <label>Duração<select value={f.minutos} onChange={muda("minutos")} disabled={!f.hora}>{[[30, "30 min"], [60, "1 hora"], [90, "1h30"], [120, "2 horas"], [240, "4 horas"]].map(([v, n]) => <option key={v} value={v}>{n}</option>)}</select></label>
      </div>
      <label>Local (se quiser)<input value={f.local} onChange={muda("local")} maxLength={200} /></label>
      {!f.hora && <small>Sem hora, vale para o dia todo.</small>}
      {erro && <small className="is-choque" role="alert">{erro}</small>}
      <div className="cal-acoes">
        <button type="submit" className="lgw-btn is-sim" disabled={indo || !f.titulo.trim()}>CONFERIR</button>
        <button type="button" className="lgw-btn" onClick={onFim}>CANCELAR</button>
      </div>
    </form>
  );
}
