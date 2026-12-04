// Единый адрес сайта: caim.pages.dev и www → https://centralasiainsurance.org (301).
// Так поисковики и ИИ-системы видят одну каноническую версию каждой страницы.
// Превью-сборки (<hash>.caim.pages.dev) не перенаправляются — на них удобно проверять изменения.
const CANONICAL = "centralasiainsurance.org";
const REDIRECT_HOSTS = new Set(["caim.pages.dev", "www.centralasiainsurance.org"]);

export async function onRequest({ request, next }) {
  const url = new URL(request.url);
  if (REDIRECT_HOSTS.has(url.hostname) && (request.method === "GET" || request.method === "HEAD")) {
    url.protocol = "https:";
    url.hostname = CANONICAL;
    url.port = "";
    return Response.redirect(url.toString(), 301);
  }
  return next();
}
