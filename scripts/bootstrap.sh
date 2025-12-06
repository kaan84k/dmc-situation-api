#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN=${PYTHON_BIN:-python3}
VENV_DIR=${VENV_DIR:-.venv}

if [ ! -d "$VENV_DIR" ]; then
  echo "[bootstrap] Creating venv at $VENV_DIR"
  $PYTHON_BIN -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"

echo "[bootstrap] Upgrading pip"
pip install --upgrade pip

echo "[bootstrap] Installing requirements"
pip install -r requirements.txt

echo "[bootstrap] Setting default env vars (override as needed)"
export DATABASE_URL=${DATABASE_URL:-"sqlite:///dmc_reports.db"}
export SCRAPE_WEBHOOK_URL=${SCRAPE_WEBHOOK_URL:-""}

echo "[bootstrap] Done. To start API: uvicorn app.api_server:app --reload --port 8000"
