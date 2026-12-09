"""Каталог: компании из отчётов регулятора сопоставляются с реестром, а не дублируются."""
import glob
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "site"))
import build  # noqa: E402

REG = yaml.safe_load((ROOT / "content" / "companies" / "registry.yaml").read_text(encoding="utf-8"))["companies"]


def test_kg_report_names_match_registry():
    """Кыргызстан: «Бакай Иншуренс» и «Джубили…» в отчёте — это записи реестра, а не новые компании."""
    regs = [c for c in REG if c["country"] == "kg"]
    for f in glob.glob(str(ROOT / "data" / "facts" / "kg" / "*.json")):
        rows = json.loads(Path(f).read_text(encoding="utf-8"))["companies"]
        m = build.match_rows(regs, rows)
        got = {x["id"]: rid for rid, x in m.items()}
        for xid, rid in (("bakay-inshurens", "kg-bakai-strakhovanie"),
                         ("dzhubili-kyrgyzstan-inshurens-kompani", "kg-jubilee-kyrgyzstan")):
            if any(r["id"] == xid for r in rows):
                assert got.get(xid) == rid, (f, xid, got.get(xid))
