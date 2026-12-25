"""Рисунки сайта: панорама региона и шапки стран.

Пейзажи рисуются кодом в SVG, без картинок со стороны: весят пару килобайт, одинаково
резкие на любом экране и всегда в палитре сайта. Каждая страна — свой рельеф:
Казахстан — степь, юрты и берег Каспия, Туркменистан — барханы Каракумов,
Узбекистан — купола и минареты, Кыргызстан — Тянь-Шань, Таджикистан — Памир.
Панорама на главной — те же рельефы, плавно перетекающие с запада на восток.
"""
from __future__ import annotations

import math
import random

ORDER = ["kz", "tm", "uz", "kg", "tj"]  # с запада на восток, как на панораме
W = 1200

# Цвета слоёв: от дальнего к ближнему (бумага → тёплый серый → чернила)
FAR, MID, NEAR = "#DCEBFA", "#B9D6F2", "#8DB6E0"  # дальние хребты голубеют, как в дымке
SNOW, WATER, SUN = "#FFFFFF", "#9FCBF2", "#FFE2C2"


def _waves(x: float, seed: int, specs) -> float:
    rnd = random.Random(seed)
    h = 0.0
    for amp, period in specs:
        h += amp * math.sin(2 * math.pi * x / period + rnd.uniform(0, 6.28))
    return h


_CACHE: dict = {}


def _features(seed: int, gap: tuple, hgt: tuple, wid: tuple, skew: tuple = (1, 1)):
    """Случайные, но воспроизводимые вершины (или барханы) на всю ширину с запасом."""
    key = (seed, gap, hgt, wid, skew)
    if key not in _CACHE:
        rnd, x, out = random.Random(seed), -200.0, []
        while x < W + 200:
            x += rnd.uniform(*gap)
            out.append((x, rnd.uniform(*hgt), rnd.uniform(*wid), rnd.uniform(*skew)))
        _CACHE[key] = out
    return _CACHE[key]


def _range(x: float, feats, sharp: float = 1.3) -> float:
    """Профиль хребта: самая высокая из вершин над точкой (склоны могут быть несимметричны)."""
    best = 0.0
    for c, h, w, k in feats:
        d = x - c
        half = w * (k if d > 0 else 1)
        if abs(d) < half:
            best = max(best, h * (1 - abs(d) / half) ** sharp)
    return best


def _mtn(x, seed, gap, hgt, wid):
    return _range(x, _features(seed, gap, hgt, wid)) + _waves(x, seed, [(2.5, 37), (1.2, 13)])


# Высота рельефа (px над нижним краем) для каждой страны и слоя
def height(code: str, layer: str, x: float) -> float:
    s = {"far": 1, "mid": 2, "near": 3}[layer] * 101 + ORDER.index(code) * 7
    if code == "kz":    # степь: длинные пологие увалы, вдали — низкие сопки
        return {"far": 70 + _mtn(x, s, (90, 200), (8, 30), (90, 200)),
                "mid": 46 + _waves(x, s, [(8, 400), (4, 150)]),
                "near": 22 + _waves(x, s, [(3, 300), (1.5, 90)])}[layer]
    if code == "tm":    # барханы: пологий наветренный склон, крутой подветренный
        return {"far": 62 + _waves(x, s, [(6, 380), (3, 160)]),
                "mid": 38 + _range(x, _features(s, (60, 120), (20, 44), (70, 120), (.35, .5)), 1.6),
                "near": 18 + _range(x, _features(s, (50, 95), (12, 30), (55, 95), (.3, .45)), 1.8)}[layer]
    if code == "uz":    # предгорья и оазисы
        return {"far": 76 + _mtn(x, s, (80, 160), (10, 48), (80, 150)),
                "mid": 46 + _waves(x, s, [(8, 260), (3, 90)]),
                "near": 22 + _waves(x, s, [(2, 200)])}[layer]
    if code == "kg":    # Тянь-Шань
        return {"far": 96 + _mtn(x, s, (45, 110), (30, 105), (55, 120)),
                "mid": 58 + _mtn(x, s, (60, 140), (18, 62), (70, 140)),
                "near": 24 + _waves(x, s, [(6, 220), (2, 70)])}[layer]
    if code == "tj":    # Памир: выше и резче всех
        return {"far": 104 + _mtn(x, s, (40, 100), (40, 128), (45, 100)),
                "mid": 62 + _mtn(x, s, (55, 120), (24, 74), (60, 120)),
                "near": 24 + _waves(x, s, [(7, 200), (3, 60)])}[layer]
    raise KeyError(code)


