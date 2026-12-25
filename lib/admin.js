// Админка CAIM: вход по паролю, подписанная сессия, доступ к репозиторию через GitHub API.
// Секреты задаются в Cloudflare Pages (их переносит deploy.yml из секретов GitHub):
//   ADMIN_PASSWORD     — пароль входа (смена пароля завершает все открытые сессии);
//   ADMIN_GITHUB_TOKEN — fine-grained токен GitHub только на этот репозиторий:
//                        Contents, Pull requests, Actions — Read and write; Metadata — Read.
// Необязательно: ADMIN_REPO (по умолчанию n1gmatech/caim).
// Сайт статический: всё, что меняется в админке, — коммит в main, после него сайт пересобирается сам.

export const SESSION_COOKIE = "caim_admin";
const SESSION_HOURS = 4;
const LOGIN_TRIES = 8;           // попыток входа с одного адреса за 15 минут
const enc = new TextEncoder();

export const repoOf = env => env.ADMIN_REPO || "n1gmatech/caim";

// ---------- подписи и сессия ----------
const b64url = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");

async function hmac(secret, msg) {
  const key = await crypto.subtle.importKey("raw", enc.encode(secret), {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
  return b64url(await crypto.subtle.sign("HMAC", key, enc.encode(msg)));
}

// Ключ подписи — отдельный случайный секрет ADMIN_SESSION_SECRET (если задан): тогда по украденному cookie
// нельзя подобрать пароль офлайн. Без него ключ выводится из пароля, как раньше.
const secretOf = env => env.ADMIN_SESSION_SECRET ? "caim-admin-v2:" + env.ADMIN_SESSION_SECRET : "caim-admin-v1:" + (env.ADMIN_PASSWORD || "");

// «Эпоха» сессий: кнопка «Выйти» её меняет, и все выданные раньше cookie перестают действовать
async function epochOf(env) {
  if (!env.RATE) return "0";
  try { return (await env.RATE.get("admin:epoch")) || "0"; } catch { return "0"; }
}

export async function revokeSessions(env) {
  if (env.RATE) await env.RATE.put("admin:epoch", String(Date.now()));
}

export async function makeSession(env, now = Date.now()) {
  const exp = now + SESSION_HOURS * 3600 * 1000;
  const ep = await epochOf(env);
  return `${exp}.${ep}.${await hmac(secretOf(env), `session:${exp}:${ep}`)}`;
}

// сравнение за постоянное время: строки одной длины сравниваются целиком
function same(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let d = 0;
  for (let i = 0; i < a.length; i++) d |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return d === 0;
}

function cookieOf(request, name) {
  const c = request.headers.get("cookie") || "";
  for (const part of c.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === name) return v.join("=");
  }
  return null;
}

export async function checkSession(request, env, now = Date.now()) {
  if (!env.ADMIN_PASSWORD) return false;
  const t = cookieOf(request, SESSION_COOKIE);
  if (!t) return false;
  const [exp, ep, sig] = t.split(".");
  if (!/^\d{13}$/.test(exp || "") || Number(exp) < now || !/^\d{1,13}$/.test(ep || "")) return false;
  if (ep !== await epochOf(env)) return false;
  return same(sig, await hmac(secretOf(env), `session:${exp}:${ep}`));
}

export async function passwordOk(env, pw) {
  if (!env.ADMIN_PASSWORD || typeof pw !== "string" || !pw) return false;
  // сравниваем подписи, а не строки — время сравнения не зависит от совпадающих символов
  return same(await hmac("pw", pw), await hmac("pw", env.ADMIN_PASSWORD));
}

const ipOf = request => request.headers.get("cf-connecting-ip") || "0";

// Попытки входа считаются в кеше дата-центра (lib/limit.js): KV на бесплатном плане может исчерпать
// лимит записей, и тогда защита от подбора отключилась бы. Кроме лимита на адрес есть общий
// потолок неудачных попыток — он тормозит перебор с множества адресов (ротация IPv6).
const LOGIN_TRIES_ALL = 40;
const slot = () => Math.floor(Date.now() / 900e3);

export async function loginAllowed(env, request) {
  const {peek, hashIp} = await import("./limit.js");
  if ((await peek(`al-all:${slot()}`)) >= LOGIN_TRIES_ALL) return false;
  return (await peek(`al:${await hashIp(request, "login")}:${slot()}`)) < LOGIN_TRIES;
}

export async function loginFailed(env, request) {
  const {incr, hashIp} = await import("./limit.js");
  await incr(`al:${await hashIp(request, "login")}:${slot()}`, 900);
  await incr(`al-all:${slot()}`, 900);
}

export const sessionCookie = token =>
  `${SESSION_COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${SESSION_HOURS * 3600}`;
export const clearCookie = () => `${SESSION_COOKIE}=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0`;

// ---------- ответы ----------
export const SEC_HEADERS = {
  "cache-control": "no-store",
  "x-robots-tag": "noindex, nofollow",
  "x-frame-options": "DENY",
  "referrer-policy": "same-origin",
  "content-security-policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
  "strict-transport-security": "max-age=31536000; includeSubDomains",
  "x-content-type-options": "nosniff",
};

export const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), {status, headers: {...SEC_HEADERS, "content-type": "application/json; charset=utf-8"}});

