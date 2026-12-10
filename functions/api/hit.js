// Переходы с карточки компании: сайт, телефон, почта. Страница шлёт navigator.sendBeacon при клике.
import {cardOf, countable, bump, HIT_EVENTS} from "../../lib/stats.js";

export async function onRequestPost({request, env, waitUntil}) {
  const url = new URL(request.url);
  const ref = request.headers.get("referer") || "";
  let from;
  try { from = new URL(ref); } catch { return new Response(null, {status: 204}); }
  if (from.host !== url.host) return new Response(null, {status: 204});
  const card = cardOf(from.pathname);
  let b = {};
  try { b = JSON.parse(await request.text()); } catch { /* пусто */ }
  if (card && HIT_EVENTS.includes(b.ev) && b.id === card.id && countable(request)) {
    waitUntil(bump(env, card.id, b.ev, {lang: card.lang, country: (request.cf && request.cf.country) || ""}).catch(() => {}));
  }
  return new Response(null, {status: 204, headers: {"cache-control": "no-store"}});
}
