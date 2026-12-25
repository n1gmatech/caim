// Админка CAIM. Данные сайта — снимок последней сборки (/admin/data.json); файлы открываются
// свежими из репозитория; сохранение — коммит в main, после него сайт пересобирается сам (2–4 минуты).
(() => {
  "use strict";
  const Y = window.CaimYAML;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  // Адрес для href: только http(s), путь сайта или якорь — «javascript:» и чужие схемы превращаются в «#»
  const href = u => { const v = String(u ?? "").trim(); return esc(/^(https?:\/\/|\/(?![\/\\])|#)/i.test(v) ? v : "#"); };
  const view = $("#view");
  const S = {data: null, status: null, q: null, saved: [], local: {}, timer: null};
  const CC = ["kz", "uz", "kg", "tj"];
  const today = () => new Date().toISOString().slice(0, 10);
  const MONTHS = ["янв", "фев", "мар", "апр", "мая", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"];
  const dRu = s => { if (!s) return "—"; const d = new Date(String(s).length === 10 ? s + "T00:00:00" : s); return isNaN(d) ? esc(s) : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; };
  const ago = s => {
    const m = Math.round((Date.now() - new Date(s)) / 60000);
    if (m < 1) return "только что"; if (m < 60) return `${m} мин назад`;
    const h = Math.round(m / 60); if (h < 24) return `${h} ч назад`;
    const d = Math.round(h / 24); return d < 30 ? `${d} дн назад` : dRu(s);
  };
  const daysTo = s => s ? Math.floor((new Date(s + "T00:00:00") - new Date(today() + "T00:00:00")) / 864e5) : null;
  const ICON = {
    ext: '<svg viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg>',
    pr: '<svg viewBox="0 0 24 24"><circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="18" r="2"/><path d="M6 8v8M18 16V9a3 3 0 0 0-3-3h-4M13 4l-2 2 2 2"/></svg>',
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></svg>',
    alert: '<svg viewBox="0 0 24 24"><path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/></svg>',
    ok: '<svg viewBox="0 0 24 24"><path d="M5 12l4 4 10-10"/></svg>',
    doc: '<svg viewBox="0 0 24 24"><path d="M7 3h7l5 5v13H7z"/><path d="M14 3v5h5"/></svg>',
    back: '<svg viewBox="0 0 24 24"><path d="M15 6l-6 6 6 6"/></svg>',
    plus: '<svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg>',
    x: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    folder: '<svg viewBox="0 0 24 24"><path d="M3 6h6l2 2h10v11H3z"/></svg>',
  };

  // ---------- связь с сервером ----------
  async function api(path, body) {
    const r = await fetch("/api/admin/" + path, body ? {method: "POST", headers: {"content-type": "application/json", "x-caim-admin": "1"},
      body: JSON.stringify(body), credentials: "same-origin"} : {credentials: "same-origin", cache: "no-store"});
    if (r.status === 401) { location.href = "/admin/login?next=" + encodeURIComponent("/admin/" + location.hash); throw new Error("Нужен вход"); }
    const j = await r.json().catch(() => ({error: "Ответ сервера не прочитан"}));
    if (!r.ok) { const e = new Error(j.error || "Ошибка " + r.status); e.status = r.status; e.setup = j.setup; throw e; }
    return j;
  }

  function toast(msg, err) {
    const t = $("#toast");
    t.textContent = msg; t.className = "toast" + (err ? " err" : ""); t.hidden = false;
    clearTimeout(t._h); t._h = setTimeout(() => { t.hidden = true; }, err ? 7000 : 4000);
  }

  function confirmDlg(title, html, ok = "Подтвердить", danger = false) {
    return new Promise(res => {
      const d = document.createElement("dialog");
      d.innerHTML = `<form method="dialog"><div class="dlg-b"><h2>${esc(title)}</h2>${html}</div>
        <div class="dlg-f"><button class="btn ${danger ? "btn-d" : "btn-p"}" value="yes">${esc(ok)}</button><button class="btn" value="no">Отмена</button></div></form>`;
      document.body.append(d);
      d.addEventListener("close", () => { res(d.returnValue === "yes" ? d : null); setTimeout(() => d.remove(), 0); });
      d.showModal();
    });
  }

  // ---------- состояние публикации ----------
  async function loadStatus() {
    try { S.status = await api("status"); } catch (e) { S.status = {error: e.message, setup: e.setup, deploys: [], pipeline: [], prs: [], commits: []}; }
    paintPub(); badges();
    const run = (S.status.deploys || []).some(r => r.status !== "completed") || S.saved.some(x => !x.live);
    clearTimeout(S.timer);
    S.timer = setTimeout(async () => { await loadStatus(); if (route().name === "home") render(); }, run ? 10000 : 60000);
    return S.status;
  }

  function paintPub() {
    const el = $("#pub"), st = S.status || {};
    const deps = st.deploys || [];
    const last = deps[0], lastOk = deps.find(r => r.conclusion === "success");
    // сохранённая правка «на сайте», когда после неё завершилась успешная публикация
    for (const x of S.saved) if (!x.live && lastOk && new Date(lastOk.created) >= new Date(x.at) - 5000) x.live = true;
    let cls = "", text = "Публикация: нет данных";
    if (st.error) { cls = "bad"; text = st.setup ? "Нет доступа к GitHub" : "Статус недоступен"; }
    else if (last && last.status !== "completed") { cls = "run"; text = "Сайт обновляется…"; }
    else if (S.saved.some(x => !x.live)) { cls = "run"; text = "Ждёт публикации"; }
    else if (last && last.conclusion !== "success") { cls = "bad"; text = "Публикация не прошла"; }
    else if (last) { cls = "ok"; text = "Сайт обновлён " + ago(last.updated); }
    el.className = "pub " + cls; $("span", el).textContent = text;
    if (last) el.href = last && last.conclusion && last.conclusion !== "success" ? last.url : "#/";
  }

  function attention() {
    const out = [], st = S.status || {}, d = S.data;
    for (const p of st.prs || []) out.push({k: "w", icon: ICON.pr, title: p.title, meta: `PR №${p.number} · ${p.user || ""} · ${ago(p.created)}`, pr: p});
    const lastDep = (st.deploys || [])[0];
    if (lastDep && lastDep.status === "completed" && lastDep.conclusion !== "success")
      out.push({k: "b", icon: ICON.alert, title: "Последняя публикация не прошла — сайт показывает прошлую версию", meta: `${lastDep.title} · ${ago(lastDep.created)}`, href: lastDep.url});
    for (const [id, p] of Object.entries(profilesAll())) {
      const c = company(id); const n = c ? c.short : id;
      if (p.hidden) continue;
      if (p.tier === "extended") {
        const left = daysTo(p.paid_until);
        if (left !== null && left < 0) out.push({k: "b", icon: ICON.clock, title: `${n}: расширенный профиль истёк`, meta: `оплачен до ${dRu(p.paid_until)} — на сайте показывается как подтверждённая карточка`, go: "#/profiles/" + id});
        else if (left !== null && left <= 30) out.push({k: "w", icon: ICON.clock, title: `${n}: профиль истекает через ${left} дн`, meta: `оплачен до ${dRu(p.paid_until)}`, go: "#/profiles/" + id});
      }
      const age = -daysTo(p.confirmed);
      if (age > d.limits.confirmed_days) out.push({k: "w", icon: ICON.clock, title: `${n}: сведения не подтверждались больше года`, meta: `подтверждены ${dRu(p.confirmed)}`, go: "#/profiles/" + id});
    }
    for (const x of d.checks || []) out.push({k: "w", icon: ICON.alert, title: x.title, meta: x.meta, href: x.url});
    for (const a of d.thin || []) out.push({k: "w", icon: ICON.doc, title: `Новость без текста скрыта из поиска: ${a.title}`, meta: "допишите 2–3 абзаца — после этого она снова появится в ленте", go: "#/files?path=" + encodeURIComponent(a.file)});
    const lc = d.licenses.checked && -daysTo(d.licenses.checked);
    if (lc > 30) out.push({k: "w", icon: ICON.doc, title: "Лицензии давно не сверялись с регуляторами", meta: `последняя проверка ${dRu(d.licenses.checked)}`, go: "#/licenses"});
    return out;
  }

  function badges() {
    const n = attention().length, el = $("#n-home");
    el.textContent = n || ""; el.classList.toggle("alert", n > 0);
    const ps = Object.values(profilesAll()).filter(p => !p.hidden).length;
    $("#n-profiles").textContent = ps || "";
    $("#n-licenses").textContent = S.data.licenses.events.length;
    $("#n-content").textContent = Object.values(S.data.articles).reduce((a, b) => a + b.length, 0);
    if (S.q) $("#n-questions").textContent = S.q.total || "";
  }

  // ---------- данные ----------
  const company = id => S.data.companies.find(c => c.id === id);
  const profilesAll = () => ({...S.data.profiles, ...S.local});
  function tierBadge(p) {
    if (!p) return '<span class="badge">нет профиля</span>';
    if (p.hidden) return '<span class="badge">скрыт</span>';
    if (p.tier === "extended") {
      const left = daysTo(p.paid_until);
      return left !== null && left < 0 ? '<span class="badge b-bad">расширенный · истёк</span>' : '<span class="badge b-ext">расширенный</span>';
    }
    return '<span class="badge b-conf">подтверждённая</span>';
  }

  // ---------- маршруты ----------
  function route() {
    const h = location.hash.replace(/^#\/?/, "");
    const [p, qs] = h.split("?");
    const parts = p.split("/").filter(Boolean);
    return {name: parts[0] || "home", arg: parts.slice(1).join("/"), qs: new URLSearchParams(qs || "")};
  }
  const TITLES = {home: "Обзор", profiles: "Профили компаний", stats: "Статистика карточек", licenses: "Лицензии", questions: "Вопросы читателей", content: "Материалы", files: "Файлы и настройки"};
  let dirty = false;
  window.addEventListener("beforeunload", e => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
  let lastHash = location.hash;
  window.addEventListener("hashchange", () => {
    if (dirty && !confirm("Есть несохранённые изменения. Уйти без сохранения?")) { history.replaceState(null, "", lastHash); return; }
    dirty = false; lastHash = location.hash; render();
  });

  async function render() {
    const r = route();
    $$(".side-nav a").forEach(a => { if (a.dataset.nav === r.name) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
    $("#title").textContent = TITLES[r.name] || "Обзор";
    $("#side").classList.remove("open");
    const fn = {home: viewHome, profiles: r.arg ? viewProfile : viewProfiles, stats: viewStats, licenses: viewLicenses, questions: viewQuestions,
                content: viewContent, files: viewFiles}[r.name] || viewHome;
    try { await fn(r); } catch (e) { view.innerHTML = `<p class="empty">Не получилось: ${esc(e.message)}</p>`; }
  }

  // ======================= Обзор =======================
  async function viewHome() {
    const d = S.data, st = S.status || {};
    const profs = Object.values(profilesAll()).filter(p => !p.hidden);
    const ext = profs.filter(p => p.tier === "extended" && daysTo(p.paid_until) >= 0).length;
    const att = attention();
    const qn = S.q ? Object.entries(S.q.days).filter(([k]) => -daysTo(k) < 7).reduce((a, [, v]) => a + v, 0) : null;
    const setup = st.error ? `<div class="setup"><h2>${st.setup ? "Админка работает только на чтение" : "Нет связи с GitHub"}</h2>
      <p>${esc(st.error)}</p>${st.setup ? `<ol><li>Создайте токен: GitHub → Settings → Developer settings → Fine-grained tokens → Generate. Repository access — только <code>${esc(st.repo || "n1gmatech/caim")}</code>; права Contents, Pull requests, Actions — Read and write.</li>
      <li>В репозитории: Settings → Secrets and variables → Actions → New repository secret <code>ADMIN_GITHUB_TOKEN</code>.</li><li>Actions → deploy → Run workflow.</li></ol>` : ""}</div>` : "";
    view.innerHTML = `${setup}
    <dl class="stats">
      <div class="card stat"><dt>Профили компаний</dt><dd>${profs.length}</dd><div class="sub">из ${d.companies.length} в реестре · расширенных ${ext}</div></div>
      <div class="card stat"><dt>Требуют внимания</dt><dd>${att.length}</dd><div class="sub">PR, сроки профилей, публикация</div></div>
      <div class="card stat"><dt>Вопросы за 7 дней</dt><dd>${qn ?? "—"}</dd><div class="sub">${S.q ? `всего за 90 дней ${S.q.total}` : "загружаю…"}</div></div>
      <a class="card stat" href="#/stats" style="color:inherit;text-decoration:none"><dt>Просмотры карточек · 7 дней</dt><dd id="home-views">${S.st[7] ? S.st[7].total.view : "—"}</dd><div class="sub" id="home-views-sub">${S.st[7] ? `переходов на сайты ${S.st[7].total.site || 0}` : "загружаю…"}</div></a>
    </dl>
    <div class="grid g-home" style="margin-top:20px">
      <section class="card c7"><div class="card-h"><h2>Нужно внимание</h2><span class="muted small">${att.length ? "" : "всё в порядке"}</span></div>
        ${att.length ? `<ul class="list attn">${att.map((a, i) => `<li><span class="attn-k ${a.k}">${a.icon}</span><div class="li-main"><b>${esc(a.title)}</b><div class="li-meta">${esc(a.meta)}</div></div>
          <div class="li-side">${a.pr ? `<a class="btn btn-s" href="${href(a.pr.url)}" target="_blank" rel="noopener">Открыть</a><button class="btn btn-s btn-p" data-merge="${i}">Влить</button>`
          : a.go ? `<a class="btn btn-s" href="${href(a.go)}">Перейти</a>` : a.href ? `<a class="btn btn-s" href="${href(a.href)}" target="_blank" rel="noopener">Подробнее</a>` : ""}</div></li>`).join("")}</ul>`
          : `<p class="card-b muted">Нет PR на проверке, сроки профилей в порядке, публикация прошла.</p>`}
      </section>
      <section class="card c5"><div class="card-h"><h2>Публикация сайта</h2><button class="btn btn-s" data-run="deploy">Пересобрать</button></div>
        ${runsList(st.deploys)}
        ${S.saved.length ? `<div class="card-b" style="border-top:1px solid var(--line)"><h3 style="margin-bottom:6px">Ваши правки в этой сессии</h3>${S.saved.map(x =>
          `<div class="row small"><span class="dot ${x.live ? "ok" : "run"}"></span>${esc(x.what)}<span class="spacer"></span><span class="muted">${x.live ? "на сайте" : "ждёт публикации"}</span></div>`).join("")}</div>` : ""}
      </section>
      <section class="card c7"><div class="card-h"><h2>Свежесть данных регуляторов</h2><span class="muted small">по сборке ${dRu(d.built)}</span></div>
        <table class="fresh"><thead><tr><th>Страна</th><th>Рынок</th><th>По компаниям</th><th>Загружено</th></tr></thead><tbody>
        ${CC.filter(c => d.fresh[c]).map(c => { const f = d.fresh[c]; return `<tr><td>${esc(d.countries[c].name)}</td><td><a href="${href(f.url || "#")}" target="_blank" rel="noopener">${esc(period(f.period))}</a></td>
          <td>${f.companies_period ? esc(period(f.companies_period)) : '<span class="muted">нет</span>'}</td><td class="num">${dRu(f.retrieved)}</td></tr>`; }).join("")}
        </tbody></table>
        <div class="card-b small muted" style="border-top:1px solid var(--line)">Реестр компаний сверен ${dRu(d.registry_as_of)} · лицензии — ${dRu(d.licenses.checked)}</div>
      </section>
      <section class="card c5"><div class="card-h"><h2>Автоматика</h2>
        <div class="row" style="flex-wrap:nowrap"><select class="btn btn-s" id="pcmd" aria-label="Режим"><option value="daily">ежедневный сбор</option><option value="weekly">еженедельный: вопросы, GEO</option><option value="quarterly">квартальные обзоры</option></select><button class="btn btn-s" data-run="pipeline">Запустить</button></div></div>
        ${runsList(st.pipeline)}
        ${d.last_run ? `<details><summary class="card-b small" style="cursor:pointer;border-top:1px solid var(--line)">Отчёт последнего прогона в сборке</summary><pre class="log">${esc(d.last_run)}</pre></details>` : ""}
      </section>
      <section class="card c7"><div class="card-h"><h2>Последние изменения</h2><a class="small" href="https://github.com/${esc(st.repo || "n1gmatech/caim")}/commits/main" target="_blank" rel="noopener">все в GitHub ↗</a></div>
        ${(st.commits || []).length ? `<ul class="list">${st.commits.map(c => `<li><span class="mono muted" style="margin-top:2px">${esc(c.sha)}</span><div class="li-main"><b>${esc(c.msg)}</b><div class="li-meta">${esc(c.author)} · ${ago(c.date)}</div></div><a class="li-side" href="${href(c.url)}" target="_blank" rel="noopener" aria-label="Коммит в GitHub">${ICON.ext}</a></li>`).join("")}</ul>` : '<p class="card-b muted">Нет данных</p>'}
      </section>
      <section class="card c5"><div class="card-h"><h2>Вопросы читателей</h2><a class="small" href="#/questions">все →</a></div>
        <div class="card-b" id="home-q">${S.q ? qSpark() + qLast(5) : '<p class="muted">Загружаю…</p>'}</div>
      </section>
    </div>`;
    $$("[data-merge]", view).forEach(b => b.addEventListener("click", () => mergePR(att[+b.dataset.merge].pr)));
    $$("[data-run]", view).forEach(b => b.addEventListener("click", () => runWf(b.dataset.run, b.dataset.run === "pipeline" ? $("#pcmd").value : null, b)));
    if (!S.st[7]) loadStats(7).then(st => { const a = $("#home-views"), b = $("#home-views-sub"); if (a) a.textContent = st.unavailable ? "—" : st.total.view; if (b) b.textContent = st.unavailable ? "счётчик не подключён" : `переходов на сайты ${st.total.site || 0}`; }).catch(() => {});
    if (!S.q) loadQuestions().then(() => { const el = $("#home-q"); if (el) el.innerHTML = qSpark() + qLast(5); badges(); }).catch(() => { const el = $("#home-q"); if (el) el.innerHTML = '<p class="muted">Вопросы недоступны</p>'; });
  }

  const PERIOD = {Q1: "I квартал", H1: "I полугодие", Q3: "9 месяцев", "9M": "9 месяцев", M10: "10 месяцев", M11: "11 месяцев", M7: "7 месяцев", M8: "8 месяцев", M5: "5 месяцев", M4: "4 месяца", M2: "2 месяца", M1: "январь"};
  function period(p) { if (!p) return "—"; const [y, r] = String(p).split("-"); return r ? `${PERIOD[r] || r} ${y}` : `${y} год`; }

  function runsList(runs) {
    if (!runs || !runs.length) return '<p class="card-b muted">Нет данных</p>';
    return `<ul class="list">${runs.slice(0, 5).map(r => {
      const c = r.status !== "completed" ? "run" : r.conclusion === "success" ? "ok" : r.conclusion === "skipped" || r.conclusion === "cancelled" ? "" : "bad";
      const t = r.status !== "completed" ? (r.status === "queued" ? "в очереди" : "идёт") : r.conclusion === "success" ? "готово" : r.conclusion === "failure" ? "ошибка" : r.conclusion;
      return `<li><span class="dot ${c}"></span><div class="li-main"><b>${esc(r.title)}</b><div class="li-meta">${esc(t)} · ${ago(r.created)}${r.event === "workflow_dispatch" ? " · запущено вручную" : ""}</div></div><a class="li-side" href="${href(r.url)}" target="_blank" rel="noopener" aria-label="Подробности в GitHub">${ICON.ext}</a></li>`;
    }).join("")}</ul>`;
  }

  async function mergePR(p) {
    const ok = await confirmDlg(`Влить PR №${p.number}?`, `<p><b>${esc(p.title)}</b></p>${p.body ? `<pre class="log" style="padding:12px;background:var(--bg);border-radius:8px;max-height:220px">${esc(p.body)}</pre>` : ""}
      <p class="small">Изменения попадут на сайт после публикации. Если бот успел обновить PR после загрузки этой страницы, слияния не будет.</p>`, "Влить и опубликовать");
    if (!ok) return;
    try { await api("merge", {number: p.number, sha: p.sha}); S.saved.push({what: `PR №${p.number}`, at: new Date().toISOString()}); toast("PR влит. Сайт обновится через 2–4 минуты"); await loadStatus(); render(); }
    catch (e) { toast(e.message, true); }
  }

  async function runWf(wf, cmd, btn) {
    btn.disabled = true;
    try { await api("run", {workflow: wf, cmd}); toast(wf === "deploy" ? "Пересборка запущена" : "Автоматика запущена — результат придёт отдельным PR"); setTimeout(loadStatus, 4000); }
    catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
  }

  // ======================= Профили =======================
  const pf = {country: "all", filter: "all", q: ""};
  function viewProfiles() {
    const d = S.data, all = profilesAll();
    const need = id => { const p = all[id]; if (!p || p.hidden) return false; const l = daysTo(p.paid_until); return (p.tier === "extended" && l !== null && l <= 30) || -daysTo(p.confirmed) > d.limits.confirmed_days; };
    const rows = d.companies.filter(c => (pf.country === "all" || c.country === pf.country)
      && (pf.filter === "all" || (pf.filter === "has" && all[c.id]) || (pf.filter === "ext" && all[c.id] && all[c.id].tier === "extended")
          || (pf.filter === "none" && !all[c.id]) || (pf.filter === "need" && need(c.id)))
      && (!pf.q || (c.name + " " + c.short + " " + c.id + " " + c.aliases.join(" ")).toLowerCase().includes(pf.q.toLowerCase())));
    const seg = (key, opts) => `<div class="seg" role="group">${opts.map(([v, t]) => `<button type="button" data-${key}="${v}" aria-pressed="${pf[key] === v}">${t}</button>`).join("")}</div>`;
    view.innerHTML = `<div class="tools">
      <input class="search" type="search" placeholder="Компания или id" value="${esc(pf.q)}" aria-label="Поиск компании">
      ${seg("country", [["all", "Все"], ...CC.map(c => [c, d.countries[c].name])])}
      ${seg("filter", [["all", "Все"], ["has", "С профилем"], ["ext", "Расширенные"], ["need", "Внимание"], ["none", "Без профиля"]])}
      <span class="count">${rows.length} из ${d.companies.length}</span></div>
      <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Компания</th><th class="hide-m">Страна</th><th>Профиль</th><th class="hide-m">Подтверждено</th><th class="hide-m">Оплачен до</th><th class="hide-m">Лицензия</th></tr></thead>
      <tbody>${rows.map(c => { const p = all[c.id]; const l = p && daysTo(p.paid_until);
        return `<tr class="click" data-id="${esc(c.id)}" tabindex="0"><td class="co"><b>${esc(c.short)}</b><span>${esc(c.name)}</span></td><td class="hide-m">${esc(d.countries[c.country]?.name || c.country)}</td>
        <td>${tierBadge(p)}</td><td class="hide-m num">${p ? dRu(p.confirmed) : "—"}</td>
        <td class="hide-m num">${p && p.tier === "extended" ? `${dRu(p.paid_until)}${l !== null && l >= 0 && l <= 30 ? ` <span class="badge b-warn">${l} дн</span>` : ""}` : "—"}</td>
        <td class="hide-m nw">${c.status === "active" ? '<span class="row"><span class="dot ok"></span>действует</span>' : c.status === "revoked" ? '<span class="row"><span class="dot bad"></span>отозвана</span>' : c.status === "suspended" ? '<span class="row"><span class="dot warn"></span>приостановлена</span>' : esc(c.status || "—")}</td></tr>`; }).join("")
        || `<tr><td colspan="6" class="empty">Ничего не найдено</td></tr>`}</tbody></table></div>`;
    const s = $(".search", view);
    s.addEventListener("input", () => { pf.q = s.value; const pos = s.selectionStart; viewProfiles(); const n = $(".search", view); n.focus(); n.setSelectionRange(pos, pos); });
    $$("[data-country]", view).forEach(b => b.addEventListener("click", () => { pf.country = b.dataset.country; viewProfiles(); }));
    $$("[data-filter]", view).forEach(b => b.addEventListener("click", () => { pf.filter = b.dataset.filter; viewProfiles(); }));
    $$("tr[data-id]", view).forEach(tr => {
      const go = () => { location.hash = "#/profiles/" + tr.dataset.id; };
      tr.addEventListener("click", go); tr.addEventListener("keydown", e => { if (e.key === "Enter") go(); });
    });
  }

  // Поля профиля. Порядок здесь — порядок в файле.
  const LISTS = {
    social: {label: "Соцсети", add: "соцсеть", f: [["name", "Название"], ["url", "Ссылка", "url"]]},
    management: {label: "Руководство", add: "руководителя", ext: true, f: [["name", "Имя"], ["role", "Должность"], ["bio_ru", "Коротко о человеке", "textarea", {w: true, limit: "bio"}], ["photo", "Фото (ссылка)", "url"], ["consent", "Есть письменное согласие на публикацию фото и биографии", "check", {w: true}]]},
    products: {label: "Продукты", add: "продукт", ext: true, f: [["name", "Название"], ["note_ru", "Пояснение"], ["url", "Ссылка", "url"]]},
    ratings: {label: "Рейтинги", add: "рейтинг", ext: true, f: [["agency", "Агентство"], ["rating", "Рейтинг"], ["outlook", "Прогноз"], ["date", "Дата", "date"], ["url", "Пресс-релиз агентства", "url"], ["withdrawn", "Рейтинг отозван — не показывать", "check", {w: true}]]},
    reports: {label: "Отчётность", add: "документ", ext: true, f: [["title", "Название"], ["year", "Год", "number"], ["url", "Ссылка", "url"]]},
    contacts: {label: "Контакты по направлениям", add: "контакт", ext: true, f: [["dept", "Направление"], ["name", "Имя"], ["email", "Почта", "email"], ["phone", "Телефон"]]},
    company_data: {label: "Данные компании", add: "показатель", ext: true, f: [["label", "Показатель"], ["value", "Значение"], ["unit", "Единица"], ["period", "Период"], ["source_url", "Источник (отчётность)", "url"]]},
  };
  const ORDER = ["tier", "confirmed", "paid_until", "hidden", "logo", "website", "phone", "email", "address", "founded", "disclosure_url", "social",
    "description_ru", "description_en", "management", "products", "ratings", "reinsurance_ru", "reports", "contacts", "company_data"];
  const URL_FIELDS = ["website", "logo", "disclosure_url"];

  const P = {id: null, m: null, sha: null, path: null, warn: null, extra: {}};

  async function viewProfile(r) {
    const id = r.arg, c = company(id);
    if (!c) { view.innerHTML = '<p class="empty">Такой компании нет в реестре</p>'; return; }
    view.innerHTML = '<p class="loading">Открываю профиль из репозитория…</p>';
    P.id = id; P.path = `content/companies/profiles/${id}.yaml`; P.warn = null; P.extra = {};
    let m = null;
    try {
      const f = await api("file?path=" + encodeURIComponent(P.path));
      P.sha = f.sha;
      if (f.content !== null) {
        try { m = Y.parse(f.content) || {}; } catch (e) { P.warn = `Файл профиля не разобран (${e.message}). Форма заполнена по последней сборке — проверьте перед сохранением или откройте файл как текст.`; m = JSON.parse(JSON.stringify(S.data.profiles[id] || {})); }
      }
    } catch (e) {
      P.sha = undefined;
      P.warn = `Репозиторий недоступен (${e.message}). Форма заполнена по последней сборке, сохранить не получится.`;
      m = S.data.profiles[id] ? JSON.parse(JSON.stringify(S.data.profiles[id])) : null;
    }
    const isNew = !m;
    if (isNew) m = {tier: "confirmed", confirmed: today(), website: c.website || ""};
    for (const k of Object.keys(m)) if (!ORDER.includes(k)) P.extra[k] = m[k];
    for (const k of Object.keys(LISTS)) m[k] = Array.isArray(m[k]) ? m[k].map(x => (x && typeof x === "object" ? x : {})) : [];
    for (const k of ["confirmed", "paid_until"]) if (m[k]) m[k] = String(m[k]).slice(0, 10);
    for (const x of m.ratings) if (x.date) x.date = String(x.date).slice(0, 10);
    P.m = m; P.isNew = isNew;
    drawProfile();
  }

  function fieldHtml(path, label, type = "text", o = {}, val) {
    const id = "f-" + path.replace(/\./g, "-");
    const v = val ?? "";
    const lim = o.limit ? limitOf(o.limit) : null;
    const attrs = `id="${id}" data-k="${esc(path)}"`;
    let input;
    if (type === "textarea") input = `<textarea ${attrs} rows="${o.rows || 4}">${esc(v)}</textarea>`;
    else if (type === "select") input = `<select ${attrs}>${o.opts.map(([k, t]) => `<option value="${k}"${String(v) === k ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
    else if (type === "check") return `<div class="f${o.w ? " w" : ""}"><label class="chk"><input type="checkbox" ${attrs}${v === true ? " checked" : ""}>${esc(label)}</label></div>`;
    else input = `<input ${attrs} type="${type === "number" ? "text" : type === "url" ? "url" : type}" ${type === "number" ? 'inputmode="numeric"' : ""} value="${esc(v)}"${type === "url" ? ' placeholder="https://"' : ""}>`;
    return `<div class="f${o.w ? " w" : ""}${o.ext ? " only-ext" : ""}"><label for="${id}">${esc(label)}</label>${input}${lim ? `<span class="hint" data-lim="${esc(path)}"></span>` : o.hint ? `<span class="hint">${o.hint}</span>` : ""}</div>`;
  }

  function limitOf(k) {
    const L = S.data.limits;
    if (k === "bio") return L.bio;
    return (L.description[k] || {})[P.m.tier] || null;
  }

  function drawProfile() {
    const m = P.m, c = company(P.id), d = S.data;
    const ext = m.tier === "extended";
    const listHtml = key => {
      const L = LISTS[key];
      return `<div class="rep" data-list="${key}">${m[key].map((it, i) => `<div class="rep-i"><div class="rep-g">${L.f.map(([k, lab, t, o]) => fieldHtml(`${key}.${i}.${k}`, lab, t, o || {}, it[k])).join("")}</div>
        <button type="button" class="btn btn-s rm" data-rm="${key}.${i}" aria-label="Удалить">${ICON.x}Убрать</button></div>`).join("")}
        <div><button type="button" class="btn btn-s" data-add="${key}" ${key === "products" && m.products.length >= d.limits.products ? "disabled" : ""}>${ICON.plus}Добавить ${L.add}</button></div></div>`;
    };
    const logo = m.logo ? `<img class="ed-logo" src="${esc(m.logo)}" alt="">` : `<span class="ed-logo ph">${esc((c.short || "?")[0])}</span>`;
    view.innerHTML = `<a class="back" href="#/profiles">${ICON.back}Все компании</a>
    <div class="ed-head">${logo}<div><h2>${esc(c.short)}</h2><div class="muted small">${esc(c.name)} · ${esc(d.countries[c.country]?.name || c.country)} · <span class="mono">${esc(c.id)}</span></div></div>
      <span class="spacer"></span><a class="btn" href="/ru/companies/${esc(c.id)}/" target="_blank" rel="noopener">Карточка на сайте ${ICON.ext}</a></div>
    ${P.warn ? `<div class="setup"><p style="margin:0">${esc(P.warn)}</p></div>` : ""}
    <div class="ed"><form class="ed-main" id="pform" novalidate>
      <fieldset><legend>Ступень и сроки</legend><div class="fs-b">
        ${fieldHtml("tier", "Ступень", "select", {opts: [["confirmed", "Подтверждённая карточка — бесплатно"], ["extended", "Расширенный профиль — платно"]]}, m.tier)}
        ${fieldHtml("confirmed", "Подтверждено компанией", "date", {hint: "дата письма с корпоративной почты"}, m.confirmed)}
        ${ext ? fieldHtml("paid_until", "Оплачен до", "date", {hint: "после этой даты показывается как подтверждённая карточка"}, m.paid_until) : ""}
        ${fieldHtml("hidden", "Скрыть профиль с сайта (файл остаётся)", "check", {w: true}, m.hidden)}
      </div></fieldset>
      <fieldset><legend>Карточка</legend><div class="fs-b">
        <div class="f w"><div class="row">${fieldHtml("logo", "Логотип", "text", {}, m.logo).replace('class="f"', 'class="f" style="flex:1"')}
          <label class="btn" style="align-self:flex-end">Загрузить файл<input type="file" id="logo-file" accept="image/png,image/jpeg,image/webp" hidden></label></div>
          <span class="hint">PNG, JPG или WebP до 512 КБ, лучше квадратный, от 256×256</span></div>
        ${fieldHtml("website", "Сайт", "url", {}, m.website)}
        ${fieldHtml("phone", "Телефон", "text", {}, m.phone)}
        ${fieldHtml("email", "Почта", "email", {}, m.email)}
        ${fieldHtml("founded", "Год основания", "number", {}, m.founded)}
        ${fieldHtml("address", "Адрес", "text", {w: true}, m.address)}
        ${fieldHtml("disclosure_url", "Раскрытие информации", "url", {w: true}, m.disclosure_url)}
        <div class="f w"><span class="lb">Соцсети</span></div>${listHtml("social")}
      </div></fieldset>
      <fieldset><legend>Описание</legend><div class="fs-b">
        ${fieldHtml("description_ru", "По-русски", "textarea", {w: true, limit: "description_ru", rows: ext ? 7 : 4}, m.description_ru)}
        ${ext ? fieldHtml("description_en", "In English", "textarea", {w: true, limit: "description_en", rows: 6}, m.description_en) : ""}
      </div></fieldset>
      ${ext ? `${["management", "products"].map(k => `<fieldset><legend>${LISTS[k].label}<span class="muted small" style="font-family:var(--sans);font-weight:400">${k === "products" ? `до ${d.limits.products}` : ""}</span></legend><div class="fs-b">${listHtml(k)}</div></fieldset>`).join("")}
      <fieldset><legend>Рейтинги и перестрахование</legend><div class="fs-b">${listHtml("ratings")}${fieldHtml("reinsurance_ru", "Перестраховочная защита", "textarea", {w: true, rows: 3}, m.reinsurance_ru)}</div></fieldset>
      ${["reports", "contacts", "company_data"].map(k => `<fieldset><legend>${LISTS[k].label}</legend><div class="fs-b">${k === "company_data" ? '<p class="f w hint" style="margin:0">Цифры из отчётности самой компании. На сайте подписаны как «данные компании, не регулятора» и не участвуют в таблицах.</p>' : ""}${listHtml(k)}</div></fieldset>`).join("")}`
      : `<p class="muted small">Руководство, продукты, рейтинги, отчётность и английское описание — в расширенном профиле. Переключите ступень, чтобы заполнить.</p>`}
    </form>
    <aside class="ed-side">
      <div class="card"><div class="card-h"><h2>Сохранить</h2>${P.isNew ? '<span class="badge">новый файл</span>' : ""}</div><div class="card-b">
        <div class="row" style="margin-bottom:12px"><button class="btn btn-p" id="psave" type="button">Сохранить и опубликовать</button><button class="btn" id="ppaste" type="button">Вставить из письма</button></div>
        <ul class="issues" id="pissues"></ul></div></div>
      <div class="card"><details><summary class="card-h" style="cursor:pointer;border:0"><h2>Файл профиля</h2><span class="mono muted">YAML</span></summary>
        <div class="card-b"><textarea class="yaml" id="pyaml" readonly></textarea><p class="small muted" style="margin:8px 0 0"><a href="#/files?path=${encodeURIComponent(P.path)}">Править как текст</a></p></div></details></div>
      <div class="card"><div class="card-h"><h2>Статистика за 90 дней</h2><a class="small" href="#/stats">все →</a></div><div class="card-b" id="pstat"><p class="muted small">Загружаю…</p></div></div>
      <div class="card"><div class="card-h"><h2>История</h2></div><div class="card-b" id="phist"><p class="muted small">Загружаю…</p></div></div>
    </aside></div>`;
    const form = $("#pform");
    form.addEventListener("input", e => onInput(e.target));
    form.addEventListener("change", e => {
      onInput(e.target);
      if (e.target.dataset.k === "tier") { if (P.m.tier === "extended" && !P.m.paid_until) P.m.paid_until = addYear(today()); redraw(); }
    });
    $$("[data-add]", form).forEach(b => b.addEventListener("click", () => { P.m[b.dataset.add].push({}); dirty = true; redraw(); }));
    $$("[data-rm]", form).forEach(b => b.addEventListener("click", () => { const [k, i] = b.dataset.rm.split("."); P.m[k].splice(+i, 1); dirty = true; redraw(); }));
    $("#logo-file").addEventListener("change", e => uploadLogo(e.target.files[0]));
    $("#psave").addEventListener("click", saveProfile);
    $("#ppaste").addEventListener("click", pasteFromEmail);
    refreshSide();
    loadStats(90).then(st => {
      const x = st.companies[P.id] || {view: 0, site: 0, phone: 0, email: 0};
      const el = $("#pstat"); if (!el) return;
      el.innerHTML = `<div class="row" style="gap:20px"><div><b class="num" style="font-size:22px;font-weight:500">${x.view}</b><div class="li-meta">просмотров</div></div><div><b class="num" style="font-size:22px;font-weight:500">${x.site || 0}</b><div class="li-meta">на сайт</div></div><div><b class="num" style="font-size:22px;font-weight:500">${(x.phone || 0) + (x.email || 0)}</b><div class="li-meta">звонки · почта</div></div></div>
        ${x.view ? '<button class="btn btn-s" id="prep" style="margin-top:12px">Отчёт для компании</button>' : ""}`;
      const b = $("#prep"); if (b) b.addEventListener("click", () => companyReport(P.id, 90));
    }).catch(() => { const el = $("#pstat"); if (el) el.innerHTML = '<p class="muted small">Нет данных</p>'; });
    api("history?path=" + encodeURIComponent(P.path)).then(h => {
      $("#phist").innerHTML = h.items.length ? `<ul class="issues">${h.items.map(x => `<li><div><div>${esc(x.msg)}</div><div class="li-meta">${esc(x.author)} · ${ago(x.date)} · <a href="${href(x.url)}" target="_blank" rel="noopener">${esc(x.sha)}</a></div></div></li>`).join("")}</ul>` : '<p class="muted small">Файл ещё не сохранялся</p>';
    }).catch(() => { $("#phist").innerHTML = '<p class="muted small">Нет данных</p>'; });
  }

  function redraw() { const y = scrollY; drawProfile(); scrollTo(0, y); }
  const addYear = s => { const d = new Date(s + "T00:00:00"); d.setFullYear(d.getFullYear() + 1); d.setDate(d.getDate() - 1); return d.toISOString().slice(0, 10); };

  function onInput(el) {
    const k = el.dataset.k;
    if (!k) return;
    const v = el.type === "checkbox" ? el.checked : el.value;
    const parts = k.split(".");
    if (parts.length === 3) P.m[parts[0]][+parts[1]][parts[2]] = v; else P.m[k] = v;
    dirty = true;
    refreshSide();
  }

  // чистый объект для записи: без пустых полей, в постоянном порядке, неизвестные поля — как были
  function cleanProfile(m) {
    const out = {};
    const val = (v, k) => {
      if (typeof v === "string") { v = v.trim(); if (!v) return undefined; }
      if (v === false || v === null || v === undefined) return undefined;
      if ((k === "founded" || k === "year") && /^\d{4}$/.test(String(v))) return parseInt(v, 10);
      return v;
    };
    for (const k of ORDER) {
      if (LISTS[k]) {
        const items = (m[k] || []).map(it => {
          const o = {};
          for (const [fk] of LISTS[k].f) { const x = val(it[fk], fk); if (x !== undefined) o[fk] = x; }
          for (const fk of Object.keys(it)) if (!(fk in o) && !LISTS[k].f.some(f => f[0] === fk)) o[fk] = it[fk];
          return o;
        }).filter(o => Object.keys(o).length);
        if (items.length) out[k] = items;
      } else {
        const x = val(m[k], k);
        if (x !== undefined) out[k] = x;
      }
    }
    if (out.tier !== "extended") delete out.paid_until;
    for (const [k, v] of Object.entries(P.extra)) if (!(k in out)) out[k] = v;
    return out;
  }

  const host = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };
  const urlBad = v => v && !/^(https?:\/\/|\/)/.test(String(v).trim());

  function checkProfile(p) {
    const err = [], warn = [], L = S.data.limits;
    if (!["confirmed", "extended"].includes(p.tier)) err.push("Выберите ступень");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(p.confirmed || "")) err.push("Нужна дата подтверждения компанией");
    if (p.tier === "extended" && !/^\d{4}-\d{2}-\d{2}$/.test(p.paid_until || "")) err.push("У расширенного профиля нужна дата «Оплачен до»");
    for (const f of URL_FIELDS) if (urlBad(p[f])) err.push(`${f === "website" ? "Сайт" : f === "logo" ? "Логотип" : "Раскрытие информации"}: ссылка должна начинаться с https://`);
    for (const k of Object.keys(LISTS)) for (const it of p[k] || []) for (const [fk, lab, t] of LISTS[k].f) if (t === "url" && urlBad(it[fk])) err.push(`${LISTS[k].label} · ${lab}: нужна ссылка https://`);
    for (const f of ["description_ru", "description_en"]) {
      const n = (p[f] || "").length, lim = L.description[f];
      if (n > lim.extended) err.push(`${f === "description_ru" ? "Описание" : "English"}: ${n} знаков, максимум ${lim.extended}`);
      else if (p.tier !== "extended" && n > lim.confirmed && f === "description_ru") warn.push(`Описание длиннее ${lim.confirmed} знаков — на сайте обрежется`);
    }
    const text = [p.description_ru, p.description_en, ...(p.products || []).map(x => `${x.name || ""} ${x.note_ru || ""}`)].join(" ").toLowerCase();
    for (const w of L.banned) if (text.includes(w)) err.push(`«${w}…» — без превосходных степеней и обещаний доходности, только проверяемые факты`);
    for (const x of p.management || []) {
      if ((x.photo || x.bio_ru) && x.consent !== true) err.push(`${x.name || "Руководитель"}: фото и биография — только с согласием`);
      if ((x.bio_ru || "").length > L.bio) err.push(`${x.name || "Руководитель"}: биография длиннее ${L.bio} знаков`);
    }
    if ((p.products || []).length > L.products) err.push(`Продуктов больше ${L.products}`);
    for (const x of p.ratings || []) if (!x.agency || !x.rating || !x.date || !x.url) err.push("Рейтинг: нужны агентство, рейтинг, дата и ссылка");
    for (const x of p.reports || []) if (!x.url) err.push(`Отчётность «${x.title || ""}»: нужна ссылка`);
    for (const x of p.company_data || []) if (!x.source_url) err.push(`Данные компании «${x.label || ""}»: нужен источник`);
    const left = daysTo(p.paid_until);
    if (p.tier === "extended" && left !== null && left < 0) warn.push("Срок оплаты прошёл — на сайте показывается подтверждённая карточка");
    if (p.confirmed && -daysTo(p.confirmed) > L.confirmed_days) warn.push("Сведения подтверждены больше года назад — на сайте помечены как давние");
    if (p.confirmed && daysTo(p.confirmed) > 0) warn.push("Дата подтверждения в будущем");
    if (p.email && p.website && host("https://" + p.email.split("@")[1]) !== host(p.website) && !host(p.website).endsWith(p.email.split("@")[1] || "~")) warn.push("Почта не на домене сайта компании — проверьте, что сведения прислала сама компания");
    if (!p.logo) warn.push("Нет логотипа");
    if (p.tier !== "extended" && ["management", "products", "ratings", "reports", "contacts", "company_data", "description_en", "reinsurance_ru"].some(k => p[k] && (!Array.isArray(p[k]) || p[k].length)))
      warn.push("Заполнены поля расширенного профиля — при подтверждённой карточке они на сайте не видны");
    return {err, warn};
  }

  function refreshSide() {
    const p = cleanProfile(P.m), {err, warn} = checkProfile(p);
    const box = $("#pissues");
    if (box) box.innerHTML = [...err.map(t => `<li><span class="dot bad"></span>${esc(t)}</li>`), ...warn.map(t => `<li><span class="dot warn"></span>${esc(t)}</li>`)].join("")
      || `<li><span class="dot ok"></span>Ошибок нет${dirty ? " — можно сохранять" : ""}</li>`;
    const y = $("#pyaml"); if (y) y.value = Y.dump(p);
    $$("[data-lim]").forEach(h => {
      const k = h.dataset.lim, pp = k.split("."), n = String((pp.length === 3 ? P.m[pp[0]][+pp[1]][pp[2]] : P.m[k]) || "").length;
      const lim = k.endsWith("bio_ru") ? S.data.limits.bio : limitOf(k);
      h.textContent = `${n} из ${lim}`; h.classList.toggle("over", n > lim);
    });
    const s = $("#psave"); if (s) s.disabled = err.length > 0 || P.sha === undefined;
  }

  async function saveProfile() {
    const p = cleanProfile(P.m), {err} = checkProfile(p);
    if (err.length) { toast("Сначала исправьте ошибки справа", true); return; }
    const text = Y.dump(p);
    try { if (JSON.stringify(Y.parse(text)) !== JSON.stringify(p)) throw new Error(); } catch { toast("Не удалось записать файл без потерь — сообщите разработчику", true); return; }
    const c = company(P.id);
    const ok = await confirmDlg("Опубликовать профиль?", `<p><b>${esc(c.short)}</b> — ${p.tier === "extended" ? `расширенный профиль до ${dRu(p.paid_until)}` : "подтверждённая карточка"}${p.hidden ? ", <b>скрыт с сайта</b>" : ""}.</p>
      <p class="small">Изменение сохранится в репозитории, сайт обновится через 2–4 минуты.</p>`, "Сохранить");
    if (!ok) return;
    const btn = $("#psave"); btn.disabled = true; btn.textContent = "Сохраняю…";
    try {
      const r = await api("file", {path: P.path, content: text, sha: P.sha, message: `профиль ${c.short} (${p.tier === "extended" ? "расширенный" : "подтверждённый"}${p.hidden ? ", скрыт" : ""})`});
      P.sha = r.sha; P.isNew = false; dirty = false;
      S.local[P.id] = p;
      S.saved.push({what: "Профиль " + c.short, at: new Date().toISOString()});
      toast("Сохранено. Сайт обновится через 2–4 минуты");
      loadStatus(); badges(); redraw();
    } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = "Сохранить и опубликовать"; }
  }

  async function uploadLogo(file) {
    if (!file) return;
    const ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[file.type];
    if (!ext) { toast("Логотип: PNG, JPG или WebP", true); return; }
    if (file.size > 512 * 1024) { toast("Файл больше 512 КБ — уменьшите его", true); return; }
    const b64 = await new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1]); fr.onerror = rej; fr.readAsDataURL(file); });
    try {
      toast("Загружаю логотип…");
      const r = await api("asset", {path: `site/static/logos/${P.id}.${ext}`, b64, message: `логотип ${company(P.id).short}`});
      P.m.logo = r.path; dirty = true;
      S.saved.push({what: "Логотип " + company(P.id).short, at: new Date().toISOString()});
      redraw();
      toast("Логотип загружен. Сохраните профиль, чтобы он появился на карточке");
    } catch (e) { toast(e.message, true); }
  }

  // Текст из письма «Подтвердить карточку»: блок между «# --- профиль» и «# --- конец ---»
  async function pasteFromEmail() {
    const d = await confirmDlg("Вставить сведения из письма", `<p class="small">Скопируйте письмо целиком — админка возьмёт блок между строками «# --- профиль» и «# --- конец ---».</p>
      <textarea class="yaml" id="paste-t" style="min-height:200px" placeholder="Компания: …"></textarea>`, "Заполнить форму");
    if (!d) return;
    const txt = $("#paste-t", d).value;
    const m = txt.match(/# --- профиль: content\/companies\/profiles\/([a-z0-9-]+)\.yaml ---\n([\s\S]*?)# --- конец ---/);
    const body = m ? m[2] : txt;
    if (m && m[1] !== P.id && !confirm(`Письмо — о компании ${m[1]}, а открыт профиль ${P.id}. Всё равно заполнить?`)) return;
    let o;
    try { o = Y.parse(body.split("\n").filter(l => !/^(Компания|Подтверждает|Я представляю|Логотип)\b/.test(l)).join("\n")) || {}; }
    catch (e) { toast("Не разобрано: " + e.message, true); return; }
    for (const [k, v] of Object.entries(o)) {
      if (!ORDER.includes(k)) continue;
      if (k === "tier" && P.m.tier === "extended") continue; // письмо о бесплатной ступени не понижает оплаченный профиль
      P.m[k] = LISTS[k] ? (Array.isArray(v) ? v : []) : (k === "confirmed" ? String(v).slice(0, 10) : v);
    }
    const who = (txt.match(/^Подтверждает: (.+)$/m) || [])[1];
    dirty = true; redraw();
    toast(who ? `Заполнено по письму: ${who}` : "Форма заполнена — проверьте и сохраните");
  }

  // ======================= Лицензии =======================
  const lf = {country: "all", adding: false};
  const HEAD = {kz: "Казахстан", uz: "Узбекистан", kg: "Кыргызстан", tj: "Таджикистан"};
  function viewLicenses() {
    const d = S.data, L = d.licenses;
    const ev = L.events.filter(e => lf.country === "all" || e.country === lf.country);
    const kinds = Object.entries(L.kinds);
    const kc = k => ["issued", "extended", "resumed"].includes(k) ? "b-conf" : k === "revoked" ? "b-bad" : ["suspended", "partial"].includes(k) ? "b-warn" : "";
    view.innerHTML = `<div class="tools">
      <div class="seg" role="group">${[["all", "Все"], ...CC.map(c => [c, d.countries[c].name])].map(([v, t]) => `<button type="button" data-c="${v}" aria-pressed="${lf.country === v}">${t}</button>`).join("")}</div>
      <span class="muted small">Сверено с регуляторами ${dRu(L.checked)}</span><span class="spacer"></span>
      <button class="btn" id="lcheck">Отметить сверку сегодня</button><button class="btn btn-p" id="ladd">${ICON.plus}Добавить событие</button></div>
    ${lf.adding ? `<form class="card" id="lform" style="margin-bottom:20px" novalidate><div class="card-h"><h2>Новое лицензионное событие</h2><span class="muted small">только по сообщению регулятора, со ссылкой</span></div>
      <div class="fs-b">
        <div class="f"><label for="l-country">Страна</label><select id="l-country">${CC.map(c => `<option value="${c}"${(lf.country === c) ? " selected" : ""}>${esc(d.countries[c].name)}</option>`).join("")}</select></div>
        <div class="f"><label for="l-kind">Решение</label><select id="l-kind">${kinds.map(([k, t]) => `<option value="${k}">${esc(t)}</option>`).join("")}</select></div>
        <div class="f"><label for="l-co">Компания</label><select id="l-co"></select></div>
        <div class="f"><label for="l-name">Название в событии</label><input id="l-name" placeholder="как в сообщении регулятора"></div>
        <div class="f"><label for="l-date">Дата</label><input id="l-date" type="date"><span class="hint">вступления в силу; если её нет — решения или сообщения</span></div>
        <div class="f"><label for="l-dtext">Дата словами (если точной нет)</label><input id="l-dtext" placeholder="например, «декабрь 2025»"></div>
        <div class="f w"><label for="l-text">Что решено</label><textarea id="l-text" rows="3"></textarea></div>
        <div class="f"><label for="l-url">Ссылка на сообщение регулятора</label><input id="l-url" type="url" placeholder="https://"></div>
        <div class="f"><label for="l-dnote">Пояснение к дате</label><input id="l-dnote"></div>
        <div class="f w"><div class="row"><button class="btn btn-p" type="submit">Сохранить и опубликовать</button><button class="btn" type="button" id="lcancel">Отмена</button><span class="hint" id="lerr"></span></div></div>
      </div></form>` : ""}
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Дата</th><th class="hide-m">Страна</th><th>Компания</th><th>Решение</th><th class="hide-m">Суть</th><th></th></tr></thead><tbody>
      ${ev.map(e => `<tr><td class="num" style="white-space:nowrap">${e.date_text ? esc(e.date_text) : dRu(e.date)}</td><td class="hide-m">${esc(d.countries[e.country]?.name)}</td>
        <td class="co"><b>${esc(e.company)}</b>${e.company_id ? `<span><a href="#/profiles/${esc(e.company_id)}">${esc(e.company_id)}</a></span>` : ""}</td>
        <td><span class="badge ${kc(e.kind)}">${esc(L.kinds[e.kind] || e.kind)}</span></td><td class="hide-m small">${esc(e.text_ru)}</td>
        <td><a href="${href(e.url)}" target="_blank" rel="noopener" aria-label="Источник">${ICON.ext}</a></td></tr>`).join("") || '<tr><td colspan="6" class="empty">Событий нет</td></tr>'}
    </tbody></table></div>
    <p class="small muted">Правка и удаление уже внесённых событий — в <a href="#/files?path=content%2Flicenses.yaml">файле лицензий</a>.</p>`;
    $$("[data-c]", view).forEach(b => b.addEventListener("click", () => { lf.country = b.dataset.c; viewLicenses(); }));
    $("#ladd").addEventListener("click", () => { lf.adding = true; viewLicenses(); $("#l-text").scrollIntoView({block: "center"}); });
    $("#lcheck").addEventListener("click", () => saveLicenses(null));
    const f = $("#lform");
    if (!f) return;
    const fillCos = () => {
      const c = $("#l-country").value;
      $("#l-co").innerHTML = '<option value="">— нет в реестре —</option>' + d.companies.filter(x => x.country === c).map(x => `<option value="${esc(x.id)}">${esc(x.short)}</option>`).join("");
    };
    fillCos();
    $("#l-country").addEventListener("change", fillCos);
    $("#l-co").addEventListener("change", e => { const c = company(e.target.value); if (c && !$("#l-name").value) $("#l-name").value = c.short; });
    $("#lcancel").addEventListener("click", () => { lf.adding = false; viewLicenses(); });
    f.addEventListener("input", () => { dirty = true; });
    f.addEventListener("submit", e => {
      e.preventDefault();
      const v = id => $("#" + id).value.trim();
      const ev = {date: v("l-date"), country: v("l-country"), company: v("l-name"), company_id: v("l-co"), kind: v("l-kind"), text_ru: v("l-text"), url: v("l-url"), date_text: v("l-dtext"), date_note: v("l-dnote")};
      const miss = [];
      if (!/^\d{4}-\d{2}-\d{2}$/.test(ev.date)) miss.push("дата");
      if (!ev.company) miss.push("название");
      if (!ev.text_ru) miss.push("что решено");
      if (!/^https?:\/\//.test(ev.url)) miss.push("ссылка на регулятора");
      if (miss.length) { $("#lerr").textContent = "Нужно: " + miss.join(", "); $("#lerr").classList.add("over"); return; }
      saveLicenses(ev);
    });
  }

  async function saveLicenses(ev) {
    try {
      const f = await api("file?path=content%2Flicenses.yaml");
      let t = f.content;
      if (ev) {
        const lines = [`  - date: ${Y.scalar(ev.date)}`, `    country: ${ev.country}`, `    company: ${Y.scalar(ev.company)}`];
        if (ev.company_id) lines.push(`    company_id: ${ev.company_id}`);
        lines.push(`    kind: ${ev.kind}`, `    text_ru: ${Y.scalar(ev.text_ru)}`, `    url: ${Y.scalar(ev.url)}`);
        if (ev.date_text) lines.push(`    date_text: ${Y.scalar(ev.date_text)}`);
        if (ev.date_note) lines.push(`    date_note: ${Y.scalar(ev.date_note)}`);
        const block = lines.join("\n") + "\n";
        const head = new RegExp(`^  # -+ ${HEAD[ev.country]} -+\\n`, "m");
        if (head.test(t)) t = t.replace(head, m => m + block);
        else if (/^events:\n/m.test(t)) t = t.replace(/^events:\n/m, m => m + block);
        else throw new Error("В файле лицензий нет раздела events");
      }
      t = /^checked: .*$/m.test(t) ? t.replace(/^checked: .*$/m, `checked: ${Y.scalar(today())}`) : `checked: ${Y.scalar(today())}\n` + t;
      const parsed = Y.parse(t);
      if (!Array.isArray(parsed.events)) throw new Error("После правки файл не читается — изменение не сохранено");
      const ok = await confirmDlg(ev ? "Добавить событие?" : "Отметить сверку?", ev
        ? `<p><b>${esc(ev.company)}</b> — ${esc(S.data.licenses.kinds[ev.kind])}, ${ev.date_text ? esc(ev.date_text) : dRu(ev.date)}</p><p class="small">${esc(ev.text_ru)}</p>`
        : `<p>Дата сверки лицензий с сообщениями регуляторов станет ${dRu(today())}. На сайте она видна на странице «Лицензии».</p>`, "Сохранить");
      if (!ok) return;
      await api("file", {path: "content/licenses.yaml", content: t, sha: f.sha, message: ev ? `лицензия: ${ev.company} — ${S.data.licenses.kinds[ev.kind]}` : "лицензии сверены"});
      if (ev) { S.data.licenses.events.unshift({...ev}); S.data.licenses.events.sort((a, b) => b.date.localeCompare(a.date)); }
      S.data.licenses.checked = today();
      S.saved.push({what: ev ? `Лицензия: ${ev.company}` : "Сверка лицензий", at: new Date().toISOString()});
      lf.adding = false; dirty = false;
      toast("Сохранено. Сайт обновится через 2–4 минуты"); loadStatus(); badges(); viewLicenses();
    } catch (e) { toast(e.message, true); }
  }

  // ======================= Статистика карточек =======================
  const sf = {days: 30, country: "all", only: "seen", sort: "view"};
  S.st = {};
  async function loadStats(days) { if (!S.st[days]) S.st[days] = await api("stats?days=" + days); return S.st[days]; }
  const COUNTRY_RU = {KZ: "Казахстан", UZ: "Узбекистан", KG: "Кыргызстан", TJ: "Таджикистан", TM: "Туркменистан", RU: "Россия", US: "США", GB: "Великобритания",
    DE: "Германия", CN: "Китай", TR: "Турция", AE: "ОАЭ", CH: "Швейцария", FR: "Франция", NL: "Нидерланды", XX: "не определена"};
  const ccName = c => COUNTRY_RU[c] || c;
  const topC = (o, n = 3) => Object.entries(o || {}).sort((a, b) => b[1] - a[1]).slice(0, n);

  async function viewStats() {
    view.innerHTML = '<p class="loading">Считаю просмотры…</p>';
    const st = await loadStats(sf.days), d = S.data, all = profilesAll();
    if (st.unavailable) { view.innerHTML = '<div class="setup"><h2>Хранилище счётчика не подключено</h2><p>Нужен KV QUESTIONS или STATS в настройках Cloudflare Pages.</p></div>'; return; }
    const rows = d.companies.map(c => ({c, x: st.companies[c.id] || {view: 0, site: 0, phone: 0, email: 0, c: {}, l: {}}}))
      .filter(r => (sf.country === "all" || r.c.country === sf.country) && (sf.only === "all" || (sf.only === "prof" && all[r.c.id]) || (sf.only === "seen" && r.x.view)))
      .sort((a, b) => (b.x[sf.sort] || 0) - (a.x[sf.sort] || 0) || a.c.short.localeCompare(b.c.short, "ru"));
    const days = [];
    for (let i = sf.days - 1; i >= 0; i--) { const k = new Date(Date.now() - i * 864e5).toISOString().slice(0, 10); days.push([k, st.daily[k] || 0]); }
    const max = Math.max(1, ...days.map(x => x[1]));
    const seen = Object.values(st.companies).filter(x => x.view).length;
    const head = (k, t) => `<th class="num"><button type="button" class="th-sort" data-sort="${k}" aria-pressed="${sf.sort === k}">${t}</button></th>`;
    view.innerHTML = `<div class="tools">
      <div class="seg" role="group" aria-label="Период">${[[7, "7 дней"], [30, "30 дней"], [90, "90 дней"], [365, "Год"]].map(([v, t]) => `<button type="button" data-days="${v}" aria-pressed="${sf.days === v}">${t}</button>`).join("")}</div>
      <div class="seg" role="group">${[["all", "Все"], ...CC.map(c => [c, d.countries[c].name])].map(([v, t]) => `<button type="button" data-sc="${v}" aria-pressed="${sf.country === v}">${t}</button>`).join("")}</div>
      <div class="seg" role="group">${[["all", "Все компании"], ["seen", "С просмотрами"], ["prof", "С профилем"]].map(([v, t]) => `<button type="button" data-so="${v}" aria-pressed="${sf.only === v}">${t}</button>`).join("")}</div>
      <span class="spacer"></span><button class="btn" id="stcsv">Скачать CSV</button></div>
    <dl class="stats" style="margin-bottom:20px">
      <div class="card stat"><dt>Просмотры карточек</dt><dd>${st.total.view}</dd><div class="sub">с ${dRu(st.since)} · ${seen} компаний</div></div>
      <div class="card stat"><dt>Переходы на сайт компании</dt><dd>${st.total.site || 0}</dd><div class="sub">${st.total.view ? ((st.total.site || 0) / st.total.view * 100).toFixed(1).replace(".", ",") + "% от просмотров" : "—"}</div></div>
      <div class="card stat"><dt>Звонки и письма</dt><dd>${(st.total.phone || 0) + (st.total.email || 0)}</dd><div class="sub">нажатия на телефон и почту</div></div>
      <div class="card stat"><dt>В среднем в день</dt><dd>${Math.round(st.total.view / sf.days * 10) / 10}</dd><div class="sub">просмотров за ${sf.days} дн</div></div>
    </dl>
    <section class="card" style="margin-bottom:20px"><div class="card-h"><h2>Просмотры по дням</h2><span class="muted small">без ботов и без редакции</span></div>
      <div class="card-b"><div class="spark" style="height:120px" role="img" aria-label="Просмотры карточек по дням">${days.map(([k, n], i) => `<i class="${i === days.length - 1 ? "today" : ""}" style="height:${Math.max(2, n / max * 100)}%" title="${k}: ${n}"></i>`).join("")}</div>
      <div class="spark-x"><span>${dRu(days[0][0])}</span><span>сегодня</span></div></div></section>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Компания</th><th class="hide-m">Профиль</th>${head("view", "Просмотры")}${head("site", "На сайт")}<th class="num hide-m">Телефон · почта</th><th class="hide-m">Откуда читают</th><th></th></tr></thead><tbody>
      ${rows.slice(0, 300).map(({c, x}) => `<tr><td class="co"><b><a href="/ru/companies/${esc(c.id)}/" target="_blank" rel="noopener">${esc(c.short)}</a></b><span>${esc(d.countries[c.country]?.name || c.country)}</span></td>
        <td class="hide-m">${tierBadge(all[c.id])}</td><td class="num">${x.view}</td><td class="num">${x.site || 0}</td><td class="num hide-m">${(x.phone || 0) + (x.email || 0)}</td>
        <td class="hide-m small">${topC(x.c).map(([k, n]) => `${esc(ccName(k))} ${n}`).join(" · ") || '<span class="muted">—</span>'}</td>
        <td>${x.view ? `<button class="btn btn-s" data-rep="${esc(c.id)}">Отчёт</button>` : ""}</td></tr>`).join("") || '<tr><td colspan="7" class="empty">Нет данных</td></tr>'}
    </tbody></table></div>
    <p class="small muted">Счёт ведётся с запуска счётчика: каждый открытый просмотр карточки (по-русски и по-английски) и нажатия на сайт, телефон и почту. Без cookies и без данных о посетителях; боты, предзагрузка и вошедшая в админку редакция не считаются. Страна — по сети посетителя.</p>`;
    $$("[data-days]", view).forEach(b => b.addEventListener("click", () => { sf.days = +b.dataset.days; viewStats(); }));
    $$("[data-sc]", view).forEach(b => b.addEventListener("click", () => { sf.country = b.dataset.sc; viewStats(); }));
    $$("[data-so]", view).forEach(b => b.addEventListener("click", () => { sf.only = b.dataset.so; viewStats(); }));
    $$("[data-sort]", view).forEach(b => b.addEventListener("click", () => { sf.sort = b.dataset.sort; viewStats(); }));
    $$("[data-rep]", view).forEach(b => b.addEventListener("click", () => companyReport(b.dataset.rep, sf.days)));
    $("#stcsv").addEventListener("click", () => {
      const out = [["id", "компания", "страна", "просмотры", "переходы на сайт", "телефон", "почта", "русская версия", "английская версия", "страны читателей"],
        ...rows.map(({c, x}) => [c.id, c.short, c.country, x.view, x.site || 0, x.phone || 0, x.email || 0, x.l.ru || 0, x.l.en || 0, topC(x.c, 10).map(([k, n]) => `${k} ${n}`).join("; ")])];
      const csv = "\ufeff" + out.map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"})); a.download = `statistika-kartochek-${sf.days}d-${today()}.csv`; a.click();
    });
  }

  // Отчёт для компании: печатная страница (сохранить как PDF из браузера)
  async function companyReport(id, days) {
    const st = await loadStats(days), c = company(id), x = st.companies[id] || {view: 0, site: 0, phone: 0, email: 0, c: {}, l: {}};
    const w = window.open("", "_blank");
    if (!w) { toast("Браузер не дал открыть окно отчёта — разрешите всплывающие окна", true); return; }
    const rowsC = topC(x.c, 10).map(([k, n]) => `<tr><td>${esc(ccName(k))}</td><td class="n">${n}</td><td class="n">${x.view ? Math.round(n / x.view * 100) : 0}%</td></tr>`).join("");
    w.document.write(`<!doctype html><html lang="ru"><head><meta charset="utf-8"><title>Отчёт CAIM — ${esc(c.short)}</title><style>
      body{font:15px/1.5 "IBM Plex Sans",system-ui,sans-serif;color:#1d1b17;max-width:720px;margin:40px auto;padding:0 24px}
      h1{font:600 26px/1.25 "Source Serif 4",Georgia,serif;margin:0 0 4px}.m{color:#6f6a60;font-size:13px}
      .k{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:24px 0}.k div{border:1px solid #ddd8ce;border-radius:12px;padding:14px 16px}
      .k b{display:block;font-size:28px;font-weight:500}.k span{font-size:13px;color:#57534b}
      table{width:100%;border-collapse:collapse;margin-top:8px}td,th{padding:8px 0;border-bottom:1px solid #e7e3da;text-align:left;font-size:14px}.n{text-align:right}
      h2{font:600 17px "Source Serif 4",Georgia,serif;margin:28px 0 4px}footer{margin-top:32px;font-size:12px;color:#6f6a60}button{margin-top:16px}@media print{button{display:none}}
    </style></head><body>
      <div class="m">Central Asia Insurance Market · centralasiainsurance.org</div>
      <h1>${esc(c.short)}: карточка в каталоге</h1><div class="m">${esc(c.name)} · ${dRu(st.since)} — ${dRu(today())}</div>
      <div class="k"><div><b>${x.view}</b><span>просмотров карточки</span></div><div><b>${x.site || 0}</b><span>переходов на сайт компании</span></div><div><b>${(x.phone || 0) + (x.email || 0)}</b><span>нажатий на телефон и почту</span></div></div>
      <p>По-русски — ${x.l.ru || 0}, по-английски — ${x.l.en || 0} просмотров.</p>
      ${rowsC ? `<h2>Откуда читают</h2><table><thead><tr><th>Страна</th><th class="n">Просмотры</th><th class="n">Доля</th></tr></thead><tbody>${rowsC}</tbody></table>` : ""}
      <footer>Как считаем: открытия страницы карточки (/ru/ и /en/) без ботов и предзагрузки; нажатия на ссылки сайта, телефона и почты на карточке. Без cookies и без данных о посетителях. Страна определяется по сети посетителя. Ссылка на карточку: https://centralasiainsurance.org/ru/companies/${esc(id)}/</footer>
      <button onclick="print()">Сохранить в PDF</button></body></html>`);
    w.document.close();
  }

  // ======================= Вопросы =======================
  const qf = {only: "all", q: ""};
  async function loadQuestions() { S.q = await api("questions?limit=1000"); return S.q; }
  function qSpark() {
    const days = [];
    for (let i = 29; i >= 0; i--) { const d = new Date(Date.now() - i * 864e5).toISOString().slice(0, 10); days.push([d, S.q.days[d] || 0]); }
    const max = Math.max(1, ...days.map(x => x[1]));
    return `<div class="spark" role="img" aria-label="Вопросы по дням за 30 дней">${days.map(([d, n], i) => `<i class="${i === 29 ? "today" : ""}" style="height:${Math.max(2, n / max * 100)}%" title="${d}: ${n}"></i>`).join("")}</div>
      <div class="spark-x"><span>${dRu(days[0][0])}</span><span>сегодня</span></div>`;
  }
  function qLast(n) {
    const it = S.q.items.slice(0, n);
    return it.length ? `<ul class="issues" style="margin-top:14px">${it.map(x => `<li><span class="dot ${x.hits ? "ok" : "warn"}"></span><div>${esc(x.q)}<div class="li-meta">${ago(x.t)}${x.hits ? "" : " · ответа на сайте нет"}</div></div></li>`).join("")}</ul>` : '<p class="muted" style="margin-top:14px">Вопросов пока нет</p>';
  }
  async function viewQuestions() {
    if (!S.q) { view.innerHTML = '<p class="loading">Загружаю вопросы…</p>'; await loadQuestions(); badges(); }
    const it = S.q.items.filter(x => (qf.only === "all" || !x.hits) && (!qf.q || x.q.toLowerCase().includes(qf.q.toLowerCase())));
    const none = S.q.items.filter(x => !x.hits).length;
    const freq = {};
    for (const x of S.q.items) { const k = x.q.toLowerCase().replace(/[?!.,]+/g, "").replace(/\s+/g, " ").trim(); (freq[k] = freq[k] || {n: 0, q: x.q, hits: 0}).n++; freq[k].hits = Math.max(freq[k].hits, x.hits || 0); }
    const top = Object.values(freq).filter(x => x.n > 1).sort((a, b) => b.n - a.n).slice(0, 8);
    view.innerHTML = `<div class="grid g-home" style="margin-bottom:20px">
      ${top.length ? `<section class="card c12"><div class="card-h"><h2>Чаще всего спрашивают</h2><span class="muted small">повторяющиеся вопросы, без ответа — кандидаты в новые материалы</span></div>
        <ul class="list">${top.map(x => `<li><span class="dot ${x.hits ? "ok" : "warn"}"></span><div class="li-main">${esc(x.q)}${x.hits ? "" : '<div class="li-meta">ответа на сайте нет</div>'}</div><span class="li-side mono">${x.n}×</span></li>`).join("")}</ul></section>` : ""}
      <section class="card c8"><div class="card-h"><h2>По дням</h2><span class="muted small">хранятся 90 дней</span></div><div class="card-b">${qSpark()}</div></section>
      <section class="card c4"><dl class="stat" style="margin:0"><dt>Без ответа на сайте</dt><dd>${none}</dd><div class="sub">из ${S.q.items.length} последних. Еженедельная автоматика собирает из них темы для гайдов</div></dl></section></div>
    <div class="tools"><input class="search" type="search" placeholder="Поиск по вопросам" value="${esc(qf.q)}" aria-label="Поиск по вопросам">
      <div class="seg" role="group"><button type="button" data-o="all" aria-pressed="${qf.only === "all"}">Все</button><button type="button" data-o="none" aria-pressed="${qf.only === "none"}">Без ответа</button></div>
      <span class="count">${it.length}</span><button class="btn" id="qcsv">Скачать CSV</button></div>
    <div class="tbl-wrap"><table class="tbl qs"><thead><tr><th>Когда</th><th>Вопрос</th><th class="hide-m">Язык</th><th class="hide-m">Страница</th><th>Нашлось</th></tr></thead><tbody>
      ${it.slice(0, 500).map(x => `<tr><td>${new Date(x.t).toLocaleString("ru-RU", {day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"})}</td><td class="q">${esc(x.q)}</td>
        <td class="hide-m">${esc(x.lang || "")}</td><td class="hide-m small">${x.page ? `<a href="${href(x.page)}" target="_blank" rel="noopener">${esc(String(x.page).replace(/^https?:\/\/[^/]+/, ""))}</a>` : ""}</td>
        <td>${x.hits ? `<span class="badge b-conf">${x.hits}</span>` : '<span class="badge b-warn">нет</span>'}</td></tr>`).join("") || '<tr><td colspan="5" class="empty">Вопросов нет</td></tr>'}
    </tbody></table></div>`;
    const s = $(".search", view);
    s.addEventListener("input", () => { qf.q = s.value; const p = s.selectionStart; viewQuestions(); const n = $(".search", view); n.focus(); n.setSelectionRange(p, p); });
    $$("[data-o]", view).forEach(b => b.addEventListener("click", () => { qf.only = b.dataset.o; viewQuestions(); }));
    $("#qcsv").addEventListener("click", () => {
      const rows = [["время", "вопрос", "язык", "страница", "нашлось"], ...it.map(x => [new Date(x.t).toISOString(), x.q, x.lang || "", x.page || "", x.hits || 0])];
      const csv = "﻿" + rows.map(r => r.map(v => `"${String(v).replace(/"/g, '""')}"`).join(",")).join("\n");
      const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"})); a.download = `voprosy-${today()}.csv`; a.click();
    });
  }

  // ======================= Материалы =======================
  const KIND = {news: "Новости", reviews: "Обзоры", guides: "Гайды", posts: "Статьи компаний"};
  const cf = {kind: "news", q: ""};
  function viewContent() {
    const d = S.data, list = (d.articles[cf.kind] || []).filter(a => !cf.q || a.title.toLowerCase().includes(cf.q.toLowerCase()));
    view.innerHTML = `<div class="tools"><div class="seg" role="group">${Object.entries(KIND).map(([k, t]) => `<button type="button" data-k="${k}" aria-pressed="${cf.kind === k}">${t} <span class="muted">${(d.articles[k] || []).length}</span></button>`).join("")}</div>
      <input class="search" type="search" placeholder="Поиск по заголовку" value="${esc(cf.q)}" aria-label="Поиск по заголовку"><span class="spacer"></span>
      <button class="btn btn-p" id="cnew">${ICON.plus}${cf.kind === "news" ? "Новая новость" : cf.kind === "posts" ? "Статья компании" : "Новая публикация"}</button></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Дата</th><th>Заголовок</th><th class="hide-m">Страна</th><th></th></tr></thead><tbody>
      ${list.map(a => `<tr><td class="num" style="white-space:nowrap">${dRu(a.date)}</td><td class="co"><b>${esc(a.title)}</b><span class="mono">${esc(a.slug)}</span></td>
        <td class="hide-m">${esc(d.countries[a.country]?.name || "")}</td>
        <td style="white-space:nowrap"><a class="btn btn-s" href="${href(a.url)}" target="_blank" rel="noopener">На сайте</a> <a class="btn btn-s" href="#/files?path=${encodeURIComponent(a.file)}">Править</a></td></tr>`).join("") || '<tr><td colspan="4" class="empty">Ничего нет</td></tr>'}
    </tbody></table></div>
    <p class="small muted">Снять материал с сайта: в файле добавьте строку <span class="mono">hidden: true</span> в шапку — файл останется в истории.</p>`;
    $$("[data-k]", view).forEach(b => b.addEventListener("click", () => { cf.kind = b.dataset.k; viewContent(); }));
    const s = $(".search", view);
    s.addEventListener("input", () => { cf.q = s.value; const p = s.selectionStart; viewContent(); const n = $(".search", view); n.focus(); n.setSelectionRange(p, p); });
    $("#cnew").addEventListener("click", newArticle);
  }

  const TR = {а: "a", б: "b", в: "v", г: "g", д: "d", е: "e", ё: "e", ж: "zh", з: "z", и: "i", й: "y", к: "k", л: "l", м: "m", н: "n", о: "o", п: "p", р: "r", с: "s", т: "t", у: "u", ф: "f", х: "kh", ц: "ts", ч: "ch", ш: "sh", щ: "sch", ъ: "", ы: "y", ь: "", э: "e", ю: "yu", я: "ya", қ: "k", ғ: "g", ӯ: "u", ҳ: "h", ҷ: "j", ӣ: "i", ң: "n", ү: "u", ө: "o", ә: "a", ұ: "u", і: "i"};
  const slugify = s => s.toLowerCase().split("").map(c => TR[c] ?? c).join("").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 60).replace(/-$/, "");

  async function newArticle() {
    const posts = cf.kind === "posts";
    const d = await confirmDlg(cf.kind === "news" ? "Новая новость" : posts ? "Статья компании" : "Новая публикация", `<div class="f" style="margin-bottom:12px"><label for="na-t">Заголовок</label><input id="na-t"></div>
      ${posts ? `<div class="f" style="margin-bottom:12px"><label for="na-co">Компания</label><select id="na-co">${S.data.companies.filter(c => c.status !== "revoked").map(c => `<option value="${esc(c.id)}">${esc(c.short)} · ${esc(S.data.countries[c.country]?.name || c.country)}</option>`).join("")}</select><span class="hint">статья появится на карточке компании с пометкой «Материал компании»</span></div>`
        : `<div class="f"><label for="na-c">Страна</label><select id="na-c"><option value="">весь регион</option>${CC.map(c => `<option value="${c}">${esc(S.data.countries[c].name)}</option>`).join("")}</select></div>`}`, "Создать черновик");
    if (!d) return;
    const title = $("#na-t", d).value.trim();
    const co = posts ? company($("#na-co", d).value) : null;
    const country = posts ? (co ? co.country : "") : $("#na-c", d).value;
    if (!title) return;
    const path = `content/${cf.kind}/ru/${today()}-${slugify(title)}.md`;
    S.draft = {path, content: posts
      ? `---\ntitle: ${Y.scalar(title)}\ndate: ${Y.scalar(today())}\ncountry: ${Y.scalar(country)}\ncompany_id: ${Y.scalar(co.id)}\n---\n\nТекст статьи компании. Факты — проверяемые, без сравнений с конкурентами и обещаний доходности.\n`
      : `---\ntitle: ${Y.scalar(title)}\ndate: ${Y.scalar(today())}\n${country ? `country: ${Y.scalar(country)}\n` : ""}source_url: ""\nsource_title: ""\nimportance: 2\n---\n\nТекст новости. Каждая цифра — со ссылкой на документ регулятора.\n`};
    location.hash = "#/files?path=" + encodeURIComponent(path);
  }

  // ======================= Файлы =======================
  const F = {open: {}, exp: {content: true}, path: null, sha: null, orig: ""};
  async function viewFiles(r) {
    const path = r.qs.get("path");
    view.innerHTML = `<div class="fx"><nav class="card" aria-label="Файлы"><div class="crumb">content/</div><ul class="tree" id="tree"><li class="muted small" style="padding:8px">Загружаю…</li></ul></nav>
      <section class="card" id="fed">${path ? '<p class="card-b muted">Открываю файл…</p>' : `<div class="card-b"><h2 style="margin-bottom:8px">Файлы сайта</h2>
        <p class="muted" style="margin:0 0 8px">Тексты и данные: материалы, реестр компаний, события, обязательное страхование, настройки сайта.</p>
        <p class="small muted" style="margin:0">Код и автоматика отсюда не меняются. Если после сохранения сборка не пройдёт, сайт останется прежним, а в шапке появится красный статус — откройте его, там причина.</p></div>`}</section></div>`;
    await drawTree();
    if (path) await openFile(path);
  }

  async function drawTree() {
    const roots = ["content"];
    const load = async dir => { if (!F.open[dir]) F.open[dir] = (await api("tree?dir=" + encodeURIComponent(dir))).items; return F.open[dir]; };
    const rec = async (dir, depth) => {
      const items = await load(dir);
      let h = "";
      for (const it of items) {
        if (it.type === "dir") {
          h += `<li><a href="#" data-dir="${esc(it.path)}" aria-expanded="${!!F.exp[it.path]}" style="padding-left:${10 + depth * 14}px">${ICON.folder}${esc(it.name)}</a></li>`;
          if (F.exp[it.path]) h += await rec(it.path, depth + 1);
        } else h += `<li><a href="#/files?path=${encodeURIComponent(it.path)}" class="${F.path === it.path ? "on" : ""}" style="padding-left:${10 + depth * 14}px">${ICON.doc}${esc(it.name)}</a></li>`;
      }
      return h;
    };
    try {
      let h = "";
      for (const r of roots) { h += `<li><a href="#" data-dir="${r}" aria-expanded="${!!F.exp[r]}">${ICON.folder}<b style="font-weight:500">${r}</b></a></li>`; if (F.exp[r]) h += await rec(r, 1); }
      $("#tree").innerHTML = h;
      $$("[data-dir]", $("#tree")).forEach(a => a.addEventListener("click", async e => { e.preventDefault(); F.exp[a.dataset.dir] = !F.exp[a.dataset.dir]; await drawTree(); }));
    } catch (e) { $("#tree").innerHTML = `<li class="small muted" style="padding:8px">${esc(e.message)}</li>`; }
  }

  async function openFile(path) {
    let content, sha, isNew = false;
    if (S.draft && S.draft.path === path) { content = S.draft.content; sha = null; isNew = true; }
    else {
      const f = await api("file?path=" + encodeURIComponent(path));
      if (f.content === null) { $("#fed").innerHTML = `<p class="card-b muted">Файла ${esc(path)} нет</p>`; return; }
      content = f.content; sha = f.sha;
    }
    F.path = path; F.sha = sha; F.orig = isNew ? "" : content;
    $$("#tree a").forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#/files?path=" + encodeURIComponent(path)));
    const site = path.match(/^content\/(news|reviews|guides|posts)\/ru\/(.+)\.md$/);
    $("#fed").innerHTML = `<div class="card-h"><div><h2 class="mono" style="font-size:13px;font-family:var(--mono)">${esc(path)}</h2>${isNew ? '<span class="badge">новый файл</span>' : ""}</div>
      <div class="row">${site && !isNew ? `<a class="btn btn-s" href="/ru/${site[1]}/${site[2]}/" target="_blank" rel="noopener">На сайте ${ICON.ext}</a>` : ""}</div></div>
      <textarea class="code" id="code" spellcheck="${/\.md$/.test(path)}" aria-label="Содержимое файла">${esc(content)}</textarea>
      <div class="card-b row" style="border-top:1px solid var(--line)"><input class="search" id="cmsg" placeholder="Что изменено (для истории)" style="flex:1;min-width:200px">
        <button class="btn btn-p" id="fsave">Сохранить и опубликовать</button></div>
      <div class="card-b small" id="fcheck" style="padding-top:0"></div>`;
    const code = $("#code");
    code.addEventListener("input", () => { dirty = code.value !== F.orig; checkFile(); });
    code.addEventListener("keydown", e => { if (e.key === "Tab") { e.preventDefault(); const s = code.selectionStart; code.setRangeText("  ", s, code.selectionEnd, "end"); code.dispatchEvent(new Event("input")); } });
    $("#fsave").addEventListener("click", saveFile);
    if (isNew) dirty = true;
    checkFile();
  }

  function checkFile() {
    const t = $("#code").value, out = $("#fcheck");
    let msg = "", bad = false;
    if (/\.ya?ml$/.test(F.path)) {
      try { Y.parse(t); msg = '<span class="row"><span class="dot ok"></span>YAML читается</span>'; }
      catch (e) { bad = /табуляц/.test(e.message); msg = `<span class="row"><span class="dot ${bad ? "bad" : "warn"}"></span>${esc(e.message)}${bad ? "" : " — проверьте формат: если сборка его не примет, сайт останется прежним"}</span>`; }
    } else if (/\.md$/.test(F.path)) {
      const m = t.match(/^---\n([\s\S]*?)\n---\n/);
      if (!m) { msg = '<span class="row"><span class="dot bad"></span>Нет шапки между строками ---</span>'; bad = true; }
      else if (!/^title:/m.test(m[1]) || !/^date:/m.test(m[1])) { msg = '<span class="row"><span class="dot bad"></span>В шапке нужны title и date</span>'; bad = true; }
      else msg = `<span class="row"><span class="dot ok"></span>Шапка в порядке · ${t.length - m[0].length} знаков текста</span>`;
    }
    out.innerHTML = msg;
    $("#fsave").disabled = bad || !dirty;
  }

  async function saveFile() {
    const t = $("#code").value;
    const ok = await confirmDlg("Сохранить файл?", `<p class="mono small">${esc(F.path)}</p><p class="small">Изменение попадёт в репозиторий, сайт обновится через 2–4 минуты.</p>`, "Сохранить");
    if (!ok) return;
    try {
      const r = await api("file", {path: F.path, content: t, sha: F.sha, message: $("#cmsg").value || (F.sha ? "правка " : "новый файл ") + F.path.split("/").pop()});
      F.sha = r.sha; F.orig = t; dirty = false; if (S.draft && S.draft.path === F.path) S.draft = null;
      F.open[F.path.split("/").slice(0, -1).join("/")] = null;
      S.saved.push({what: F.path.split("/").pop(), at: new Date().toISOString()});
      toast("Сохранено. Сайт обновится через 2–4 минуты"); loadStatus(); checkFile(); drawTree();
    } catch (e) { toast(e.message, true); }
  }

  // ---------- запуск ----------
  $(".menu-btn").addEventListener("click", () => { const s = $("#side"); s.classList.toggle("open"); $(".menu-btn").setAttribute("aria-expanded", s.classList.contains("open")); });
  (async () => {
    try {
      const r = await fetch("/admin/data.json", {cache: "no-store", credentials: "same-origin"});
      if (r.status === 401) { location.href = "/admin/login"; return; }
      S.data = await r.json();
    } catch (e) { view.innerHTML = `<p class="empty">Данные сайта не загрузились: ${esc(e.message)}</p>`; return; }
    badges();
    render();
    await loadStatus();
    if (route().name === "home") render();
  })();
})();
