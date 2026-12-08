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

// Каталог компаний: поиск по названию и фильтр по виду деятельности, без перезагрузки.
(() => {
  const q = document.getElementById("dir-q");
  if (!q) return;
  const rows = [...document.querySelectorAll("table.dir tbody tr")];
  const btns = [...document.querySelectorAll(".seg button")];
  let type = "";
  const apply = () => {
    const v = q.value.trim().toLowerCase();
    rows.forEach(r => r.classList.toggle("hide", (v && !r.dataset.name.includes(v)) || (type && !r.dataset.type.split(" ").includes(type))));
  };
  q.addEventListener("input", apply);
  btns.forEach(b => b.addEventListener("click", () => {
    btns.forEach(x => x.classList.toggle("on", x === b)); type = b.dataset.type; document.body.classList.toggle("f-reinsurer", type === "reinsurer"); apply();
  }));
})();
