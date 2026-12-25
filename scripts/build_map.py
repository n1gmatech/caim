"""Генерирует site/static/map-ca.json — SVG-контуры стран Центральной Азии и соседей.

Источник границ: Natural Earth 1:50m Admin 0 Countries (public domain), https://www.naturalearthdata.com/
Проекция: равновеликая коническая Альберса (параллели 38° и 50°, центр 64° в.д.).
Запуск: python scripts/build_map.py path/to/ne_50m_admin_0_countries.geojson
"""
import json
import math
import sys
from pathlib import Path

CA = {"KAZ": "kz", "UZB": "uz", "KGZ": "kg", "TJK": "tj", "TKM": "tm"}
NEIGHBOURS = {"RUS", "CHN", "AFG", "IRN", "MNG", "AZE", "PAK", "IND"}
LON0, LAT0, P1, P2 = 64.0, 44.0, 38.0, 50.0
W = 1000


def albers(lon, lat):
    r = math.radians
    n = (math.sin(r(P1)) + math.sin(r(P2))) / 2
    c = math.cos(r(P1)) ** 2 + 2 * n * math.sin(r(P1))
    rho0 = math.sqrt(c - 2 * n * math.sin(r(LAT0))) / n
    rho = math.sqrt(c - 2 * n * math.sin(r(lat))) / n
    th = n * r(lon - LON0)
    return rho * math.sin(th), -(rho0 - rho * math.cos(th))


def dp(pts, eps):
    """Упрощение Дугласа — Пекера."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-12
    dmax, idx = 0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / L
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return dp(pts[:idx + 1], eps)[:-1] + dp(pts[idx:], eps)
    return [pts[0], pts[-1]]


def clip(poly, xmin, ymin, xmax, ymax):
    """Сазерленд — Ходжмен: обрезка многоугольника по прямоугольнику."""
    def edge(pts, inside, inter):
        out = []
        for i, p in enumerate(pts):
            q = pts[i - 1]
            if inside(p):
                if not inside(q):
                    out.append(inter(q, p))
                out.append(p)
            elif inside(q):
                out.append(inter(q, p))
        return out

    def ix(x0):
        return lambda a, b: (x0, a[1] + (b[1] - a[1]) * (x0 - a[0]) / (b[0] - a[0]))

    def iy(y0):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y0 - a[1]) / (b[1] - a[1]), y0)

    for inside, inter in ((lambda p: p[0] >= xmin, ix(xmin)), (lambda p: p[0] <= xmax, ix(xmax)),
                          (lambda p: p[1] >= ymin, iy(ymin)), (lambda p: p[1] <= ymax, iy(ymax))):
        poly = edge(poly, inside, inter)
        if not poly:
            break
    return poly


def main(src):
    gj = json.loads(Path(src).read_text(encoding="utf-8"))
    feats = {}
    for f in gj["features"]:
        a3 = f["properties"].get("ADM0_A3") or f["properties"].get("ISO_A3")
        if a3 in CA or a3 in NEIGHBOURS:
            g = f["geometry"]
            polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
            feats[a3] = [[albers(lon, lat) for lon, lat in ring] for poly in polys for ring in poly[:1]]
    # рамка по пяти странам с полями
    xs = [x for a3 in CA for ring in feats[a3] for x, _ in ring]
    ys = [y for a3 in CA for ring in feats[a3] for _, y in ring]
    pad = 0.04 * (max(xs) - min(xs))
    xmin, xmax, ymin, ymax = min(xs) - pad, max(xs) + pad, min(ys) - pad, max(ys) + pad
    s = W / (xmax - xmin)
    H = round((ymax - ymin) * s)

    def to_px(p):
        return round((p[0] - xmin) * s, 1), round((p[1] - ymin) * s, 1)

    out = {"w": W, "h": H, "countries": {}, "context": [], "labels": {},
           "source": "Natural Earth 1:50m Admin 0 Countries (public domain)"}
    for a3, rings in feats.items():
        d = []
        for ring in rings:
            r = clip(ring, xmin, ymin, xmax, ymax)
            if len(r) < 3:
                continue
            pts = [to_px(p) for p in r]
            if pts[0] == pts[-1]:
                pts = pts[:-1]
            # замкнутое кольцо упрощаем двумя половинами: от первой точки до самой дальней и обратно
            far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
            px = dp(pts[:far + 1], 0.9)[:-1] + dp(pts[far:] + [pts[0]], 0.9)[:-1]
            if len(px) < 3:
                continue
            area = 0.5 * abs(sum(px[i - 1][0] * px[i][1] - px[i][0] * px[i - 1][1] for i in range(len(px))))
            if area < 6:
                continue
            d.append("M" + "L".join(f"{x:g},{y:g}" for x, y in px) + "Z")
        if not d:
            continue
        if a3 in CA:
            out["countries"][CA[a3]] = "".join(d)
        else:
            out["context"].append("".join(d))
    # подписи — визуальные центры (вручную, в долготе/широте, чтобы не попасть в анклавы)
    for code, (lon, lat) in {"kz": (67.5, 48.3), "uz": (63.6, 41.6), "kg": (74.6, 41.5),
                             "tj": (70.9, 38.7), "tm": (59.2, 39.3)}.items():
        out["labels"][code] = to_px(albers(lon, lat))
    Path("site/static/map-ca.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(W, H, {k: len(v) for k, v in out["countries"].items()}, len(out["context"]))


if __name__ == "__main__":
    main(sys.argv[1])
