"""После деплоя: находит материалы, добавленные последним коммитом, отправляет их в IndexNow и Telegram."""
from __future__ import annotations

import re
import subprocess

from .common import ROOT, site_config
from .publish import indexnow, telegram


def changed_files() -> list[str]:
    out = subprocess.run(["git", "diff", "--name-only", "--diff-filter=A", "HEAD~1", "HEAD"],
                         cwd=ROOT, capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if l.startswith("content/")]


def main() -> None:
    base = site_config()["base_url"].rstrip("/")
    urls = []
    for f in changed_files():
        m = re.match(r"content/(\w+)/(\w+)/(.+)\.md$", f)
        if not m:
            continue
        kind, lang, slug = m.groups()
        url = f"{base}/{lang}/{kind}/{slug}/"
        urls.append(url)
        text = (ROOT / f).read_text(encoding="utf-8")
        title = re.search(r'^title:\s*"?(.*?)"?$', text, re.M)
        telegram(title.group(1) if title else slug, url)
    urls += [f"{base}/", f"{base}/sitemap.xml"]
    indexnow(urls)
    print("announced", len(urls))


if __name__ == "__main__":
    main()
