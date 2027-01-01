#!/usr/bin/env bash
# Everything CI runs, in the same order.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

base=()
if git rev-parse -q --verify origin/main >/dev/null; then base=(--base origin/main); fi

uv run python -m guards.content "${base[@]+"${base[@]}"}"
scripts/scan-secrets.sh
uv run python -m guards.licenses
uv run python -m guards.ledger
uv run ruff check .
uv run ruff format --check .
uv run mypy
npm run lint --prefix web
npm run check --prefix web
npm run build --prefix web
uv run pytest
