// Проверка функций админки без Cloudflare: вход, сессия, защита API, ограничения путей.
// Запуск: node --test tests/admin_functions.test.mjs (pytest запускает его сам, если есть node).
import test from "node:test";
import assert from "node:assert/strict";
import * as A from "../lib/admin.js";
const mw = await import("../functions/admin/_middleware.js");
const api = await import("../functions/api/admin/[[route]].js");

const kv = () => { const m = new Map(); return {get: async k => m.get(k) ?? null, put: async (k, v) => m.set(k, v)}; };
const env = (x = {}) => ({ADMIN_PASSWORD: "secret-1", ADMIN_GITHUB_TOKEN: "t", RATE: kv(), ...x});
const next = async () => new Response("static");
const login = async e => {
  const r = await mw.onRequest({request: new Request("https://s.org/admin/login", {method: "POST", body: new URLSearchParams({password: "secret-1", next: "/admin/"})}), env: e, next});
  return r.headers.get("set-cookie").split(";")[0];
};

test("без пароля в окружении админка выключена", async () => {
  const r = await mw.onRequest({request: new Request("https://s.org/admin/"), env: {}, next});
  assert.equal(r.status, 503);
});

test("без сессии — на вход, data.json — 401", async () => {
  const e = env();
  let r = await mw.onRequest({request: new Request("https://s.org/admin/"), env: e, next});
  assert.equal(r.status, 303);
  assert.match(r.headers.get("location"), /^\/admin\/login/);
  r = await mw.onRequest({request: new Request("https://s.org/admin/data.json"), env: e, next});
  assert.equal(r.status, 401);
});

test("неверный пароль не пускает, после 8 попыток — блок", async () => {
  const e = env();
  for (let i = 0; i < 8; i++) {
    const r = await mw.onRequest({request: new Request("https://s.org/admin/login", {method: "POST", body: new URLSearchParams({password: "x"})}), env: e, next});
    assert.equal(r.status, 401);
  }
  const r = await mw.onRequest({request: new Request("https://s.org/admin/login", {method: "POST", body: new URLSearchParams({password: "secret-1"})}), env: e, next});
  assert.equal(r.status, 429);
  (await import("../lib/limit.js"))._reset();
});

test("верный пароль даёт сессию, с ней открываются страницы", async () => {
  const e = env(), c = await login(e);
  const r = await mw.onRequest({request: new Request("https://s.org/admin/", {headers: {cookie: c}}), env: e, next});
  assert.equal(await r.text(), "static");
  assert.equal(r.headers.get("cache-control"), "no-store");
  assert.match(r.headers.get("x-robots-tag"), /noindex/);
});

test("смена пароля обнуляет сессии, поддельная и просроченная не проходят", async () => {
  const e = env(), c = await login(e);
  assert.equal(await A.checkSession(new Request("https://s.org/", {headers: {cookie: c}}), {...e, ADMIN_PASSWORD: "other"}), false);
  const [exp] = c.split("=")[1].split(".");
  assert.equal(await A.checkSession(new Request("https://s.org/", {headers: {cookie: `caim_admin=${exp}.AAAA`}}), e), false);
  assert.equal(await A.checkSession(new Request("https://s.org/", {headers: {cookie: c}}), e, Date.now() + 13 * 3600e3), false);
});

test("возврат после входа — только внутрь админки", () => {
  assert.equal(A.safeNext("//evil.com"), "/admin/");
  assert.equal(A.safeNext("https://evil.com"), "/admin/");
  assert.equal(A.safeNext("/admin/#/profiles"), "/admin/#/profiles");
});

test("API: без сессии 401, POST без заголовка и с чужим Origin — отказ", async () => {
  const e = env();
  let r = await api.onRequest({request: new Request("https://s.org/api/admin/status"), env: e, params: {route: ["status"]}});
  assert.equal(r.status, 401);
  const c = await login(e);
  r = await api.onRequest({request: new Request("https://s.org/api/admin/file", {method: "POST", headers: {cookie: c}, body: "{}"}), env: e, params: {route: ["file"]}});
  assert.equal(r.status, 400);
  r = await api.onRequest({request: new Request("https://s.org/api/admin/file", {method: "POST", headers: {cookie: c, "x-caim-admin": "1", origin: "https://evil.com"}, body: "{}"}), env: e, params: {route: ["file"]}});
  assert.equal(r.status, 403);
});

test("пути: только content/, без кода, настроек и выхода из папки", () => {
  for (const p of ["content/licenses.yaml", "content/news/ru/2026-01-01-x.md"]) assert.ok(A.pathOk(p, A.FILE_RE), p);
  for (const p of ["config/site.yaml", "config/sources.yaml", ".github/workflows/deploy.yml", "site/build.py", "functions/api/ask.js", "content/../site/build.py", "content//x.yaml", "content/x.js"]) assert.ok(!A.pathOk(p, A.FILE_RE), p);
  assert.ok(A.pathOk("site/static/logos/kz-halyk-life.png", A.LOGO_RE));
  assert.ok(!A.pathOk("site/static/logos/x.svg", A.LOGO_RE));
  assert.ok(!A.pathOk("site/static/app.js", A.LOGO_RE));
});

test("логотип принимается по сигнатуре файла", () => {
  assert.equal(A.imageKind(Uint8Array.from([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10, 0])), "png");
  assert.equal(A.imageKind(Uint8Array.from([0xff, 0xd8, 0xff, 0xe0])), "jpg");
  assert.equal(A.imageKind(new TextEncoder().encode("<svg onload=alert(1)>")), null);
});

test("запись файла уходит в GitHub с версией файла", async () => {
  const e = env(), c = await login(e);
  const calls = [];
  const real = globalThis.fetch;
  globalThis.fetch = async (u, o) => { calls.push([u, o]); return new Response(JSON.stringify({content: {sha: "s2"}, commit: {sha: "c".repeat(40), html_url: "#"}})); };
  try {
    const r = await api.onRequest({request: new Request("https://s.org/api/admin/file", {method: "POST",
      headers: {cookie: c, "x-caim-admin": "1", origin: "https://s.org", "content-type": "application/json"},
      body: JSON.stringify({path: "content/licenses.yaml", content: "checked: \"2026-12-09\"\r\n", sha: "s1", message: "сверка"})}), env: e, params: {route: ["file"]}});
    assert.equal(r.status, 200);
    const [u, o] = calls[0];
    assert.match(u, /\/repos\/n1gmatech\/caim\/contents\/content\/licenses\.yaml$/);
    const b = JSON.parse(o.body);
    assert.equal(b.sha, "s1");
    assert.equal(b.message, "Админка: сверка");
    assert.equal(A.fromB64(b.content), "checked: \"2026-12-09\"\n");
  } finally { globalThis.fetch = real; }
});
