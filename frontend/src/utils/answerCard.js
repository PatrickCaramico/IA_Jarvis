// V9.6.2: cartão de consulta (DeepSearchModal). Antes era o mesmo formato para qualquer pergunta: categoria,
// "Resposta estruturada pelo núcleo do JARVIS", um bloco "01 · Resultado da pesquisa · 1 tópicos sintetizados ·
// 2 FONTES · VERIFICADO" e só depois a resposta, pequena. Agora a resposta vem primeiro e o formato acompanha o
// que ela é: um número vira destaque, passos viram lista, comparação vira tabela, pessoa ou lugar ganha foto.
// Puro (sem React), testado em tests/answerCard.test.js.

// "Certo, senhor Patrick" sozinho não é resposta (a IA às vezes abre assim)
const POLITE_ONLY = /^(certo|claro|pois n[aã]o|com prazer|perfeito|entendido|ok)[,!.\s]*(senhor)?[\s\w]{0,20}[.!]?$/i;
// frases que falam da própria tela ("a escalação completa está na tela, senhor"): não são conteúdo
const UI_TALK = /\b(na tela|no painel|no cart[aã]o|aqui ao lado)\b/i;
// enfeites que o backend antigo mandava como tópico
const FILLER = /^(s[ií]ntese estruturada|consulte mais desdobramentos)/i;
// fontes de mentira de versões antigas (página inicial do Google/Wikipédia, sem a matéria)
const FAKE_SOURCE = /^(google pesquisa|fontes verificadas)$/i;

/** Texto principal do cartão: a resposta inteira (V9.6.2) ou, em cartões antigos, o resumo. */
export function answerText(data = {}) {
  const raw = String(data.answer || data.summary || "").trim();
  if (!raw || POLITE_ONLY.test(raw)) return "";
  return raw;
}

/** Tópicos que valem mostrar: sem os que repetem a resposta, falam da tela ou são enfeite. */
export function usefulBullets(data = {}, answer = answerText(data)) {
  const seen = norm(answer);
  return (Array.isArray(data.bullets) ? data.bullets : [])
    .map((b) => String(b || "").trim().replace(/\.$/, ""))
    .filter((b) => b.length > 2 && !UI_TALK.test(b) && !FILLER.test(b) && !seen.includes(norm(b)));
}

function norm(s) {
  return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();
}

