#!/bin/zsh
set -e
cd "${0:A:h}"
url=http://127.0.0.1:8780/archive/
if curl -fs --max-time 2 "$url" | grep -q '<title>DropStore'; then
 open "$url"
 exit
fi
if [[ ! -x .venv/bin/python ]]; then /usr/bin/python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import fastapi,uvicorn,psycopg' 2>/dev/null; then
 .venv/bin/python -m pip install -r requirements.txt
fi
echo 'Оставь окно открытым. Для остановки нажми Ctrl+C.'
(for i in {1..30}; do if curl -fs --max-time 2 "$url" >/dev/null; then open "$url"; break; fi; sleep 1; done) &
exec .venv/bin/python -m backend.app
