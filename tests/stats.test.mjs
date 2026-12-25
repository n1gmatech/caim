// Счётчик карточек: что считается, что нет, и сводка для админки.
import test from "node:test";
import assert from "node:assert/strict";
import {cardOf, countable, bump, report} from "../lib/stats.js";

const kv = () => { const m = new Map();
  return {getWithMetadata: async k => m.has(k) ? {value: "", metadata: m.get(k)} : {value: null, metadata: null},
          put: async (k, v, o) => m.set(k, o.metadata),
          list: async ({prefix}) => ({keys: [...m.keys()].filter(k => k.startsWith(prefix)).map(name => ({name, metadata: m.get(name)})), list_complete: true})}; };
const req = (ua, h = {}) => new Request("https://centralasiainsurance.org/ru/companies/kz-halyk-life/", {headers: {"user-agent": ua, ...h}});

test("считаются только карточки компаний", () => {
  assert.deepEqual(cardOf("/ru/companies/kz-halyk-life/"), {lang: "ru", id: "kz-halyk-life"});
  assert.deepEqual(cardOf("/en/companies/tj-bima/"), {lang: "en", id: "tj-bima"});
  for (const p of ["/ru/companies/", "/ru/companies/obrazec/", "/ru/companies/compare/", "/ru/kz/", "/ru/companies/x/y/"]) assert.equal(cardOf(p), null, p);
});

test("боты, предзагрузка и редакция не считаются", () => {
  assert.ok(countable(req("Mozilla/5.0 (Windows NT 10.0) Chrome/130")));
  assert.ok(!countable(req("Mozilla/5.0 (compatible; Googlebot/2.1)")));
  assert.ok(!countable(req("")));
  assert.ok(!countable(req("Mozilla/5.0 Chrome", {"sec-purpose": "prefetch"})));
  assert.ok(!countable(req("Mozilla/5.0 Chrome", {cookie: "a=1; caim_admin=123.abc"})));
});

test("сводка по компаниям, странам и дням", async () => {
  const env = {QUESTIONS: kv()};
  const now = Date.parse("2026-12-10T10:00:00Z");
  await bump(env, "kz-halyk-life", "view", {lang: "ru", country: "KZ", now, flushNow: true});
  await bump(env, "kz-halyk-life", "view", {lang: "en", country: "DE", now, flushNow: true});
  await bump(env, "kz-halyk-life", "site", {lang: "ru", country: "KZ", now, flushNow: true});
  await bump(env, "tj-bima", "view", {lang: "ru", country: "", now: now - 40 * 864e5, flushNow: true});
  const r = await report(env, 30, now);
  assert.equal(r.total.view, 2);
  assert.equal(r.total.site, 1);
  assert.deepEqual(r.companies["kz-halyk-life"].c, {KZ: 1, DE: 1});
  assert.deepEqual(r.companies["kz-halyk-life"].l, {ru: 1, en: 1});
  assert.equal(r.daily["2026-12-10"], 2);
  assert.equal(r.companies["tj-bima"], undefined);
});

test("без хранилища — ничего не ломается", async () => {
  await bump({}, "x-y", "view");
  assert.equal((await report({})).unavailable, true);
});