/** Domínio legível ("ge.globo.com" → "ge.globo.com"; "www.tudogostoso.com.br" → "tudogostoso.com.br"). */
export function hostOf(value) {
  const s = String(value || "").trim();
  if (!s) return "";
  try {
    const u = new URL(/^https?:\/\//i.test(s) ? s : `https://${s}`);
    if (!u.hostname.includes(".") || /\s/.test(s.replace(/^https?:\/\//i, "").split("/")[0])) return "";
    return u.hostname.replace(/^www\./i, "").toLowerCase();
  } catch {
    return "";
  }
}

// a pesquisa do Google (Gemini) devolve links de redirecionamento: o site de verdade vem no nome
const REDIRECT_HOST = /(vertexaisearch\.cloud\.google\.com|google\.com)$/i;

/** Fontes como chips: nome do site, ícone e link. Junta repetidas e tira as de mentira. */
export function sourceChips(sources = [], max = 6) {
  const out = [];
  const seen = new Set();
  for (const s of Array.isArray(sources) ? sources : []) {
    if (!s || typeof s !== "object") continue;
    const name = String(s.name || "").trim();
    if (FAKE_SOURCE.test(name)) continue;
    const url = String(s.url || "").trim();
    const fromName = /\s/.test(name) ? "" : hostOf(name);
    const fromUrl = hostOf(url);
    const host = fromName || (REDIRECT_HOST.test(fromUrl) ? "" : fromUrl);
    const label = host || name || fromUrl;
    if (!label) continue;
    const key = (host || label).toLowerCase();
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({
      label: label.length > 28 ? `${label.slice(0, 27)}…` : label,
      url: /^https?:\/\//i.test(url) ? url : host ? `https://${host}` : "",
      icon: host ? `https://${host}/favicon.ico` : "",
      initial: (label.replace(/^www\./i, "")[0] || "•").toUpperCase(),
      title: String(s.headline || name || host || "").trim(),
    });
    if (out.length >= max) break;
  }
  return out;
}

// número com unidade: "330 metros", "R$ 5,70", "47%", "1,42 m", "6,5 bilhões de sóis"
const NUMBER_RE = /(?:R\$\s?|US\$\s?|€\s?)?\d+(?:[.\s]\d{3})*(?:,\d+)?(?!\d)/i;
// "de ..." só depois de mil/milhões ("6,5 bilhões de sóis"); "330 metros de altura" fica "330 metros"
const UNIT_RE = /^\s?(?:(?:mil|milh(?:ão|ões)|bilh(?:ão|ões)|trilh(?:ão|ões))(?:\s+de\s+[a-zà-ú]+)?|%|°c?|ºc?|graus?|metros?|m\b|km\/h|km|kg|g\b|cm|mm|anos?|meses|dias?|horas?|minutos?|segundos?|reais|d[oó]lares|euros|habitantes|pessoas|polegadas|mah|gb|tb|calorias|kcal|litros?|pontos|gols|votos)/i;
const QUANT_Q = /^(quanto|quantos|quantas|qual (?:[ée] )?(?:a|o) (?:altura|tamanho|valor|pre[cç]o|idade|popula[cç][aã]o|dist[aâ]ncia|temperatura|peso|velocidade|cota[cç][aã]o|area|[aá]rea|capacidade|placar|resultado)|quando|em que ano|que horas|que dia)/i;

/** O número principal da resposta ("330 metros"), ou "" se não houver um claro. */
export function keyFigure(answer) {
  const text = String(answer || "");
  const m = NUMBER_RE.exec(text);
  if (!m) return "";
  const rest = text.slice(m.index + m[0].length);
  const unit = UNIT_RE.exec(rest);
  const figure = (m[0] + (unit ? unit[0] : "")).trim();
  if (!unit && !/[$€]/.test(m[0]) && !/^\d{4}$/.test(m[0])) return ""; // número solto (ex.: "3-4-3") não é destaque
  return figure;
}

/** Linhas de comparação "Tela: iPhone 16 6,1 | Galaxy S25 6,2" → tabela com cabeçalho. */
export function compareTable(bullets = []) {
  const rows = bullets.map((b) => {
    const m = /^([^:|]{2,40}):\s*(.+)$/.exec(b);
    if (!m) return null;
    const cells = m[2].split(/\s*(?:\||\bvs\.?\b|×)\s*/i).map((c) => c.trim()).filter(Boolean);
    return cells.length >= 2 ? { label: m[1].trim(), cells } : null;
  });
  if (rows.length < 2 || rows.some((r) => !r) || new Set(rows.map((r) => r.cells.length)).size !== 1) return null;
  const n = rows[0].cells.length;
  // cabeçalho: o começo que todas as linhas repetem em cada coluna ("iPhone 16 ...", "Galaxy S25 ...")
  const head = [];
  for (let c = 0; c < n; c += 1) {
    const words = rows.map((r) => r.cells[c].split(/\s+/));
    let k = 0;
    while (k < words[0].length - 1 && words.every((w) => k < w.length - 1 && w[k] === words[0][k])) k += 1;
    head.push(k ? words[0].slice(0, k).join(" ") : "");
  }
  return {
    head,
    rows: rows.map((r) => ({
      label: r.label,
      cells: r.cells.map((cell, c) => (head[c] ? cell.split(/\s+/).slice(head[c].split(" ").length).join(" ") : cell)),
    })),
  };
}

const PROFILE_Q = /^(quem (?:foi|[ée]|era|s[aã]o)|onde fica|onde [ée]|o que [ée] (?:a cidade|o pa[ií]s)|me fala (?:de|do|da|sobre)|fale (?:de|do|da|sobre))\s+(.+)$/i;

/** Pessoa ou lugar da pergunta ("Quem foi Santos Dumont" → "Santos Dumont"), para buscar uma foto. */
export function profileSubject(title) {
  const t = String(title || "").trim().replace(/[?.!]+$/, "");
  const m = PROFILE_Q.exec(t);
  if (!m) return "";
  const subject = m[2].replace(/^(o|a|os|as)\s+/i, "").trim();
  if (subject.split(/\s+/).length > 5 || subject.length < 3) return "";
  return subject;
}

/**
 * Qual desenho usar:
 *  - "metrics": placar/apuração com valores de verdade (ex.: eleição)
 *  - "fact": pergunta de número/data com resposta curta → número grande
 *  - "table": tópicos que comparam duas ou mais coisas
 *  - "steps": passo a passo / receita (lista numerada)
 *  - "list": três ou mais tópicos
 *  - "profile": pessoa ou lugar (foto ao lado, quando houver)
 *  - "text": o resto (resposta grande e legível)
 */
export function pickLayout(data = {}) {
  const answer = answerText(data);
  const bullets = usefulBullets(data, answer);
  const metrics = (Array.isArray(data.metrics) ? data.metrics : []).filter(
    (m) => m && m.value && !/FONTES?$|ETAPAS$/i.test(String(m.value)),
  );
  const title = String(data.title || data.query || "");
  const base = { answer, bullets, metrics: [], figure: "", table: null, subject: "", image: String(data.image || "") };
  if (metrics.length >= 2) return { ...base, kind: "metrics", metrics };
  const table = compareTable(bullets);
  if (table) return { ...base, kind: "table", table };
  const figure = keyFigure(answer);
  if (figure && answer.length <= 220 && (QUANT_Q.test(title) || answer.length <= 120)) return { ...base, kind: "fact", figure };
  if (data.kind === "steps" && bullets.length >= 2) return { ...base, kind: "steps" };
  const subject = profileSubject(title);
  if (base.image || subject) return { ...base, kind: "profile", subject };
  if (bullets.length >= 3) return { ...base, kind: "list" };
  return { ...base, kind: "text" };
}

/** Linha discreta sob o título: o tipo e a hora ("Pesquisa na web · 14:01"). */
export function kicker(data = {}, sources = 0) {
  const cat = String(data.category || "").toUpperCase();
  let label = "Resposta";
  if (/RECEITA/.test(cat)) label = "Receita";
  else if (/GUIA|PASSO/.test(cat)) label = "Passo a passo";
  else if (/DOSSI/.test(cat)) label = "Dossiê";
  else if (/ELEI/.test(cat)) label = "Apuração";
  else if (/NAVEGADOR|GOOGLE|PESQUISA/.test(cat) || sources > 0) label = "Pesquisa na web";
  return [label, data.time].filter(Boolean).join(" · ");
}
