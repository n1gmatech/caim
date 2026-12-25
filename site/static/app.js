// Вкладки по шаблону WAI-ARIA: в порядке Tab только выбранная, переключение стрелками, Home и End
function rovingTabs(tabs, pick) {
  const sync = () => tabs.forEach(t => t.tabIndex = t.getAttribute("aria-selected") === "true" ? 0 : -1);
  sync();
  tabs.forEach((t, i) => {
    t.addEventListener("click", sync);
    t.addEventListener("keydown", e => {
      const k = {ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1}[e.key];
      if (k === undefined) return;
      e.preventDefault();
      const n = tabs[(k + tabs.length) % tabs.length];
      pick(n); sync(); n.focus();
    });
  });
}
// Меню «Рынки» (<details>): закрывается по Esc и по клику вне меню
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  document.querySelectorAll("details[open]").forEach(d => { if (d.closest(".nav")) { d.open = false; d.querySelector("summary").focus(); } });
});
document.addEventListener("click", e => {
  document.querySelectorAll(".nav details[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; });
});
// шрифты подключаются без блокировки отрисовки (без встроенного onload — его запрещает CSP)

// Меню на телефоне
(() => {
  const b = document.querySelector(".burger"), n = document.getElementById("nav");
  if (b && n) b.addEventListener("click", () => { const o = n.classList.toggle("open"); b.setAttribute("aria-expanded", o); });
})();
// «Спросить CAIM»: вопрос уходит на /api/ask (Cloudflare Worker), ответ — только по данным сайта, со ссылками.
(() => {
  const f = document.getElementById("ask-form"), q = document.getElementById("ask-q"), out = document.getElementById("ask-a");
  if (!f) return;
  const esc = s => s.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  f.addEventListener("submit", async e => {
    e.preventDefault();
    out.textContent = "…";
    try {
      const r = await fetch("/api/ask", {method: "POST", headers: {"content-type": "application/json"},
        body: JSON.stringify({q: q.value, lang: document.documentElement.lang, page: location.pathname})});
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      out.innerHTML = esc(d.answer) + (d.sources?.length ? "<p class='muted'>" +
        d.sources.map((s, i) => `[${i + 1}] <a href="${esc(s.url)}">${esc(s.title)}</a>`).join("<br>") + "</p>" : "");
    } catch (err) {
      out.textContent = document.documentElement.lang === "ru" ? "Сервис временно недоступен." : "Temporarily unavailable.";
    }
  });
})();
// Лента новостей: листается кнопками, клавишами и пальцем; без автопрокрутки.
(() => {
  document.querySelectorAll(".feed").forEach(feed => {
    const track = feed.querySelector(".feed-track"), cards = [...track.children];
    const pos = feed.querySelector(".feed-pos"), bar = feed.querySelector(".feed-bar i");
    const [prev, next] = feed.querySelectorAll(".feed-btn");
    if (!cards.length) return;
    const step = () => cards[0].getBoundingClientRect().width + parseFloat(getComputedStyle(track).columnGap || 16);
    const update = () => {
      const max = track.scrollWidth - track.clientWidth;
      const i = Math.round(track.scrollLeft / step());
      const visible = Math.max(1, Math.round(track.clientWidth / step()));
      if (pos) pos.textContent = String(Math.min(i + 1, cards.length)).padStart(2, "0");
      prev.disabled = track.scrollLeft <= 2;
      next.disabled = track.scrollLeft >= max - 2;
      if (bar) {
        const w = Math.min(1, visible / cards.length);
        bar.style.width = (w * 100) + "%";
        bar.style.transform = `translateX(${max > 0 ? (track.scrollLeft / max) * ((1 - w) / w) * 100 : 0}%)`;
      }
    };
    const go = dir => track.scrollBy({left: dir * step(), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth"});
    prev.addEventListener("click", () => go(-1));
    next.addEventListener("click", () => go(1));
    track.addEventListener("keydown", e => {
      if (e.key === "ArrowRight") { e.preventDefault(); go(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); go(-1); }
    });
    track.addEventListener("scroll", () => requestAnimationFrame(update), {passive: true});
    addEventListener("resize", update);
    update();
  });
})();

// Каталог компаний: поиск по названию и фильтр по виду деятельности, без перезагрузки; состояние — в адресе.
(() => {
  const q = document.getElementById("dir-q");
  if (!q) return;
  const rows = [...document.querySelectorAll("table.dir tbody tr")];
  const secs = [...document.querySelectorAll(".dir-sec")];
  const btns = [...document.querySelectorAll(".seg button")];
  const none = document.querySelector(".dir-none");
  const url = new URL(location.href);
  let type = url.searchParams.get("type") || "";
  q.value = url.searchParams.get("q") || "";
  const apply = () => {
    const v = q.value.trim().toLowerCase();
    let shown = 0;
    rows.forEach(r => {
      const hide = (v && !r.dataset.name.includes(v)) || (type && !r.dataset.type.split(" ").includes(type));
      r.classList.toggle("hide", hide);
      if (!hide) shown++;
    });
    secs.forEach(s => { const t = s.querySelector("tbody"); if (t) s.hidden = !t.querySelector("tr:not(.hide)"); });
    btns.forEach(x => { x.classList.toggle("on", x.dataset.type === type); x.setAttribute("aria-pressed", x.dataset.type === type); });
    document.body.classList.toggle("f-reinsurer", type === "reinsurer");
    if (none) none.hidden = shown > 0;
    const u = new URL(location.href);
    v ? u.searchParams.set("q", v) : u.searchParams.delete("q");
    type ? u.searchParams.set("type", type) : u.searchParams.delete("type");
    history.replaceState(null, "", u);
  };
  q.addEventListener("input", apply);
  btns.forEach(b => b.addEventListener("click", () => { type = b.dataset.type; apply(); }));
  document.querySelector(".dir-reset")?.addEventListener("click", () => { q.value = ""; type = ""; apply(); q.focus(); });
  apply();
})();
// Поиск в шапке: компании (кириллица и латиница), страны, материалы. Индекс /find.json грузится при первом открытии.
(() => {
  const btn = document.querySelector(".find-btn"), box = document.getElementById("find");
  if (!btn || !box) return;
  const q = document.getElementById("find-q"), list = document.getElementById("find-r");
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const T = {а:"a",б:"b",в:"v",г:"g",ғ:"g",д:"d",е:"e",ё:"e",ж:"j",з:"z",и:"i",й:"i",ӣ:"i",і:"i",к:"k",қ:"k",л:"l",м:"m",н:"n",ң:"n",
    о:"o",ө:"o",ӯ:"u",п:"p",р:"r",с:"s",т:"t",у:"u",ү:"u",ұ:"u",ў:"u",ф:"f",х:"h",ҳ:"h",һ:"h",ц:"ts",ч:"ch",ҷ:"j",ш:"sh",щ:"sh",ъ:"",ы:"i",ь:"",э:"e",ә:"a",ю:"yu",я:"ya"};
  // Обе стороны сводятся к одному «латинскому скелету»: Халык = Halyk = Khalyk, Kommesk = Коммеск
  const norm = s => String(s).toLowerCase().replace(/[^\s]/g, ch => T[ch] ?? ch)
    .replace(/kh/g, "h").replace(/x/g, "h").replace(/q/g, "k").replace(/w/g, "v").replace(/[yj]/g, "i")
    .replace(/[ʻʼ‘’'`]/g, "").replace(/(.)\1+/g, "$1").replace(/[^a-z0-9]+/g, " ").trim();
  let idx = null, sel = -1;
  const load = async () => {
    if (idx) return;
    try { idx = (await (await fetch("/find.json")).json()).map(x => ({...x, n: norm(x.t + " " + x.k)})); } catch { idx = []; }
  };
  const open = async () => { box.hidden = false; btn.setAttribute("aria-expanded", "true"); q.focus(); await load(); run(); };
  const close = () => { box.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  const run = () => {
    const words = norm(q.value).split(" ").filter(Boolean);
    sel = -1;
    if (!words.length || !idx) { list.innerHTML = ""; return; }
    const hits = idx.filter(x => words.every(w => x.n.includes(w)))
      .sort((a, b) => (b.n.startsWith(words[0]) - a.n.startsWith(words[0])) || (a.s.startsWith("Нов") - b.s.startsWith("Нов"))).slice(0, 12);
    list.innerHTML = hits.length ? hits.map(x => `<li><a href="${esc(x.u)}"><b>${esc(x.t)}</b><span>${esc(x.s)}</span></a></li>`).join("")
      : `<li class="find-none">${document.documentElement.lang === "ru" ? "Ничего не нашлось" : "Nothing found"}</li>`;
  };
  btn.addEventListener("click", () => box.hidden ? open() : close());
  q.addEventListener("input", run);
  q.addEventListener("keydown", e => {
    const links = [...list.querySelectorAll("a")];
    if (e.key === "Escape") { close(); btn.focus(); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault(); if (!links.length) return;
      sel = (sel + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length;
      links.forEach((a, i) => a.classList.toggle("on", i === sel));
    } else if (e.key === "Enter" && links.length) { e.preventDefault(); location.href = links[Math.max(sel, 0)].href; }
  });
  box.addEventListener("keydown", e => { if (e.key === "Escape") { close(); btn.focus(); } });
  btn.setAttribute("aria-expanded", "false");
  document.addEventListener("keydown", e => { if (e.key === "/" && !/input|textarea/i.test(e.target.tagName)) { e.preventDefault(); open(); } });
  document.addEventListener("click", e => { if (!box.hidden && !box.contains(e.target) && !btn.contains(e.target)) close(); });
})();
// Сравнение рынков: вкладки периодов, выбранный период — в адресе (#2026-Q1)
(() => {
  const tabs = [...document.querySelectorAll(".cmp-tab[aria-controls]")];
  if (!tabs.length) return;
  const show = (t, push) => {
    tabs.forEach(x => { const on = x === t; x.setAttribute("aria-selected", on); document.getElementById(x.getAttribute("aria-controls")).hidden = !on; });
    if (push) history.replaceState(null, "", "#" + t.id.slice(4));
  };
  tabs.forEach(t => t.addEventListener("click", () => show(t, true)));
  rovingTabs(tabs, t => show(t, true));
  const h = document.getElementById("tab-" + location.hash.slice(1));
  if (h) show(h, false);
})();
// Заявка партнёра: форма собирает письмо в почтовой программе, данные никуда не отправляются с сайта
(() => {
  const f = document.getElementById("partner-form");
  if (!f) return;
  f.addEventListener("submit", e => {
    e.preventDefault();
    const d = new FormData(f), v = k => (d.get(k) || "").toString().trim();
    const body = [`Компания: ${v("company")}`, `Контакт: ${v("name")}, ${v("contact")}`, `Формат: ${d.getAll("format").join(", ") || "—"}`,
      `Страны: ${d.getAll("country").join(", ") || "—"}`, "", v("message")].join("\n");
    location.href = `mailto:${f.dataset.to}?subject=${encodeURIComponent("Партнёрство: " + (v("company") || "заявка"))}&body=${encodeURIComponent(body)}`;
  });
})();
// Ссылка на график: копируем адрес страницы с якорем
document.querySelectorAll(".copy-link[data-anchor]").forEach(b => b.addEventListener("click", async () => {
  const url = location.origin + location.pathname + "#" + b.dataset.anchor;
  try { await navigator.clipboard.writeText(url); b.textContent = "Скопировано"; } catch { prompt("Ссылка на график", url); }
  setTimeout(() => (b.textContent = "Ссылка на график"), 2000);
}));
document.querySelectorAll(".embed-code textarea").forEach(t => t.addEventListener("focus", () => t.select()));
// Сравнение компаний: страна и до 4 компаний, выбор хранится в адресе (#kz:id1,id2)
(() => {
  const el = document.getElementById("cco-data");
  if (!el) return;
  const D = JSON.parse(el.textContent);
  const cSel = document.getElementById("cco-country"), slots = [...document.querySelectorAll(".cco-co")];
  const table = document.getElementById("cco-table"), foot = document.getElementById("cco-foot");
  const nb = " ";
  const num = (v, d) => v == null ? "—" : Number(v).toLocaleString("ru-RU", {maximumFractionDigits: d, minimumFractionDigits: d}).replace(/\s/g, nb).replace("-", "−");
  const pct = v => v == null ? "—" : (v * 100).toFixed(1).replace(".", ",") + "%";
  const spct = v => v == null ? "—" : (v >= 0 ? "+" : "−") + Math.abs(v * 100).toFixed(1).replace(".", ",") + "%";
  const esc = s => String(s).replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  const fill = code => {
    const d = D[code];
    slots.forEach(s => {
      const groups = {};
      d.rows.forEach(r => (groups[r.g] = groups[r.g] || []).push(r));
      s.innerHTML = '<option value="">—</option>' + Object.entries(groups).map(([g, rs]) =>
        (g ? `<optgroup label="${esc(g)}">` : "") + rs.map(r => `<option value="${esc(r.id)}">${esc(r.n)}</option>`).join("") + (g ? "</optgroup>" : "")).join("");
    });
  };
  const render = push => {
    const code = cSel.value, d = D[code];
    const picked = slots.map(s => d.rows.find(r => r.id === s.value)).filter(Boolean);
    if (push) history.replaceState(null, "", "#" + code + (picked.length ? ":" + picked.map(r => r.id).join(",") : ""));
    if (!picked.length) { table.innerHTML = '<tbody><tr><td class="cco-empty">Выберите компании выше</td></tr></tbody>'; foot.textContent = ""; return; }
    const head = "<thead><tr><th>Показатель</th>" + picked.map(r => `<th class="n"><a href="${esc(r.u)}">${esc(r.n)}</a></th>`).join("") + "</tr></thead>";
    const unit = `, ${d.unit} ${d.currency}`.replace(" ,", ",");
    const line = (lab, f) => `<tr><td>${lab}</td>` + picked.map(r => `<td class="n">${f(r)}</td>`).join("") + "</tr>";
    const rows = [
      d.split ? line("Группа", r => esc(r.g || "—")) : "",
      line("Место по премиям", r => r.rank + (r.of ? ` из ${r.of}` : "")),
      ...d.keys.map(([k, lab]) => line(lab + (k === "contracts" ? "" : unit), r => num(r.m[k], k === "contracts" ? 0 : 1))),
      line(d.split ? "Доля в группе" : "Доля рынка по премиям", r => pct(r.share)),
      line("Уровень выплат", r => pct(r.payout)),
      line("Рост премий за год", r => spct(r.growth)),
    ].join("");
    table.innerHTML = head + "<tbody>" + rows + "</tbody>";
    foot.innerHTML = `Источник: <a href="${esc(d.src.u)}" rel="nofollow">${esc(d.src.t)}</a> · ${esc(d.period_ru)}. Порядок компаний — как вы выбрали.`;
  };
  const fromHash = () => {
    const [code, ids] = decodeURIComponent(location.hash.slice(1)).split(":");
    if (D[code]) cSel.value = code;
    fill(cSel.value);
    const list = (ids || "").split(",").filter(Boolean);
    const def = D[cSel.value].rows.slice(0, 2).map(r => r.id);
    (list.length ? list : def).slice(0, 4).forEach((id, i) => (slots[i].value = id));
    render(false);
  };
  cSel.addEventListener("change", () => { fill(cSel.value); D[cSel.value].rows.slice(0, 2).forEach((r, i) => (slots[i].value = r.id)); render(true); });
  slots.forEach(s => s.addEventListener("change", () => render(true)));
  document.getElementById("cco-copy").addEventListener("click", async e => {
    const b = e.currentTarget;
    try { await navigator.clipboard.writeText(location.href); b.textContent = "Скопировано"; } catch { prompt("Ссылка на сравнение", location.href); }
    setTimeout(() => (b.textContent = "Скопировать ссылку на сравнение"), 2000);
  });
  fromHash();
})();
// Лицензии: фильтр событий по стране; без JS видны все события
(() => {
  const ctl = [...document.querySelectorAll("[data-lic-filter]")];
  if (!ctl.length) return;
  const tabs = document.querySelector(".lic-tabs");
  const f = c => {
    document.querySelectorAll(".t-lic tbody tr").forEach(r => { r.hidden = !!c && r.dataset.c !== c; });
    document.querySelectorAll(".lic-year").forEach(s => { s.hidden = !s.querySelector("tbody tr:not([hidden])"); });
    tabs.querySelectorAll(".cmp-tab").forEach(a => a.setAttribute("aria-selected", a.dataset.licFilter === c));
  };
  ctl.forEach(a => a.addEventListener("click", e => {
    e.preventDefault(); f(a.dataset.licFilter);
    if (!tabs.contains(a)) tabs.scrollIntoView({ behavior: "smooth", block: "start" });
  }));
  const h = location.hash.slice(1);
  if (h && ctl.some(a => a.dataset.licFilter === h)) f(h);
})();
// Подтверждение карточки: форма собирает письмо в почтовой программе, с сайта ничего не отправляется
(() => {
  const f = document.getElementById("confirm-form");
  if (!f) return;
  const sel = f.elements.company, err = document.getElementById("conf-err"), dom = document.getElementById("conf-domain");
  const c = new URLSearchParams(location.search).get("c");
  if (c && [...sel.options].some(o => o.value === c)) sel.value = c;
  const host = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch (e) { return ""; } };
  const site = () => host(f.elements.website.value) || host(sel.selectedOptions[0]?.dataset.w || "");
  const checkDomain = () => {
    const m = (f.elements.sender_email.value.split("@")[1] || "").toLowerCase(), s = site();
    dom.hidden = !(m && s && !(m === s || m.endsWith("." + s)));
    dom.textContent = `Домен почты (${m}) не совпадает с сайтом компании (${s}). Письмо с другого домена мы попросим подтвердить официальным письмом компании.`;
  };
  ["input", "change"].forEach(ev => f.addEventListener(ev, checkDomain));
  const desc = f.elements.description_ru, n = document.getElementById("conf-n");
  desc.addEventListener("input", () => { n.textContent = desc.value.length; });
  const q = v => JSON.stringify(v.trim());
  f.addEventListener("submit", e => {
    e.preventDefault();
    const v = k => (f.elements[k].value || "").trim();
    const miss = ["company", "sender", "role", "sender_email"].filter(k => !v(k));
    if (miss.length || !f.elements.ok.checked) {
      err.hidden = false;
      err.textContent = !f.elements.ok.checked && !miss.length ? "Отметьте согласие внизу формы." : "Заполните компанию, имя, должность и корпоративную почту.";
      return;
    }
    err.hidden = true;
    const today = new Date().toISOString().slice(0, 10);
    const lines = ["# --- профиль: content/companies/profiles/" + v("company") + ".yaml ---", "tier: confirmed", "confirmed: " + q(today)];
    for (const k of ["website", "phone", "email", "address", "disclosure_url", "description_ru"]) if (v(k)) lines.push(k + ": " + q(v(k)));
    if (/^\d{4}$/.test(v("founded"))) lines.push("founded: " + v("founded"));
    const soc = v("social").split(",").map(s => s.trim()).filter(Boolean);
    if (soc.length) { lines.push("social:"); soc.forEach(u => lines.push("  - {name: " + q(host(u) || "ссылка") + ", url: " + q(u) + "}")); }
    lines.push("# --- конец ---");
    const body = [`Компания: ${sel.selectedOptions[0].textContent.trim()} (${v("company")})`,
      `Подтверждает: ${v("sender")}, ${v("role")}, ${v("sender_email")}`,
      "Я представляю компанию и подтверждаю, что сведения верны; компания согласна на публикацию в каталоге CAIM и на перевод описания на английский.",
      "Логотип — во вложении.", "", ...lines].join("\n");
    const subj = "Подтверждение карточки " + v("company");
    const box = document.getElementById("conf-copy");
    box.hidden = false; box.querySelector("textarea").value = body;
    location.href = `mailto:${f.dataset.to}?subject=${encodeURIComponent(subj)}&body=${encodeURIComponent(body)}`;
  });
})();
// Профиль компании: переключатель RU/EN описания
(() => {
  document.querySelectorAll(".lang-sw").forEach(sw => {
    const bs = [...sw.querySelectorAll("button[aria-controls]")];
    const pick = b => bs.forEach(x => {
      const on = x === b; x.setAttribute("aria-selected", on);
      document.getElementById(x.getAttribute("aria-controls")).hidden = !on;
    });
    bs.forEach(b => b.addEventListener("click", () => pick(b)));
    rovingTabs(bs, pick);
  });
})();
// Переходы с карточки компании (сайт, телефон, почта) — для отчёта компании; без cookies
(() => {
  const m = location.pathname.match(/^\/(ru|en)\/companies\/([a-z0-9][a-z0-9-]+)\/$/);
  if (!m || !navigator.sendBeacon) return;
  document.addEventListener("click", e => {
    const a = e.target.closest && e.target.closest("a[data-hit]");
    if (a) navigator.sendBeacon("/api/hit", JSON.stringify({id: m[2], ev: a.dataset.hit}));
  });
})();

/* ---------- CAIM Glass Horizon: карта, вкладки, график динамики, нижнее меню ---------- */
(function () {
  // «Ещё» в нижнем меню открывает то же меню, что и кнопка-бургер
  var more = document.querySelector(".bnav-more"), nav = document.getElementById("nav"), burger = document.querySelector(".burger");
  if (more && nav) more.addEventListener("click", function () {
    var o = nav.classList.toggle("open");
    more.setAttribute("aria-expanded", o); if (burger) burger.setAttribute("aria-expanded", o);
    if (o) { window.scrollTo({ top: 0, behavior: "smooth" }); var f = nav.querySelector("a,summary"); if (f) f.focus({ preventScroll: true }); }
  });

  // карта ↔ список стран: подсветка синхронно, по наведению и по фокусу с клавиатуры
  var hero = document.querySelector(".gh-hero");
  if (hero) {
    var lang = document.documentElement.lang === "en" ? "en" : "ru";
    var set = function (c) { hero.querySelectorAll("[data-c]").forEach(function (el) { el.classList.toggle("hl", !!c && el.dataset.c === c); }); };
    hero.querySelectorAll("[data-c]").forEach(function (el) {
      el.addEventListener("mouseenter", function () { set(el.dataset.c); });
      el.addEventListener("mouseleave", function () { set(null); });
      el.addEventListener("focus", function () { set(el.dataset.c); });
      el.addEventListener("blur", function () { set(null); });
    });
    hero.querySelectorAll("path.gh-c").forEach(function (p) {
      p.addEventListener("click", function () { location.href = "/" + lang + "/" + p.dataset.c + "/"; });
    });
  }

  // график динамики: данные — из файлов регуляторов, встроены в страницу как JSON
  var box = document.getElementById("dyn-chart"), raw = document.getElementById("dyn-data");
  if (!box || !raw) return;
  var D = JSON.parse(raw.textContent), en = D.lang === "en";
  var codes = D.order || Object.keys(D.dyn); if (!codes.length) return;
  var state = { m: "premiums", c: codes[0] };
  var nf = function (v, d) {
    var s = Math.abs(v).toLocaleString(en ? "en-US" : "ru-RU", { maximumFractionDigits: d, minimumFractionDigits: d });
    return (v < 0 ? "−" : "") + s;
  };
  var short = function (v) {
    if (!v) return "0";
    var a = Math.abs(v), L = en ? ["trn", "bn", "m"] : ["трлн", "млрд", "млн"];
    if (a >= 1e6) return nf(v / 1e6, 1) + " " + L[0];
    if (a >= 1e3) return nf(v / 1e3, a >= 1e4 ? 0 : 1) + " " + L[1];
    return nf(v, a >= 100 ? 0 : 1) + " " + L[2];
  };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  function draw() {
    var d = D.dyn[state.c], m = state.m, g = m === "growth";
    var pts = d.pts.map(function (p) { return { l: p.label, v: g ? (p.growth == null ? null : p.growth * 100) : p[m] }; });
    var have = pts.filter(function (p) { return p.v != null; });
    var note = document.getElementById("dyn-note");
    if (have.length < (g ? 1 : 2)) {
      box.innerHTML = '<p class="gchart-na">' + esc(D.t.none) + "</p>";
      box.setAttribute("aria-label", D.t.none);
      return;
    }
    var W = 420, H = 210, L = 64, B = 26, T = 12, R = 6, iw = W - L - R, ih = H - B - T;
    var vals = have.map(function (p) { return p.v; });
    var lo = Math.min(0, Math.min.apply(null, vals)), hi = Math.max(0, Math.max.apply(null, vals));
    if (hi === lo) hi = lo + 1;
    var y = function (v) { return T + ih - (v - lo) / (hi - lo) * ih; };
    var bw = iw / pts.length, out = [];
    for (var k = 0; k <= 4; k++) {
      var v = lo + (hi - lo) * k / 4, yy = y(v).toFixed(1);
      out.push('<line x1="' + L + '" x2="' + (W - R) + '" y1="' + yy + '" y2="' + yy + '" class="gc-grid"/>');
      out.push('<text x="' + (L - 6) + '" y="' + (+yy + 4) + '" class="gc-ax" text-anchor="end">' + (g ? nf(v, 0) + "%" : short(v)) + "</text>");
    }
    var line = [];
    pts.forEach(function (p, i) {
      var cx = L + bw * i + bw / 2;
      out.push('<text x="' + cx + '" y="' + (H - 9) + '" class="gc-ax" text-anchor="middle">' + esc(p.l) + "</text>");
      if (p.v == null) { out.push('<text x="' + cx + '" y="' + (y(0) - 6) + '" class="gc-ax" text-anchor="middle">—</text>'); return; }
      var y0 = y(0), y1 = y(p.v), w = Math.min(46, bw * 0.56);
      out.push('<rect x="' + (cx - w / 2).toFixed(1) + '" y="' + Math.min(y0, y1).toFixed(1) + '" width="' + w.toFixed(1) + '" height="' + Math.max(1, Math.abs(y0 - y1)).toFixed(1) +
        '" rx="5" class="gc-bar' + (g && p.v < 0 ? " neg" : "") + '"><title>' + esc(p.l) + ": " + (g ? nf(p.v, 1) + "%" : nf(p.v, 1) + " " + D.t.unit + " " + d.currency) + "</title></rect>");
      if (!g) line.push(cx.toFixed(1) + "," + y1.toFixed(1));
    });
    if (line.length > 1) {
      out.push('<polyline points="' + line.join(" ") + '" class="gc-line"/>');
      line.forEach(function (xy) { var a = xy.split(","); out.push('<circle cx="' + a[0] + '" cy="' + a[1] + '" r="4" class="gc-dot"/>'); });
    }
    var unit = g ? D.t.gunit : D.t.unit + " " + d.currency;
    box.innerHTML = '<p class="gc-unit">' + esc(d.name) + " · " + esc(unit) + '</p><svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(d.name + ", " + unit) + '">' + out.join("") + "</svg>";
    if (note && d.source) note.textContent = D.t.src + ": " + d.source;
  }
  var tabs = document.querySelectorAll(".gtab");
  tabs.forEach(function (b, i) {
    b.addEventListener("click", function () {
      state.m = b.dataset.m;
      tabs.forEach(function (x) { x.setAttribute("aria-selected", x === b); x.tabIndex = x === b ? 0 : -1; });
      draw();
    });
    b.addEventListener("keydown", function (e) {
      var j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : null;
      if (j === null) return;
      e.preventDefault(); var n = tabs[(j + tabs.length) % tabs.length]; n.focus(); n.click();
    });
  });
  document.querySelectorAll(".gchip").forEach(function (b) {
    b.addEventListener("click", function () {
      state.c = b.dataset.c;
      document.querySelectorAll(".gchip").forEach(function (x) { x.setAttribute("aria-pressed", x === b); });
      draw();
    });
  });
  draw();
})();

/* ---------- Мониторинг регулирования: фильтры по стране, типу и тексту ---------- */
(function () {
  var tb = document.getElementById("reg-table"); if (!tb) return;
  var c = document.getElementById("reg-c"), ty = document.getElementById("reg-t"), q = document.getElementById("reg-q");
  var rows = Array.prototype.slice.call(tb.tBodies[0].rows), n = document.getElementById("reg-n"), none = document.getElementById("reg-none");
  var f = document.querySelector(".greg-f"); if (f) f.addEventListener("submit", function (e) { e.preventDefault(); });
  var norm = function (s) { return (s || "").toLowerCase().replace(/ё/g, "е"); };
  function run() {
    var cv = c ? c.value : "", tv = ty ? ty.value : "", qv = norm(q ? q.value.trim() : ""), k = 0;
    rows.forEach(function (r) {
      var ok = (!cv || r.dataset.c === cv) && (!tv || r.dataset.t === tv) && (!qv || norm(r.textContent).indexOf(qv) >= 0);
      r.hidden = !ok; if (ok) k++;
    });
    n.textContent = k; none.hidden = k > 0;
  }
  [c, ty].forEach(function (el) { if (el) el.addEventListener("change", run); });
  if (q) q.addEventListener("input", run);
})();
