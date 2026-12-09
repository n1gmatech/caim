"""Картинки для соцсетей и квартальная инфографика.

Когда ссылку на страницу пересылают в Telegram, WhatsApp, LinkedIn или Facebook, мессенджер
показывает картинку из og:image. Здесь она собирается сама из тех же данных, что и страница:
главная цифра, крупнейшие компании, источник, пейзаж страны внизу.

Шрифт — IBM Plex Sans, как на сайте (скачивается при сборке); если сети нет — DejaVu Sans.
Если нет ни того, ни другого, картинки не создаются, а сайт собирается как обычно.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont

import art

FONT_DIR = Path(__file__).parent / ".fonts"
# В Google Fonts Plex Sans теперь один вариативный файл: начертание выбираем осью wght
PLEX = "https://github.com/google/fonts/raw/main/ofl/ibmplexsans/IBMPlexSans%5Bwdth,wght%5D.ttf"
FALLBACK = {"Regular": "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "Medium": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}

PAPER, INK, INK2, INK3, LAPIS, LINE = "#f7f5f0", "#1d1b17", "#57534b", "#8a857a", "#1f4e9c", "#e4dfd4"
BAR_BG = "#ebe6db"


def _font_path(style: str) -> str | None:
    p = FONT_DIR / "IBMPlexSans-VF.ttf"
    if not p.exists():
        try:
            r = requests.get(PLEX, timeout=30)
            if r.ok and r.content[:4] in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
                FONT_DIR.mkdir(exist_ok=True)
                p.write_bytes(r.content)
        except requests.RequestException:
            pass
    if p.exists():
        return str(p)
    return FALLBACK[style] if Path(FALLBACK[style]).exists() else None


_FONTS: dict = {}


def font(size: int, medium: bool = False):
    key = (size, medium)
    if key not in _FONTS:
        path = _font_path("Medium" if medium else "Regular")
        if not path:
            raise RuntimeError("нет шрифта с кириллицей")
        f = ImageFont.truetype(path, size)
        if path.endswith("-VF.ttf"):
            try:
                axes = f.get_variation_axes()
                want = {"weight": 500 if medium else 400, "wght": 500 if medium else 400, "width": 100, "wdth": 100}
                f.set_variation_by_axes([want.get(str(a.get("name", b"")).strip("b'").lower(), a.get("default", 0)) for a in axes])
            except Exception:  # noqa: BLE001 — без поддержки осей останется начертание по умолчанию (Regular)
                pass
        _FONTS[key] = f
    return _FONTS[key]


def available() -> bool:
    try:
        font(20)
        return True
    except (RuntimeError, OSError):
        return False


def _landscape(img: Image.Image, code: str | None, top: int, height: int, scale: float = 1.0):
    band = Image.new("RGB", (img.width, height), PAPER)
    d = ImageDraw.Draw(band)
    for color, pts in art.polygons(code, img.width, height, scale):
        d.polygon(pts, fill=color)
    img.paste(band, (0, top))


def _brand(d: ImageDraw.ImageDraw, x: int, y: int, size: int = 22):
    s = int(size * 1.15)
    d.rounded_rectangle((x, y, x + s, y + s), radius=5, fill=LAPIS)
    d.text((x + s / 2, y + s / 2), "CA", font=font(int(size * .55), True), fill="#ffffff", anchor="mm")
    d.text((x + s + 10, y + s / 2), "Central Asia Insurance Market", font=font(size, True), fill=INK, anchor="lm")


def _wrap(d, text: str, f, width: int, max_lines: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while d.textlength(lines[-1] + "…", font=f) > width and " " in lines[-1]:
            lines[-1] = lines[-1].rsplit(" ", 1)[0]
        lines[-1] = lines[-1].rstrip(",.;:—-") + "…"
    return lines


def _bars(d, x, y, width, rows, fmt_val, row_h=34, name_w=300):
    """Горизонтальные полосы крупнейших компаний: первая — акцентом, остальные — серым."""
    top = max((v for _, v in rows), default=0) or 1
    for i, (name, v) in enumerate(rows):
        yy = y + i * row_h
        d.text((x, yy + row_h / 2 - 2), _fit(d, name, font(20), name_w - 16), font=font(20), fill=INK2, anchor="lm")
        bx, bw = x + name_w, width - name_w - 130
        d.rounded_rectangle((bx, yy + 10, bx + bw, yy + row_h - 14), radius=4, fill=BAR_BG)
        d.rounded_rectangle((bx, yy + 10, bx + max(6, bw * v / top), yy + row_h - 14), radius=4,
                            fill=LAPIS if i == 0 else "#a99b80")
        d.text((x + width, yy + row_h / 2 - 2), fmt_val(v), font=font(20, True), fill=INK, anchor="rm")


def _fit(d, text: str, f, width: int) -> str:
    if d.textlength(text, font=f) <= width:
        return text
    while text and d.textlength(text + "…", font=f) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def country_card(path: Path, *, name: str, period: str, value: str, unit: str, sub: str,
                 top: list, fmt_val, source: str, code: str):
    """1200×630: страна, главная цифра, три крупнейшие компании, источник, пейзаж страны."""
    img = Image.new("RGB", (1200, 630), PAPER)
    d = ImageDraw.Draw(img)
    _landscape(img, code, 460, 170, .8)
    _brand(d, 64, 52)
    d.text((1136, 64), f"{name} · {period}", font=font(24), fill=INK2, anchor="rm")
    d.text((64, 128), value, font=font(88, True), fill=INK, anchor="lt")
    vw = d.textlength(value, font=font(88, True))
    d.text((64 + vw + 18, 184), unit, font=font(32), fill=INK2, anchor="ls")
    d.text((64, 232), sub, font=font(26), fill=INK2, anchor="lt")
    if top:
        _bars(d, 64, 292, 1072, top[:3], fmt_val)
    d.text((64, 448), f"Источник: {source}", font=font(18), fill=INK3, anchor="ls")
    img.save(path, optimize=True)


def article_card(path: Path, *, kind: str, title: str, date: str, code: str | None):
    """1200×630 для новости, обзора или гайда: рубрика, заголовок, дата, пейзаж страны."""
    img = Image.new("RGB", (1200, 630), PAPER)
    d = ImageDraw.Draw(img)
    _landscape(img, code, 450, 180, .7)
    _brand(d, 64, 52)
    d.text((1136, 64), kind, font=font(24), fill=LAPIS, anchor="rm")
    f = font(54, True)
    lines = _wrap(d, title, f, 1072, 4)
    if len(lines) == 4:
        f = font(46, True)
        lines = _wrap(d, title, f, 1072, 4)
    y = 140
    for ln in lines:
        d.text((64, y), ln, font=f, fill=INK, anchor="lt")
        y += int(f.size * 1.22)
    d.text((64, 430), date, font=font(22), fill=INK3, anchor="ls")
    img.save(path, optimize=True)


def home_card(path: Path, tagline: str):
    img = Image.new("RGB", (1200, 630), PAPER)
    d = ImageDraw.Draw(img)
    _landscape(img, None, 380, 250, 1.0)
    _brand(d, 64, 60, 30)
    y = 150
    for ln in _wrap(d, tagline, font(46, True), 1000, 3):
        d.text((64, y), ln, font=font(46, True), fill=INK, anchor="lt")
        y += 58
    d.text((64, y + 18), "centralasiainsurance.org", font=font(24), fill=INK3, anchor="lt")
    img.save(path, optimize=True)


def infographic(path: Path, *, name: str, period: str, unit: str, premiums: str, claims: str | None,
                yoy: str | None, payout: str | None, top3_share: str | None, top: list, fmt_val,
                group: str | None = None,
                source: str, code: str, n_companies: int):
    """1080×1350 (формат ленты Instagram и LinkedIn): рынок страны в одной картинке."""
    img = Image.new("RGB", (1080, 1350), PAPER)
    d = ImageDraw.Draw(img)
    _landscape(img, code, 60, 230, .9)
    d.rectangle((0, 290, 1080, 1350), fill=PAPER)
    _brand(d, 64, 330, 24)
    d.text((64, 400), f"Страховой рынок: {name}", font=font(52, True), fill=INK, anchor="lt")
    d.text((64, 470), f"{period} · суммы в {unit}, нарастающим итогом с начала года", font=font(26), fill=INK2, anchor="lt")

    cells = [("Страховые премии", premiums), ("Выплаты", claims or "—"),
             ("Рост премий за год", yoy) if yoy else ("Компаний в отчёте", str(n_companies or "—")),
             ("Уровень выплат", payout or "—")]
    for i, (lab, val) in enumerate(cells):
        x, y = 64 + (i % 2) * 488, 540 + (i // 2) * 150
        d.rounded_rectangle((x, y, x + 464, y + 128), radius=14, fill="#fffdf9", outline=LINE, width=2)
        d.text((x + 24, y + 22), lab, font=font(22), fill=INK2, anchor="lt")
        d.text((x + 24, y + 60), val, font=font(44, True), fill=INK, anchor="lt")

    y = 860
    if top:
        head = f"Крупнейшие по премиям, {group.lower()}" if group else "Крупнейшие компании по премиям"
        if top3_share:
            head += f" · три первые — {top3_share}"
        d.text((64, y), _fit(d, head, font(24, True), 952), font=font(24, True), fill=INK, anchor="lt")
        _bars(d, 64, y + 48, 952, top[:5], fmt_val, row_h=50, name_w=360)
        y += 48 + 50 * min(5, len(top))
    else:
        d.text((64, y), "Регулятор публикует итоги рынка без разбивки по компаниям",
               font=font(24), fill=INK2, anchor="lt")
    foot = f"Источник: {source}"
    for i, ln in enumerate(textwrap.wrap(foot, 80)[:2]):
        d.text((64, 1240 + i * 30), ln, font=font(20), fill=INK3, anchor="lt")
    d.text((64, 1300), "centralasiainsurance.org · цифры регулятора без оценок", font=font(20), fill=INK3, anchor="lt")
    img.save(path, optimize=True)
