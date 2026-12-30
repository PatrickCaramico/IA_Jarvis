// V9.6.3: um PC de mentira para abrir o App de verdade nos testes: rotas do bloqueio, avisos ao vivo e nada mais.
import { createHash } from "node:crypto";
import { createReadStream, existsSync, statSync } from "node:fs";
import http from "node:http";
import path from "node:path";

const TIPOS = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".json": "application/json" };
export const PIN = "4826";
const NOVO = () => ({ face: "vazio", demoraRosto: 300, temPin: true, tentativas: 0, travado: null, aberta: false, semRede: false, tocando: false,
  demoraPin: 0, demoraDigital: 0, semAlarme: false, demoraAlarme: 0, naoBloqueia: 0, portaoFora: false, // portaoFora: quem responde é o caminho até o PC (502)
  extra: {}, // rota -> resposta pronta, só para aquele teste
  prefs: {}, hoje: {}, pedidos: [], desconhecidas: new Set() });

/** O arquivo pedido, sempre dentro da pasta. Página que não existe cai no index.html; caminho que sai da pasta, em nada. */
export function arquivoDe(pasta, pathname) {
  const raiz = path.resolve(pasta);
  let pedido;
  try { pedido = path.resolve(raiz, `.${path.posix.join("/", decodeURIComponent(pathname).replaceAll("\\", "/"))}`); } catch { return null; }
  if (pedido !== raiz && !pedido.startsWith(raiz + path.sep)) return null;
  return existsSync(pedido) && statSync(pedido).isFile() ? pedido : path.join(raiz, "index.html");
}

/** A resposta é decidida na hora do pedido e chega depois. */
const depois = (ms, r) => new Promise((ok) => setTimeout(() => ok(r), ms));

