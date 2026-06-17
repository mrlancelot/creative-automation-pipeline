#!/usr/bin/env bash
# Run backend (FastAPI :8000) + frontend (Vite :5173) together. Ctrl-C stops both.
set -e
cd "$(dirname "$0")"

[ -d backend/.venv ] || python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -q -r backend/requirements.txt
[ -d frontend/node_modules ] || (cd frontend && npm install)

trap 'kill 0' EXIT
(cd backend && PYTHONUTF8=1 PYTHONPATH=src uvicorn api:app --reload --port 8000) &
(cd frontend && npm run dev) &
wait
