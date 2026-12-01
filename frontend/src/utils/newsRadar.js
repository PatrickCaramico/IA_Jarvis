// V9.6.1: "Radar de notícias" da tela final do briefing. Antes cada tema era um cartão pequeno na grade
// junto com clima e agenda: a manchete cortava em 1 linha ("..."), o logo ocupava meio cartão e a lista não
// dizia a hora. Agora a tela final separa "Seu dia" (o resto) das notícias, que viram grupos por tema, cada
// manchete com fonte, hora e link. Lógica pura aqui (testada em tests/newsRadar.test.js).

/** "AGORA", "HÁ 15 MIN", "HÁ 2 H", "HÁ 3 D" ("" se a data não vier ou for inválida). */
export function timeAgo(iso, now = Date.now()) {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const min = Math.max(0, Math.round((now - t) / 60000));
  if (min < 5) return "AGORA";
  if (min < 60) return `HÁ ${min} MIN`;
  const h = Math.round(min / 60);
  return h < 24 ? `HÁ ${h} H` : `HÁ ${Math.round(h / 24)} D`;
}

/** Separa os cartões do briefing: { day: [...não notícia], news: [...notícias] }, na ordem em que vieram. */
export function splitCards(cards) {
  const day = [];
  const news = [];
  for (const c of cards || []) {
    if (!c) continue;
    (c.kind === "news" ? news : day).push(c);
  }
  return { day, news };
}

const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim();

/**
 * Agrupa os cartões de notícia por tema: [{ key, topic, card, items: [{ title, source, when, link }] }].
 * Tema repetido (dois cartões "Tecnologia") vira um grupo só; manchete repetida no mesmo tema aparece uma vez.
 */
export function newsGroups(cards, now = Date.now()) {
  const groups = [];
  const byTopic = new Map();
  for (const c of cards || []) {
    if (!c || c.kind !== "news") continue;
    const topic = c.title || "Notícias";
    const key = `news:${topic}`;
    let g = byTopic.get(key);
    if (!g) {
      g = { key, topic, card: c, items: [], seen: new Set() };
      byTopic.set(key, g);
      groups.push(g);
    }
    const raw = c.items?.length
      ? c.items
      : c.headline ? [{ title: c.headline, source: c.source, link: c.link, published: c.published }] : [];
    for (const it of raw) {
      const title = String(it?.title || "").trim();
      if (!title || g.seen.has(norm(title))) continue;
      g.seen.add(norm(title));
      g.items.push({
        title,
        source: it.source || "",
        // o item da lista nem sempre traz a data: aí vale a do cartão (a da manchete principal) só no primeiro
        when: timeAgo(it.published || (g.items.length === 0 ? c.published : ""), now),
        link: it.link || "",
      });
    }
  }
  return groups.filter((g) => g.items.length).map(({ seen, ...g }) => g); // eslint-disable-line no-unused-vars
}

/**
 * Quantas colunas a grade "Seu dia" usa ao lado do radar: no máximo 3 (o radar precisa de espaço), de
 * preferência sem deixar um cartão sozinho na última fileira (4 -> 2x2, 5 -> 3+2, 6 -> 2 fileiras de 3).
 */
export function dayColumns(count) {
  if (count <= 3) return Math.max(1, count);
  if (count % 3 !== 1) return 3;
  return count % 2 === 0 ? 2 : 3; // 4 -> 2x2; 7 -> não tem jeito com 2 ou 3, fica 3
}
