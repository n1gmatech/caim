// Переходы с карточки компании: сайт, телефон, почта. Страница шлёт navigator.sendBeacon при клике.
import {cardOf, countable, bump, HIT_EVENTS} from "../../lib/stats.js";
import {hashIp, firstTime} from "../../lib/limit.js";

export async function onRequestPost({request, env, waitUntil}) {
  const url = new URL(request.url);
  const ref = request.headers.get("referer") || "";
  let from;
  try { from = new URL(ref); } catch { return new Response(null, {status: 204}); }
  if (from.host !== url.host) return new Response(null, {status: 204});
  // запрос должен прийти со страницы сайта: браузер ставит эти заголовки сам, подделать их из страницы нельзя
  const site = request.headers.get("sec-fetch-site");
  if (site && site !== "same-origin") return new Response(null, {status: 204});
  const origin = request.headers.get("origin");
  if (origin && origin !== url.origin) return new Response(null, {status: 204});
  const card = cardOf(from.pathname);
  let b = {};
  try { b = JSON.parse((await request.text()).slice(0, 500)); } catch { /* пусто */ }
  if (card && HIT_EVENTS.includes(b.ev) && b.id === card.id && countable(request)) {
    waitUntil((async () => {
      // один переход каждого типа с одного адреса за 30 минут
      if (await firstTime(`hit:${card.id}:${b.ev}:${await hashIp(request)}`, 1800))
        await bump(env, card.id, b.ev, {lang: card.lang, country: (request.cf && request.cf.country) || ""});
    })().catch(() => {}));
  }
  return new Response(null, {status: 204, headers: {"cache-control": "no-store"}});
}
