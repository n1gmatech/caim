import re

from .common import CONTENT


def existing_titles() -> list[str]:
    out = []
    for p in (CONTENT / "guides").rglob("*.md"):
        m = re.search(r'^title:\s*"?(.*?)"?$', p.read_text(encoding="utf-8"), re.M)
        if m:
            out.append(m.group(1))
    return out
