#!/usr/bin/env bash
# Run the test suite (Linux / WSL). The venv lives outside the repo for speed on /mnt.
set -e
export PATH="$HOME/.local/bin:$PATH"
cd "$(dirname "$0")"
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.venvs/ha-dahua-vto}"
uv sync -q
exec uv run --no-sync pytest -q "$@"
