#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

# Load .env if present, without clobbering an explicit inline OPENROUTER_API_KEY
INLINE_OPENROUTER_KEY="${OPENROUTER_API_KEY:-}"
if [[ -f "$ROOT_DIR/.env" ]]; then
  set -a
  # shellcheck disable=SC1091
  source "$ROOT_DIR/.env"
  set +a
fi
if [[ -n "$INLINE_OPENROUTER_KEY" ]]; then
  export OPENROUTER_API_KEY="$INLINE_OPENROUTER_KEY"
fi

if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  echo "Error: OPENROUTER_API_KEY is not set."
  echo "Set it in .env (see .env.example) or run:"
  echo "  OPENROUTER_API_KEY=your_key ./run.sh"
  exit 1
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is required to run the Python 3.12 backend."
  echo "Install it via: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "Error: 'npm' (Node.js >= 20) is required to build the frontend."
  exit 1
fi

echo "==> Syncing Python backend dependencies..."
(cd "$BACKEND_DIR" && uv sync --quiet)

# Install Playwright Chromium only if not cached yet
if [[ "${SKIP_PLAYWRIGHT_INSTALL:-0}" != "1" ]]; then
  if ! (cd "$BACKEND_DIR" && uv run python -c "from playwright.sync_api import sync_playwright; p = sync_playwright().start(); b = p.chromium.launch(); b.close(); p.stop()" >/dev/null 2>&1); then
    echo "==> Installing Playwright Chromium (first run only)..."
    (cd "$BACKEND_DIR" && uv run playwright install chromium)
  fi
fi

echo "==> Building frontend..."
if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  (cd "$FRONTEND_DIR" && npm install --no-audit --no-fund)
fi
(cd "$FRONTEND_DIR" && npm run build)

PORT="${PORT:-8000}"
HOST="${HOST:-127.0.0.1}"

echo ""
echo "==> TextYess AI Email Agent ready at http://${HOST}:${PORT}"
echo ""
cd "$BACKEND_DIR"
exec uv run uvicorn app.main:app --host "$HOST" --port "$PORT"