export const html = (body, status = 200, extra = {}) =>
  new Response(body, {status, headers: {...SEC_HEADERS, "content-type": "text/html; charset=utf-8", ...extra}});

const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

const PAGE_CSS = `*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f7f5f0;color:#1d1b17;font:400 15px/1.5 "IBM Plex Sans",system-ui,sans-serif}
.box{width:min(380px,calc(100vw - 32px));padding:32px;background:#fffdf9;border:1px solid rgba(29,27,23,.12);border-radius:16px}
.mark{display:flex;align-items:center;gap:8px;font-weight:600;margin-bottom:24px}.mark i{width:20px;height:20px;border-radius:4px;background:#1f4e9c;color:#fff;display:grid;place-items:center;font:500 11px monospace;font-style:normal}
h1{font:600 22px/1.3 "Source Serif 4",Georgia,serif;margin:0 0 8px}p{margin:0 0 20px;color:#57534b;font-size:14px}
label{display:block;font-size:13px;color:#57534b;margin-bottom:6px}input{width:100%;height:44px;padding:0 12px;border:1px solid rgba(29,27,23,.2);border-radius:10px;font:inherit;background:#fff}
input:focus{outline:2px solid #1f4e9c;outline-offset:1px}button{margin-top:16px;width:100%;height:44px;border:0;border-radius:10px;background:#1f4e9c;color:#fff;font:inherit;font-weight:500;cursor:pointer}
.err{color:#9b3b2f;font-size:14px;margin:12px 0 0}code{font:13px monospace;background:#efece4;padding:1px 4px;border-radius:4px}ol{padding-left:20px;font-size:14px;color:#57534b}`;

export function loginPage(error = "", next = "/admin/") {
  return `<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Вход · CAIM</title><style>${PAGE_CSS}</style></head><body>
<form class="box" method="post" action="/admin/login"><div class="mark"><i>CA</i>CAIM</div>
<h1>Админка сайта</h1><p>Только для редакции</p>
<label for="pw">Пароль</label><input id="pw" name="password" type="password" autocomplete="current-password" required autofocus>
<input type="hidden" name="next" value="${esc(next)}">
<button type="submit">Войти</button>${error ? `<p class="err" role="alert">${esc(error)}</p>` : ""}</form></body></html>`;
}

export function setupPage() {
  return `<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Админка не настроена · CAIM</title><style>${PAGE_CSS}</style></head><body>
<div class="box"><div class="mark"><i>CA</i>CAIM</div><h1>Админка ещё не включена</h1>
<p>Нужно задать пароль. В репозитории на GitHub: Settings → Secrets and variables → Actions → New repository secret.</p>
<ol><li><code>ADMIN_PASSWORD</code> — пароль входа</li><li><code>ADMIN_GITHUB_TOKEN</code> — токен для сохранения изменений</li></ol>
<p>Затем запустите публикацию (Actions → deploy → Run workflow) — секреты попадут на сайт.</p></div></body></html>`;
}

// безопасный адрес возврата после входа: только страницы админки
export const safeNext = n => (typeof n === "string" && /^\/admin\/[A-Za-z0-9/_\-#?=&.]*$/.test(n) && !n.includes("//")) ? n : "/admin/";

// ---------- GitHub ----------
export async function gh(env, path, opts = {}) {
  const r = await fetch("https://api.github.com" + path, {
    method: opts.method || "GET",
    headers: {
      "authorization": `Bearer ${env.ADMIN_GITHUB_TOKEN}`,
      "accept": "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "caim-admin",
      ...(opts.body ? {"content-type": "application/json"} : {}),
    },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const text = await r.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = {message: text.slice(0, 200)}; }
  if (!r.ok) {
    const e = new Error((data && data.message) || `GitHub ${r.status}`);
    e.status = r.status;
    throw e;
  }
  return data;
}

export const toB64 = str => {
  const bytes = enc.encode(str);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
};
export const fromB64 = b64 => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\s/g, "")), c => c.charCodeAt(0)));

// Что можно читать и менять из админки: тексты и данные сайта, но не код и не автоматика.
// config/ (источники, порог автопубликации) из админки не меняется — только через ревью в GitHub
export const FILE_RE = /^content\/[A-Za-z0-9._\-/]+\.(ya?ml|md)$/;
export const DIR_RE = /^content(\/[A-Za-z0-9._\-]+)*$/;
export const LOGO_RE = /^site\/static\/logos\/[a-z0-9][a-z0-9-]*\.(png|jpe?g|webp)$/;
export const pathOk = (p, re) => typeof p === "string" && re.test(p) && !p.includes("..") && !p.includes("//");

// Картинку принимаем только по сигнатуре файла: PNG, JPEG, WebP (SVG — нет: он может нести скрипт)
export function imageKind(bytes) {
  if (bytes.length > 8 && bytes[0] === 0x89 && bytes[1] === 0x50 && bytes[2] === 0x4e && bytes[3] === 0x47) return "png";
  if (bytes.length > 3 && bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff) return "jpg";
  if (bytes.length > 12 && String.fromCharCode(...bytes.subarray(0, 4)) === "RIFF" && String.fromCharCode(...bytes.subarray(8, 12)) === "WEBP") return "webp";
  return null;
}

export const PIPELINE_CMDS = ["daily", "weekly", "quarterly"];