export async function abrirServidor(pasta) {
  const pc = { ...NOVO(), zerar(mais = {}) { Object.assign(pc, NOVO(), mais); } };
  const telas = new Set();
  const acesso = () => ({ state: pc.aberta ? "unlocked" : "locked", effective: pc.aberta ? "unlocked" : "locked", enforced: true });
  const abrir = (como = "face", sozinho = false) => { pc.aberta = true; pc.abertura = { como, sozinho, em: Date.now() / 1000, ate: Date.now() / 1000 + 43200, atualizou: false }; pc.avisar({ type: "access_state", ...acesso() }); };
  pc.bloquear = () => { pc.aberta = false; pc.avisar({ type: "access_state", ...acesso() }); };
  const rotas = {
    "/api/auth/verify": async (corpo) => {
      const face = pc.face;
      await new Promise((r) => setTimeout(r, pc.demoraRosto));
      if (face === "erro") return [500, { detail: "Não consegui usar a câmera agora." }];
      if (face === "ok") abrir("face", corpo?.trigger === "auto");
      return [200, { verified: face === "ok", saw_face: face !== "vazio", name: face === "ok" ? "Teste" : "", message: "", retry_in: 600, access: acesso() }];
    },
    "/api/auth/pin/status": () => [200, { has_pin: pc.temPin, locked_until: pc.travado }],
    "/api/auth/pin": async (corpo) => {
      if (pc.semRede) return null;
      if (pc.portaoFora) return [502, "<html>Bad Gateway: upstream error</html>"];
      await new Promise((r) => setTimeout(r, pc.demoraPin));
      pc.tentativas += 1;
      if (corpo.pin === PIN && !pc.travado) { abrir("pin"); return [200, { verified: true, name: "Teste", message: "" }]; }
      if (pc.tentativas >= 5) pc.travado = Date.now() / 1000 + 300;
      return [200, { verified: false, message: "PIN incorreto.", locked_until: pc.travado }];
    },
    "/api/auth/device/unlock": async () => {
      await new Promise((r) => setTimeout(r, pc.demoraDigital));
      return pc.semRede ? null : [200, { verified: false, message: "Digital não aceita." }];
    },
    "/api/profile": () => [200, { has_photo: true, name: pc.aberta ? "Teste" : "", access: acesso() }],
    "/api/access": () => [200, acesso()],
    "/api/access/abertura": () => pc.aberta ? [200, { abertura: pc.abertura }] : [403, { code: "locked" }],
    "/api/access/retomar": () => {
      if (!pc.aberta) return [403, { code: "locked" }];
      if (pc.venceu) pc.aberta = false; // V9.6.8: o PC bloqueia ao negar
      return [200, { pode: !pc.venceu, access: acesso() }];
    },
    "/api/access/lock": () => {
      if (pc.naoBloqueia > 0) { pc.naoBloqueia -= 1; return null; }
      pc.aberta = false;
      return [200, acesso()];
    },
    "/api/hoje": () => [200, { acesso: "aberto", modo: null, cartoes: [], atalhos: [], ...pc.hoje }],
    "/api/prefs": (corpo) => [200, { ai_name: "JARVIS", lock_cards: ["weather"], background_style: "blueprint", briefing_curto: true, lock_phrase: "FRASE PRIVADA", ...(corpo.festas ? Object.assign(pc.prefs, corpo) : pc.prefs) }],
    "/api/weather": () => [200, { temperature: 21, description: "nublado", place: "CIDADE PRIVADA" }],
    "/api/alarms/stop": () => [200, {}],
    "/api/alarms/snooze": () => [200, {}],
    "/api/alarms/ringing": () => pc.semAlarme ? null : depois(pc.demoraAlarme, [200, pc.tocando ? { ringing: true, hora: "07:00", rotulo: "ROTULO PRIVADO", snooze_minutes: 9 } : { ringing: false }]),
    "/api/audio": () => [200, { outputs: [], inputs: [], output: "", input: "" }],
    "/api/auth/lock-key": () => [200, { enabled: false }],
    "/api/health": () => [200, { status: "ok", boot_id: "1", services: {} }],
    "/api/system/health-check": () => [200, { version: "x", items: [], took_ms: 1, at: "hoje" }],
  };
  const servidor = http.createServer((req, res) => {
    const { pathname } = new URL(req.url, "http://x");
    let corpo = "";
    req.on("data", (d) => (corpo += d));
    req.on("end", async () => {
      if (pathname.startsWith("/api")) {
        pc.pedidos.push(`${req.method} ${pathname}`);
        if (pc.cala?.includes(pathname)) { req.socket.destroy(); return; } // sem resposta por um instante
        const extra = pc.extra[pathname];
        if (!rotas[pathname] && !extra) pc.desconhecidas.add(pathname);
        const r = extra ? [200, extra] : rotas[pathname] ? await rotas[pathname](corpo ? JSON.parse(corpo) : {}) : [404, { detail: "Rota que o PC de mentira não conhece." }];
        if (!r) { req.socket.destroy(); return; } // o PC sumiu no meio do pedido
        res.writeHead(r[0], { "content-type": "application/json" });
        res.end(JSON.stringify(r[1]));
        return;
      }
      const arquivo = arquivoDe(pasta, pathname);
      if (!arquivo) { res.writeHead(404).end(); return; }
      res.writeHead(200, { "content-type": TIPOS[path.extname(arquivo)] || "application/octet-stream" });
      createReadStream(arquivo).pipe(res);
    });
  });
  servidor.on("upgrade", (req, socket) => {
    const chave = createHash("sha1").update(`${req.headers["sec-websocket-key"]}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest("base64");
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${chave}\r\n\r\n`);
    telas.add(socket);
    socket.on("data", () => enviar(socket, "pong"));
    for (const ev of ["close", "error"]) socket.on(ev, () => telas.delete(socket));
  });
  const enviar = (socket, texto) => {
    const dados = Buffer.from(texto);
    const cabeca = dados.length < 126 ? Buffer.from([0x81, dados.length]) : Buffer.from([0x81, 126, dados.length >> 8, dados.length & 255]);
    if (!socket.destroyed) socket.write(Buffer.concat([cabeca, dados]));
  };
  pc.avisar = (msg) => telas.forEach((s) => enviar(s, JSON.stringify(msg)));
  pc.telas = telas;
  pc.fechar = () => { telas.forEach((s) => s.destroy()); servidor.closeAllConnections(); return new Promise((r) => servidor.close(r)); };
  await new Promise((r) => servidor.listen(0, "127.0.0.1", r));
  pc.url = `http://127.0.0.1:${servidor.address().port}`;
  return pc;
}
