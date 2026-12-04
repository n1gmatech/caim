#!/usr/bin/env bash
# Устанавливает только нужные CAIM навыки из coreyhaines31/marketingskills (MIT)
# в .claude/skills/ репозитория — их видят все агенты Claude Code, работающие из этой папки.
set -euo pipefail
cd "$(dirname "$0")/.."

SKILLS=(
  product-marketing content-strategy competitor-profiling marketing-plan marketing-council
  copy-editing copywriting schema seo-audit site-architecture programmatic-seo analytics
  free-tools ai-seo public-relations link-building social marketing-loops launch image
)

ARGS=()
for s in "${SKILLS[@]}"; do ARGS+=(--skill "$s"); done

npx -y skills add coreyhaines31/marketingskills -a claude-code "${ARGS[@]}"

# Контекст CAIM уже лежит в .agents/product-marketing.md — навыки читают его первым.
test -f .agents/product-marketing.md && echo "OK: контекст CAIM найден"
echo "Установлено навыков: ${#SKILLS[@]}. Проверьте папку .claude/skills/"
