#!/bin/zsh
cd "${0:A:h}" || exit 1
echo 'DropStore — http://127.0.0.1:8780/archive/  •  Оставь окно открытым. Для остановки нажми Ctrl+C.'
if curl -fsS --max-time 2 http://127.0.0.1:8780/archive/ | grep -q '<title>DropStore'; then
 open http://127.0.0.1:8780/archive/
 exit
fi
(sleep 1; open http://127.0.0.1:8780/archive/) &
if [[ -x .venv/bin/python ]]; then exec .venv/bin/python -m backend.app; fi
exec /usr/bin/python3 -m backend.app
