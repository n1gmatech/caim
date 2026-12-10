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
    r = subprocess.run(["node", *flags, "--test", "tests/admin_functions.test.mjs", "tests/admin_yaml.test.mjs"],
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
