// API админки. Все запросы — только с сессией; изменения — только POST с заголовком x-caim-admin
// (чужая страница не сможет его отправить без разрешения CORS, которого нет).
import {checkSession, gh, json, repoOf, toB64, fromB64, pathOk, FILE_RE, DIR_RE, LOGO_RE, imageKind,
        PIPELINE_CMDS} from "../../../lib/admin.js";
import {report} from "../../../lib/stats.js";

const MAX_LOGO = 512 * 1024;

export async function onRequest(ctx) {
  const {request, env, params} = ctx;
  if (!(await checkSession(request, env))) return json({error: "Нужен вход"}, 401);
  const route = (params.route || []).join("/");
  const url = new URL(request.url);
  if (request.method === "POST") {
    if (request.headers.get("x-caim-admin") !== "1") return json({error: "bad request"}, 400);
    const origin = request.headers.get("origin");
    if (origin && new URL(origin).host !== url.host) return json({error: "bad origin"}, 403);
  }
  const needGh = !["questions", "ping", "stats"].includes(route);
  if (needGh && !env.ADMIN_GITHUB_TOKEN) {
    return json({error: "Не задан ADMIN_GITHUB_TOKEN — без него админка только читает вопросы читателей", setup: true}, 503);
  }
  try {
    const h = HANDLERS[`${request.method} ${route}`];
    if (!h) return json({error: "not found"}, 404);
    return await h(ctx, url);
  } catch (e) {
    const conflict = route === "file" && (e.status === 409 || (e.status === 422 && /sha/i.test(e.message)));
    const s = conflict ? 409 : (e.status && e.status < 500 && e.status !== 401 ? e.status : 502);
    const msg = conflict ? "Файл уже изменили после того, как вы его открыли. Обновите страницу и повторите."
      : e.status === 401 ? "GitHub не принял токен ADMIN_GITHUB_TOKEN — проверьте срок действия"
      : e.status === 403 ? "У токена нет нужного права: " + e.message : e.message;
    return json({error: msg}, s);
  }
}

const R = env => `/repos/${repoOf(env)}`;
const body = async request => { try { return await request.json(); } catch { return {}; } };
const run = r => ({id: r.id, title: r.display_title, status: r.status, conclusion: r.conclusion,
                   created: r.created_at, updated: r.updated_at, url: r.html_url, event: r.event, sha: (r.head_sha || "").slice(0, 7)});
const settled = async (p, fallback) => { try { return await p; } catch (e) { return {error: e.message, ...fallback}; } };
const commitMsg = m => "Админка: " + String(m || "правка").replace(/\s+/g, " ").trim().slice(0, 120);