def _blend(layer: str, x: float, width: float) -> float:
    """Панорама: страны занимают равные части ширины и плавно переходят друг в друга."""
    seg = width / len(ORDER)
    pos = x / seg - 0.5
    total = wsum = 0.0
    for i, code in enumerate(ORDER):
        w = max(0.0, 1 - abs(pos - i) / 0.9) ** 2
        if w:
            total += w * height(code, layer, x)
            wsum += w
    return total / wsum


def _path(hs, H: int, step: int) -> str:
    pts = " ".join(f"L{i * step},{H - h:.1f}" for i, h in enumerate(hs))
    return f"M0,{H} {pts} L{(len(hs) - 1) * step},{H} Z"


def _snow(hs, H: int, step: int, line: float) -> str:
    """Снежные шапки: верхушки выше линии снега, обрезанные по этой линии."""
    out, run = [], []
    for i, h in enumerate(hs):
        if h > line:
            run.append((i * step, H - h))
        elif run:
            if len(run) > 1:
                # нижний край снега рваный, как на настоящих склонах
                edge = " L".join(f"{x},{H - line + 4 * math.sin(x * .9):.1f}" for x, _ in reversed(run))
                out.append("M" + " L".join(f"{x},{y:.1f}" for x, y in run) + " L" + edge + " Z")
            run = []
    return " ".join(out)


def _yurt(x: float, ground: float, s: float = 1.0) -> str:
    w, h = 26 * s, 13 * s
    return (f'<path d="M{x - w / 2},{ground} L{x - w / 2},{ground - h * .55} Q{x},{ground - h * 1.35} {x + w / 2},{ground - h * .55} '
            f'L{x + w / 2},{ground} Z" fill="{NEAR}"/><rect x="{x - 3 * s}" y="{ground - 7 * s}" width="{6 * s}" height="{7 * s}" fill="{FAR}"/>')


def _domes(x: float, ground: float, s: float = 1.0) -> str:
    """Силуэт медресе: портал, два купола, минарет."""
    p = [f'<rect x="{x}" y="{ground - 26 * s}" width="{70 * s}" height="{26 * s}" fill="{NEAR}"/>',
         f'<rect x="{x + 22 * s}" y="{ground - 40 * s}" width="{26 * s}" height="{40 * s}" fill="{NEAR}"/>',
         f'<path d="M{x + 28 * s},{ground - 40 * s} L{x + 28 * s},{ground - 30 * s} Q{x + 35 * s},{ground - 38 * s} {x + 42 * s},{ground - 30 * s} L{x + 42 * s},{ground - 40 * s} Z" fill="{MID}"/>']
    for cx, r in ((x + 10 * s, 11 * s), (x + 60 * s, 9 * s)):
        p.append(f'<path d="M{cx - r},{ground - 26 * s} A{r},{r * 1.15} 0 0 1 {cx + r},{ground - 26 * s} Z" fill="{NEAR}"/>')
    mx = x + 86 * s
    p.append(f'<path d="M{mx - 4 * s},{ground} L{mx - 3 * s},{ground - 58 * s} L{mx + 3 * s},{ground - 58 * s} L{mx + 4 * s},{ground} Z" fill="{NEAR}"/>')
    p.append(f'<rect x="{mx - 5 * s}" y="{ground - 62 * s}" width="{10 * s}" height="{4 * s}" fill="{NEAR}"/>')
    return "".join(p)


