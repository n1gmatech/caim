// Единый адрес сайта: caim.pages.dev и www → https://centralasiainsurance.org (301).
// Так поисковики и ИИ-системы видят одну каноническую версию каждой страницы.
// Превью-сборки (<hash>.caim.pages.dev) не перенаправляются — на них удобно проверять изменения.
// Здесь же счётчик просмотров карточек компаний (lib/stats.js): после ответа, не задерживая страницу.
import {cardOf, countable, bump} from "../lib/stats.js";
import {hashIp, firstTime} from "../lib/limit.js";

const CANONICAL = "centralasiainsurance.org";
const REDIRECT_HOSTS = new Set(["caim.pages.dev", "www.centralasiainsurance.org"]);

export async function onRequest({ request, next, env, waitUntil }) {
  const url = new URL(request.url);
  if (REDIRECT_HOSTS.has(url.hostname) && (request.method === "GET" || request.method === "HEAD")) {
    url.protocol = "https:";
    url.hostname = CANONICAL;
    url.port = "";
    return Response.redirect(url.toString(), 301);
  }
  const res = await next();
  if (request.method === "GET" && res.status === 200 && url.hostname === CANONICAL) {
    const card = cardOf(url.pathname);
    if (card && countable(request)) {
      const country = (request.cf && request.cf.country) || "";
      // один просмотр карточки с одного адреса за 30 минут: обновления страницы и накрутка не считаются
      waitUntil((async () => {
        if (await firstTime(`view:${card.id}:${await hashIp(request)}`, 1800))
          await bump(env, card.id, "view", {lang: card.lang, country});
      })().catch(() => {}));
    }
  }
  return res;
}
