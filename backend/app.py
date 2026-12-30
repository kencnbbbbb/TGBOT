"""Local demo only. Never expose this development server to the internet."""

import json, os, re, secrets, time, threading
from pathlib import Path
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from backend.shops import prepare
from backend.store import transaction, snapshot, mutate, buyer_id, Problem

ROOT = Path(__file__).resolve().parents[1]
PORT = 8780


class Server(ThreadingHTTPServer):
    def __init__(self, address, shops):
        super().__init__(address, Handler)
        self.shops = shops
        self.host = "127.0.0.1:" + str(self.server_port)
        self.sessions = {}
        self.lock = threading.Lock()

    def session(self, slug, token, role=None, change=False):
        with self.lock:
            now = time.monotonic()
            key = (slug, token)
            if change:
                self.sessions = {k: v for k, v in self.sessions.items() if v[1] > now}
                self.sessions.pop(key, None)
                if role:
                    self.sessions[(slug, role[0])] = (role[1], now + 28800)
                return
            value = self.sessions.get(key)
            if value and value[1] > now:
                return value[0]
            self.sessions.pop(key, None)
            return False


class Handler(BaseHTTPRequestHandler):
    def send(self, data, mime="application/json", code=200):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(code)
        for k, v in [
            ("Content-Type", mime),
            ("Content-Length", str(len(data))),
            ("Cache-Control", "no-store"),
            ("X-Frame-Options", "DENY"),
            ("X-Content-Type-Options", "nosniff"),
            ("Referrer-Policy", "no-referrer"),
        ]:
            self.send_header(k, v)
        for value in self.cookies:
            self.send_header("Set-Cookie", value)
        self.end_headers()
        self.wfile.write(data)

    def issue(self, key, value):
        self.cookies.append(
            f"drop_{self.slug}_{key}={value}; HttpOnly; SameSite=Strict; Path=/{self.slug}/; Max-Age={2592000 if value else 0}"
        )

    def read_payload(self):
        if (
            self.headers.get("Origin") != "http://" + self.server.host
            or self.headers.get_content_type() != "application/json"
        ):
            raise Problem("Недопустимый источник", 403)
        n = int(self.headers.get("Content-Length", "0"))
        if not 0 < n <= 16000:
            raise Problem("Неверный размер запроса")
        data = json.loads(self.rfile.read(n))
        if not isinstance(data, dict):
            raise Problem("Ожидается объект")
        return data

    def serve(self, post):
        self.cookies = []
        try:
            if self.headers.get("Host") != self.server.host:
                raise Problem("Недопустимый адрес", 403)
            path = self.path.split("?")[0]
            if not post and (path == "/" or path[1:] in self.server.shops):
                self.send_response(302)
                self.send_header("Location", "/archive/" if path == "/" else path + "/")
                self.end_headers()
                return
            self.slug, _, action = path[1:].partition("/")
            shop = self.server.shops.get(self.slug)
            if not shop:
                raise Problem("Нет магазина", 404)
            if not post and (
                action in ("", "index.html", "app.js", "style.css")
                or re.fullmatch(r"[0-5]\.jpg", action)
            ):
                file = ROOT / "frontend" / (action or "index.html")
                return self.send(
                    file.read_bytes(),
                    {
                        ".html": "text/html;charset=utf-8",
                        ".jpg": "image/jpeg",
                        ".js": "text/javascript",
                        ".css": "text/css",
                    }[file.suffix],
                )
            cookie = SimpleCookie(self.headers.get("Cookie", ""))

            def read(name):
                value = cookie.get("drop_" + self.slug + "_" + name)
                return value.value if value else ""

            buyer = read("buyer")
            admin = read("admin")
            role = self.server.session(self.slug, admin)
            if not post and action == "state":
                with transaction(shop.target) as db:
                    row = (
                        db.execute(
                            "SELECT id FROM buyers WHERE token=?", (buyer,)
                        ).fetchone()
                        if re.fullmatch("[a-zA-Z0-9_-]{43}", buyer)
                        else None
                    )
                    if row:
                        uid = row["id"]
                    else:
                        buyer = secrets.token_urlsafe(32)
                        uid = buyer_id(db, buyer)
                        self.issue("buyer", buyer)
                    result = snapshot(db, uid, role)
                    result.update(name=shop.name, accent=shop.accent)
            elif post and action in ("login", "logout", "edit", "change", "create"):
                data = self.read_payload()
                if action == "login":
                    key = str(data.get("key", "")).encode()
                    role = next(
                        (
                            r
                            for r, k in shop.keys.items()
                            if secrets.compare_digest(key, k.encode())
                        ),
                        None,
                    )
                    if not role:
                        raise Problem("Неверный код продавца", 403)
                    token = secrets.token_urlsafe(32)
                    self.server.session(self.slug, admin, (token, role), True)
                    self.issue("admin", token)
                    result = True
                elif action == "logout":
                    self.server.session(self.slug, admin, change=True)
                    self.issue("admin", "")
                    result = True
                else:
                    with transaction(shop.target) as db:
                        row = db.execute(
                            "SELECT id FROM buyers WHERE token=?", (buyer,)
                        ).fetchone()
                        if not row:
                            raise Problem("Обновите страницу", 401)
                        result = mutate(db, row["id"], role, action, data)
            else:
                raise Problem("Нет страницы", 404)
            self.send(result)
        except Problem as ex:
            self.send({"error": str(ex)}, code=ex.code)
        except (ValueError, TypeError, KeyError, RecursionError):
            self.send({"error": "Проверьте данные"}, code=400)
        except Exception as exc:
            self.log_error("Request failed: %s", type(exc).__name__)
            self.send({"error": "Сервис временно недоступен"}, code=503)

    def do_GET(self):
        self.serve(False)

    def do_POST(self):
        self.serve(True)


if __name__ == "__main__":
    with Server(("127.0.0.1", PORT), {}) as server:
        server.shops = prepare(ROOT, os.getenv("DROPSTORE_DATABASE_URL"))
        print(
            "DropStore http://" + server.host + "/archive/ и /noir/ — коды в .private/",
            flush=True,
        )
        server.serve_forever()
