"""Проверка чисел в любом тексте против проверенных данных (для агентов и фактчекера).

    python -m pipeline.check_text content/guides/ru/osago-tj.md [--country tj]

Выход 0 — все числа подтверждены; 1 — есть неподтверждённые (список печатается).
Числа из официальных правовых источников (лимиты, сроки) база фактов не содержит —
такие числа должны стоять рядом со ссылкой на документ; их фактчекер сверяет вручную.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import rank
from .write import enrich, grounding_check


def allowed_facts(country: str | None = None) -> dict:
    merged = {"market": [], "companies": [], "ranking": [], "derived": {}}
    for code, cr in rank.compute().items():
        if country and code != country:
            continue
        e = enrich(cr)
        merged["market"].append(e["market"])
        merged["companies"] += e["companies"]
        merged["ranking"] += e["ranking"]
        merged["derived"].update({f"{code}::{k}": v for k, v in e["derived"].items()})
    return merged


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--country")
    a = ap.parse_args()
    text = Path(a.file).read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[-1]
    bad = grounding_check(text, allowed_facts(a.country))
    if bad:
        print("Неподтверждённые числа (нет в проверенных данных):")
        for b in bad:
            print("  -", b)
        print("Если число из закона или документа регулятора — рядом должна быть ссылка на него.")
        return 1
    print("OK: все числа подтверждены данными.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
