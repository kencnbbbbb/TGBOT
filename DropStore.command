#!/bin/zsh
cd "${0:A:h}" || exit 1
echo 'DropStore — http://127.0.0.1:8778/  •  Оставь окно открытым. Для остановки нажми Ctrl+C.'
if curl -fsS --max-time 2 http://127.0.0.1:8778/ | grep -q '<title>DropStore'; then
 open http://127.0.0.1:8778/
 exit
fi
(sleep 1; open http://127.0.0.1:8778/) &
exec /usr/bin/python3 backend/app.py
