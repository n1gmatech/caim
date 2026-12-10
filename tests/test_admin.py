"""Админка: страница и данные собираются, закрыты от поиска; функции проверяются node-тестами."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(not shutil.which("node"), reason="нет node")
def test_admin_node_tests():
    ver = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip().lstrip("v").split(".")
    major, minor = int(ver[0]), int(ver[1])
    if (major, minor) < (20, 10):
        pytest.skip("node старше 20.10")
    # функции Cloudflare написаны как ES-модули в .js; node до 22.7 распознаёт их только с этим флагом
    flags = ["--experimental-detect-module"] if (major, minor) < (22, 7) else []
    r = subprocess.run(["node", *flags, "--test", "tests/admin_functions.test.mjs", "tests/admin_yaml.test.mjs", "tests/stats.test.mjs"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]


def test_admin_build(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "site"))
    dist = ROOT / "dist"
    if not (dist / "admin" / "data.json").exists():
        subprocess.run([sys.executable, "site/build.py"], cwd=ROOT, check=True, capture_output=True)
    d = json.loads((dist / "admin" / "data.json").read_text(encoding="utf-8"))
    assert d["companies"] and "limits" in d and d["licenses"]["events"]
    html = (dist / "admin" / "index.html").read_text(encoding="utf-8")
    assert 'name="robots" content="noindex' in html
    assert "/admin/" not in (dist / "sitemap.xml").read_text(encoding="utf-8")
    assert "Disallow: /admin/" in (dist / "robots.txt").read_text(encoding="utf-8")


def test_english_cards_and_links():
    import sys
    sys.path.insert(0, str(ROOT / "site"))
    import build
    dist = ROOT / "dist"
    en = (dist / "en" / "companies" / "kz-halyk-life" / "index.html").read_text(encoding="utf-8")
    assert "Regulator figures" in en and 'lang="en"' in en
    ru = (dist / "ru" / "companies" / "kz-halyk-life" / "index.html").read_text(encoding="utf-8")
    assert 'hreflang="en" href="https://centralasiainsurance.org/en/companies/kz-halyk-life/"' in ru
    assert 'data-hit="site"' in ru
    assert build.translit("СК Халык") == "SK Khalyk"
    assert build.period_en("2026-Q3") == "9M 2026" and build.compact_en(276532.0, "million") == ("277", "bn")


def test_mentions_whole_words_and_country():
    import sys
    sys.path.insert(0, str(ROOT / "site"))
    from build import mentions
    art = lambda title, country=None: {"meta": {"title": title, **({"country": country} if country else {})}, "md": ""}
    assert mentions(art("S&P повысило рейтинг Nomad Insurance"), {"short_name": "Nomad Insurance", "country": "kz"})
    assert not mentions(art("S&P повысило рейтинг Nomad Insurance"), {"short_name": "Omad Sug'urta", "country": "uz"})
    assert not mentions(art("Рынок Кыргызстана вырос"), {"short_name": "СК Кыргызстан", "country": "kg"})
    assert mentions(art("Госфиннадзор приостановил лицензии НСК", "kg"), {"short_name": "НСК", "country": "kg"})
    assert not mentions(art("Госфиннадзор приостановил лицензии НСК", "kg"), {"short_name": "НСК", "country": "kz"})
