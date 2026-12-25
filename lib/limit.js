// Лимиты и защита от повторов без записи в KV: Cache API дата-центра Cloudflare.
// KV на бесплатном плане даёт около 1000 записей в сутки на весь аккаунт, поэтому частые счётчики
// (попытки, повторы, дневные потолки) живут в кеше. Счёт приблизительный и действует в пределах
// дата-центра — для защиты от злоупотреблений этого достаточно. IP в ключах только как хеш.

const enc = new TextEncoder();

export async function hashIp(request, salt = "caim") {
  const ip = request.headers.get("cf-connecting-ip") || "0";
  const d = await crypto.subtle.digest("SHA-256", enc.encode(salt + ":" + ip));
  return [...new Uint8Array(d)].slice(0, 12).map(b => b.toString(16).padStart(2, "0")).join("");
}

const cacheKey = name => new Request("https://limit.caim.internal/" + encodeURIComponent(name));

function cache() {
  try { return typeof caches !== "undefined" && caches.default ? caches.default : null; } catch { return null; }
}

// Запасной вариант без Cache API (локальные тесты): память экземпляра
const MEM = new Map();

// Текущее значение счётчика
export async function peek(name) {
  const c = cache();
  if (!c) { const m = MEM.get(name); return m && m.exp > Date.now() ? m.n : 0; }
  const r = await c.match(cacheKey(name));
  return r ? parseInt(await r.text(), 10) || 0 : 0;
}

// Увеличить счётчик на 1 с временем жизни ttl секунд; вернуть новое значение
export async function incr(name, ttl) {
  const c = cache();
  const n = (await peek(name)) + 1;
  if (!c) { MEM.set(name, {n, exp: Date.now() + ttl * 1000}); return n; }
  await c.put(cacheKey(name), new Response(String(n), {headers: {"cache-control": `max-age=${Math.max(60, ttl | 0)}`}}));
  return n;
}

// true — событие с этим ключом за ttl секунд ещё не было (и теперь отмечено)
export async function firstTime(name, ttl) {
  if (await peek(name)) return false;
  await incr(name, ttl);
  return true;
}

// только для тестов: очистить запасной счётчик в памяти
export function _reset() { MEM.clear(); }