def _scene(H: int, layer_h, props, label: str, cls: str, water_to: float | None = None,
           snow_line: float | None = None) -> str:
    step = 4
    n = W // step + 1
    parts = [f'<svg class="{cls}" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice" aria-hidden="true" focusable="false" xmlns="http://www.w3.org/2000/svg">',
             f'<circle cx="{W * .66:.0f}" cy="{H * .26:.0f}" r="{H * .11:.0f}" fill="{SUN}"/>']
    for layer, color in (("far", FAR), ("mid", MID), ("near", NEAR)):
        hs = [layer_h(layer, i * step) for i in range(n)]
        parts.append(f'<path d="{_path(hs, H, step)}" fill="{color}"/>')
        if layer == "far" and snow_line:
            snow = _snow(hs, H, step, snow_line)
            if snow:
                parts.append(f'<path d="{snow}" fill="{SNOW}"/>')
        if layer == "mid" and water_to:
            parts.append(f'<rect x="0" y="{H - 30}" width="{water_to}" height="30" fill="{WATER}"/>'
                         f'<path d="M0,{H - 30} L{water_to},{H - 30}" stroke="#FFFFFF" stroke-width="1"/>')
        if layer == "near":
            parts += [p(lambda x: H - layer_h("near", x)) for p in props]
    parts.append("</svg>")
    return "".join(parts)


def panorama(H: int = 240) -> str:
    seg = W / len(ORDER)
    props = [lambda g: _yurt(seg * .62, g(seg * .62), 1.0), lambda g: _yurt(seg * .8, g(seg * .8), .7),
             lambda g: _domes(seg * 2.32, g(seg * 2.4), .95)]
    return _scene(H, lambda layer, x: _blend(layer, x, W), props,
                  "Пейзаж региона: казахская степь, Каракумы, купола Узбекистана, Тянь-Шань и Памир",
                  "pano", water_to=seg * .34, snow_line=156)


NAMES = {"kz": "казахская степь и юрты", "tm": "барханы Каракумов", "uz": "купола и минарет медресе",
         "kg": "хребты Тянь-Шаня", "tj": "вершины Памира"}


def country_header(code: str, H: int = 180) -> str:
    props = {"kz": [lambda g: _yurt(760, g(760), 1.2), lambda g: _yurt(830, g(830), .8)],
             "uz": [lambda g: _domes(640, g(680), 1.15)]}.get(code, [])
    return _scene(H, lambda layer, x: height(code, layer, x) * H / 240 * 1.1, props,
                  f"Пейзаж: {NAMES[code]}", "chead",
                  water_to=260 if code == "kz" else None,
                  snow_line={"kg": 140, "tj": 146}.get(code))


def polygons(code: str | None, width: int, H: int, scale: float = 1.0):
    """Те же слои пейзажа как многоугольники — для картинок PNG (карточки соцсетей, инфографика).
    code=None — вся панорама региона."""
    step = 4
    n = width // step + 1
    out = []
    for layer, color in (("far", FAR), ("mid", MID), ("near", NEAR)):
        if code:
            hs = [height(code, layer, i * step * W / width) * scale for i in range(n)]
        else:
            hs = [_blend(layer, i * step * W / width, W) * scale for i in range(n)]
        out.append((color, [(0, H)] + [(i * step, H - h) for i, h in enumerate(hs)] + [((n - 1) * step, H)]))
        line = ({"kg": 140, "tj": 146}.get(code) if code else 156)
        if layer == "far" and line:
            line *= scale
            run = []
            for i, h in enumerate(hs + [0]):
                if h > line:
                    run.append((i * step, H - h))
                elif run:
                    if len(run) > 1:
                        out.append((SNOW, run + [(x, H - line + 4 * math.sin(x * .9)) for x, _ in reversed(run)]))
                    run = []
    return out