const HANDLERS = {
  "GET ping": async () => json({ok: true}),

  // Сводка для первой страницы: доступ, публикации, автоматика, PR на проверке, последние коммиты
  "GET status": async ({env}) => {
    const [repo, dep, pipe, prs, commits] = await Promise.all([
      settled(gh(env, R(env)), {}),
      settled(gh(env, `${R(env)}/actions/workflows/deploy.yml/runs?per_page=6`), {workflow_runs: []}),
      settled(gh(env, `${R(env)}/actions/workflows/pipeline.yml/runs?per_page=6`), {workflow_runs: []}),
      settled(gh(env, `${R(env)}/pulls?state=open&per_page=30`), []),
      settled(gh(env, `${R(env)}/commits?per_page=12`), []),
    ]);
    return json({
      repo: repoOf(env),
      access: repo.error ? {ok: false, error: repo.error} : {ok: true, push: !!(repo.permissions && repo.permissions.push)},
      deploys: (dep.workflow_runs || []).map(run),
      pipeline: (pipe.workflow_runs || []).map(run),
      prs: (Array.isArray(prs) ? prs : []).map(p => ({number: p.number, title: p.title, url: p.html_url, user: p.user && p.user.login,
        created: p.created_at, draft: p.draft, sha: p.head && p.head.sha, labels: (p.labels || []).map(l => l.name), body: (p.body || "").slice(0, 1500)})),
      commits: (Array.isArray(commits) ? commits : []).map(c => ({sha: c.sha.slice(0, 7), url: c.html_url,
        msg: (c.commit.message || "").split("\n")[0], author: (c.author && c.author.login) || c.commit.author.name, date: c.commit.author.date})),
    });
  },

  // Свежая версия файла прямо из репозитория (не из последней сборки)
  "GET file": async ({env}, url) => {
    const path = url.searchParams.get("path");
    if (!pathOk(path, FILE_RE)) return json({error: "Этот файл из админки не открывается"}, 400);
    try {
      const f = await gh(env, `${R(env)}/contents/${encodeURI(path)}?ref=main`);
      return json({path, sha: f.sha, content: fromB64(f.content || "")});
    } catch (e) {
      if (e.status === 404) return json({path, sha: null, content: null});
      throw e;
    }
  },

  "GET tree": async ({env}, url) => {
    const dir = url.searchParams.get("dir") || "content";
    if (!pathOk(dir, DIR_RE)) return json({error: "Эта папка из админки не открывается"}, 400);
    const items = await gh(env, `${R(env)}/contents/${encodeURI(dir)}?ref=main`);
    return json({dir, items: (Array.isArray(items) ? items : []).map(i => ({name: i.name, path: i.path, type: i.type, size: i.size}))
      .filter(i => i.type === "dir" ? pathOk(i.path, DIR_RE) : pathOk(i.path, FILE_RE))});
  },

  "GET history": async ({env}, url) => {
    const path = url.searchParams.get("path");
    if (!pathOk(path, FILE_RE) && !pathOk(path, LOGO_RE)) return json({error: "bad path"}, 400);
    const cs = await gh(env, `${R(env)}/commits?path=${encodeURIComponent(path)}&per_page=8`);
    return json({items: cs.map(c => ({sha: c.sha.slice(0, 7), url: c.html_url, msg: c.commit.message.split("\n")[0],
      author: (c.author && c.author.login) || c.commit.author.name, date: c.commit.author.date}))});
  },

  // Сохранить текстовый файл. sha — версия, которую открыли: если файл успели изменить, GitHub откажет (409).
  "POST file": async ({env, request}) => {
    const b = await body(request);
    if (!pathOk(b.path, FILE_RE)) return json({error: "Этот файл из админки не меняется"}, 400);
    if (typeof b.content !== "string" || b.content.length > 900_000) return json({error: "Пустой или слишком большой файл"}, 400);
    const content = b.content.replace(/\r\n/g, "\n").replace(/\n*$/, "\n");
    const r = await gh(env, `${R(env)}/contents/${encodeURI(b.path)}`, {method: "PUT", body: {
      message: commitMsg(b.message), content: toB64(content), branch: "main", ...(b.sha ? {sha: b.sha} : {})}});
    return json({ok: true, sha: r.content.sha, commit: r.commit.sha.slice(0, 7), url: r.commit.html_url});
  },

  // Логотип компании: site/static/logos/<id>.png|jpg|webp, до 512 КБ
  "POST asset": async ({env, request}) => {
    const b = await body(request);
    if (!pathOk(b.path, LOGO_RE)) return json({error: "Логотип: PNG, JPG или WebP, имя — id компании"}, 400);
    let bytes;
    try { bytes = Uint8Array.from(atob(String(b.b64 || "")), c => c.charCodeAt(0)); } catch { return json({error: "Файл не прочитан"}, 400); }
    if (!bytes.length || bytes.length > MAX_LOGO) return json({error: "Логотип больше 512 КБ — уменьшите файл"}, 400);
    const kind = imageKind(bytes);
    const ext = b.path.split(".").pop().replace("jpeg", "jpg");
    if (!kind || kind !== ext) return json({error: "Файл не похож на " + ext.toUpperCase()}, 400);
    let sha = null;
    try { sha = (await gh(env, `${R(env)}/contents/${b.path}?ref=main`)).sha; } catch (e) { if (e.status !== 404) throw e; }
    const r = await gh(env, `${R(env)}/contents/${b.path}`, {method: "PUT", body: {
      message: commitMsg(b.message || "логотип " + b.path.split("/").pop()), content: String(b.b64), branch: "main", ...(sha ? {sha} : {})}});
    return json({ok: true, path: "/" + b.path.replace(/^site\//, ""), commit: r.commit.sha.slice(0, 7)});
  },

  // Влить PR из автоматики. sha — та версия, которую вы видели: если бот успел её изменить, слияния не будет.
  "POST merge": async ({env, request}) => {
    const b = await body(request);
    const n = parseInt(b.number, 10);
    if (!n || !/^[0-9a-f]{40}$/.test(b.sha || "")) return json({error: "bad request"}, 400);
    // Из админки вливаются только PR автоматики: ветка bot/* этого же репозитория, автор — github-actions,
    // меняются только данные и тексты. Любой другой PR (форк, код, workflow) — только в GitHub после ревью.
    const pr = await gh(env, `${R(env)}/pulls/${n}`);
    const own = pr.head && pr.head.repo && pr.head.repo.full_name === repoOf(env);
    if (!own || !/^bot\//.test(pr.head.ref || "") || (pr.user && pr.user.login) !== "github-actions[bot]" || pr.head.sha !== b.sha)
      return json({error: "Из админки вливаются только PR автоматики (ветка bot/*). Этот PR откройте и проверьте в GitHub."}, 403);
    const files = await gh(env, `${R(env)}/pulls/${n}/files?per_page=100`);
    if (!Array.isArray(files) || files.length >= 100 || files.some(f => !/^(data|content)\//.test(f.filename) || (f.previous_filename && !/^(data|content)\//.test(f.previous_filename))))
      return json({error: "PR меняет файлы вне data/ и content/ — влить можно только в GitHub после проверки."}, 403);
    const r = await gh(env, `${R(env)}/pulls/${n}/merge`, {method: "PUT", body: {sha: b.sha}});
    return json({ok: !!r.merged, message: r.message});
  },

  // Запуск автоматики или пересборки сайта
  "POST run": async ({env, request}) => {
    const b = await body(request);
    if (b.workflow === "deploy") {
      await gh(env, `${R(env)}/actions/workflows/deploy.yml/dispatches`, {method: "POST", body: {ref: "main"}});
    } else if (b.workflow === "pipeline" && PIPELINE_CMDS.includes(b.cmd)) {
      await gh(env, `${R(env)}/actions/workflows/pipeline.yml/dispatches`, {method: "POST", body: {ref: "main", inputs: {cmd: b.cmd}}});
    } else return json({error: "bad request"}, 400);
    return json({ok: true});
  },

  // Просмотры карточек и переходы с них (lib/stats.js)
  "GET stats": async ({env}, url) => {
    const days = Math.min(Math.max(parseInt(url.searchParams.get("days") || "30", 10) || 30, 1), 400);
    return json(await report(env, days));
  },

  // Вопросы посетителей «Спросить CAIM» (KV QUESTIONS, хранятся 90 дней)
  "GET questions": async ({env}, url) => {
    if (!env.QUESTIONS) return json({items: [], total: 0, days: {}});
    const limit = Math.min(parseInt(url.searchParams.get("limit") || "300", 10) || 300, 1000);
    const keys = [];
    let cursor;
    for (let i = 0; i < 30; i++) {
      const r = await env.QUESTIONS.list({prefix: "q:", limit: 1000, cursor});
      keys.push(...r.keys.map(k => k.name));
      if (r.list_complete) break;
      cursor = r.cursor;
    }
    keys.sort().reverse();
    const days = {};
    for (const k of keys) {
      const d = new Date(Number(k.split(":")[1])).toISOString().slice(0, 10);
      days[d] = (days[d] || 0) + 1;
    }
    const pick = keys.slice(0, limit);
    const items = [];
    for (let i = 0; i < pick.length; i += 50) {
      const vals = await Promise.all(pick.slice(i, i + 50).map(k => env.QUESTIONS.get(k)));
      vals.forEach((v, j) => {
        if (!v) return;
        try { items.push({t: Number(pick[i + j].split(":")[1]), ...JSON.parse(v)}); } catch { /* пропускаем битую запись */ }
      });
    }
    return json({items, total: keys.length, days});
  },
};
