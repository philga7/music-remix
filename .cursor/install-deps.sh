#!/usr/bin/env bash
# Installs Python and web packages and nothing else: no model weights, no audio. Safe to rerun.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if ! command -v uv >/dev/null 2>&1; then
	curl -fsSL https://astral.sh/uv/0.11.32/install.sh | sh
	export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --locked
npm ci --prefix web
