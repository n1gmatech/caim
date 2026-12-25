// Защита всех адресов /admin/*: без сессии — страница входа. Статические файлы админки
// (index.html, admin.js, data.json) отдаются только после входа.
import {checkSession, passwordOk, loginAllowed, loginFailed, makeSession, sessionCookie, clearCookie, revokeSessions,
        loginPage, setupPage, safeNext, html, json, SEC_HEADERS} from "../../lib/admin.js";

export async function onRequest(ctx) {
  const {request, env} = ctx;
  const url = new URL(request.url);
  const p = url.pathname;
  if (!env.ADMIN_PASSWORD) return html(setupPage(), 503);

  if (p === "/admin/login") {
    if (request.method !== "POST") return html(loginPage("", safeNext(url.searchParams.get("next"))));
    if (!(await loginAllowed(env, request))) return html(loginPage("Слишком много попыток. Подождите 15 минут."), 429);
    const f = await request.formData().catch(() => null);
    const next = safeNext(f && f.get("next"));
    if (!f || !(await passwordOk(env, f.get("password")))) {
      await loginFailed(env, request);
      return html(loginPage("Неверный пароль", next), 401);
    }
    return new Response(null, {status: 303, headers: {...SEC_HEADERS, location: next, "set-cookie": sessionCookie(await makeSession(env))}});
  }
  if (p === "/admin/logout") {
    // выход — только POST со своей страницы: ссылка с чужого сайта не разлогинит и не сбросит сессии
    const origin = request.headers.get("origin");
    if (request.method !== "POST" || (origin && origin !== url.origin)) return new Response(null, {status: 303, headers: {...SEC_HEADERS, location: "/admin/"}});
    if (await checkSession(request, env)) await revokeSessions(env).catch(() => {});
    return new Response(null, {status: 303, headers: {...SEC_HEADERS, location: "/admin/login", "set-cookie": clearCookie()}});
  }
  if (!(await checkSession(request, env))) {
    if (p.endsWith(".json")) return json({error: "Нужен вход"}, 401);
    return new Response(null, {status: 303, headers: {...SEC_HEADERS, location: "/admin/login?next=" + encodeURIComponent(safeNext(p))}});
  }
  const res = await ctx.next();
  const out = new Response(res.body, res);
  for (const [k, v] of Object.entries(SEC_HEADERS)) out.headers.set(k, v);
  return out;
}
