// Счётчик карточек компаний: просмотры страниц /ru|en/companies/<id>/ и переходы с карточки
// (сайт, телефон, почта). Без cookies и без данных о посетителе: на каждый день, компанию и событие
// одна запись KV, в её metadata — число и разбивка по странам (cf.country) и языку страницы.
// Запись всего в metadata: админка читает отчёт одним списком ключей, без чтения значений.
// Хранилище: KV STATS, если его подключат отдельно, иначе общее QUESTIONS (ключи с префиксом v:).

export const HIT_EVENTS = ["site", "phone", "email"];
const BOT = /bot|crawl|spider|slurp|preview|monitor|curl|wget|python|httpclient|headless|lighthouse|facebookexternalhit|embedly|whatsapp|telegram|vkshare|pinterest|semrush|ahrefs|scan/i;
const CARD_RE = /^\/(ru|en)\/companies\/([a-z0-9][a-z0-9-]{1,60})\/$/;
const NOT_CARDS = new Set(["obrazec", "podtverdit", "compare"]);
const KEEP_DAYS = 400;
const MAX_COUNTRIES = 40;

export function cardOf(pathname) {
  const m = CARD_RE.exec(pathname || "");
  return m && !NOT_CARDS.has(m[2]) ? {lang: m[1], id: m[2]} : null;
}

export function countable(request) {
  const ua = request.headers.get("user-agent") || "";
  if (!ua || BOT.test(ua)) return false;
  const purpose = request.headers.get("sec-purpose") || request.headers.get("purpose") || "";
  if (/prefetch|prerender/i.test(purpose)) return false;
  // редакция, вошедшая в админку, сама себя не считает
  if (/(?:^|;\s*)caim_admin=/.test(request.headers.get("cookie") || "")) return false;
  return true;
}

export const statsKv = env => env.STATS || env.QUESTIONS || null;

export async function bump(env, id, ev, {lang = "", country = "", now = Date.now()} = {}) {
  const kv = statsKv(env);
  if (!kv) return;
  const key = `v:${new Date(now).toISOString().slice(0, 10)}:${id}:${ev}`;
  const cur = await kv.getWithMetadata(key);
  const m = (cur && cur.metadata) || {n: 0, c: {}, l: {}};
  m.n = (m.n || 0) + 1;
  m.c = m.c || {};
  m.l = m.l || {};
  const cc = /^[A-Z]{2}$/.test(country) ? country : "XX";
  if (cc in m.c || Object.keys(m.c).length < MAX_COUNTRIES) m.c[cc] = (m.c[cc] || 0) + 1;
  if (lang) m.l[lang] = (m.l[lang] || 0) + 1;
  await kv.put(key, "", {metadata: m, expirationTtl: KEEP_DAYS * 86400});
}

// Сводка за период: по компаниям (просмотры, переходы, страны) и по дням
export async function report(env, days = 30, now = Date.now()) {
  const kv = statsKv(env);
  const out = {days, since: new Date(now - (days - 1) * 86400e3).toISOString().slice(0, 10), companies: {}, daily: {}, total: {view: 0, site: 0, phone: 0, email: 0}};
  if (!kv) return {...out, unavailable: true};
  let cursor;
  for (let i = 0; i < 200; i++) {
    const r = await kv.list({prefix: "v:", limit: 1000, cursor});
    for (const k of r.keys) {
      const [, day, id, ev] = k.name.split(":");
      if (!day || day < out.since || !k.metadata) continue;
      const n = k.metadata.n || 0;
      const co = out.companies[id] || (out.companies[id] = {view: 0, site: 0, phone: 0, email: 0, c: {}, l: {}});
      co[ev] = (co[ev] || 0) + n;
      out.total[ev] = (out.total[ev] || 0) + n;
      if (ev === "view") {
        out.daily[day] = (out.daily[day] || 0) + n;
        for (const [cc, x] of Object.entries(k.metadata.c || {})) co.c[cc] = (co.c[cc] || 0) + x;
        for (const [l, x] of Object.entries(k.metadata.l || {})) co.l[l] = (co.l[l] || 0) + x;
      }
    }
    if (r.list_complete) break;
    cursor = r.cursor;
  }
  return out;
}
