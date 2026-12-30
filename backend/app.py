"""Single-process loopback demo. Build one app per configured registry."""

import asyncio, json, os, re, secrets, time
from pathlib import Path
from contextlib import asynccontextmanager, suppress
import uvicorn
from fastapi import FastAPI, Request, Response, Query
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from backend.auth import Access
from backend.shops import prepare
from backend.storage import atomic
from backend.store import Problem, transaction, snapshot, mutate, buyer_id, log, HELD

ROOT = Path(__file__).resolve().parents[1]
PORT = 8780


def expire_if_needed(target):
    with atomic(target, read=True) as db:
        due = db.execute(
            "SELECT id FROM orders WHERE status=? AND expires<=? LIMIT 1",
            (HELD, int(time.time())),
        ).fetchone()
    if due:
        with transaction(target):
            pass


def create_app(shops, host=f"127.0.0.1:{PORT}"):
    access = Access()

    async def sweep():
        while True:
            await asyncio.sleep(30)
            for shop in shops.values():
                try:
                    await run_in_threadpool(expire_if_needed, shop.target)
                except Exception as exc:
                    print("Expiry check failed", type(exc).__name__)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(sweep())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def shop_for(slug):
        if slug not in shops:
            raise Problem("Нет магазина", 404)
        return shops[slug]

    @app.exception_handler(Problem)
    async def error(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=exc.code)

    @app.middleware("http")
    async def guard(request, call_next):
        if request.headers.get("host") != host:
            return JSONResponse({"error": "Недопустимый адрес"}, 403)
        if request.method == "POST":
            if (
                request.headers.get("origin") != "http://" + host
                or request.headers.get("content-type", "").split(";")[0]
                != "application/json"
            ):
                return JSONResponse({"error": "Недопустимый источник"}, 403)
            length = request.headers.get("content-length", "")
            if (
                not length.isdecimal()
                or len(length) > 5
                or not 0 < int(length) <= 16000
                or "transfer-encoding" in request.headers
            ):
                return JSONResponse({"error": "Недопустимый размер запроса"}, 413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
            }
        )
        return response

    def identity(request, slug):
        buyer = request.cookies.get(f"drop_{slug}_buyer", "")
        admin = request.cookies.get(f"drop_{slug}_admin", "")
        return buyer, admin, access.identify(slug, admin, buyer)

    def issue(response, slug, name, value):
        response.set_cookie(
            f"drop_{slug}_{name}",
            value,
            httponly=True,
            samesite="strict",
            path=f"/{slug}/",
            max_age=(28800 if name == "admin" else 2592000) if value else 0,
        )

    @app.get("/")
    def index():
        return RedirectResponse("/archive/")

    @app.get("/{slug}/state")
    def state(
        slug: str,
        request: Request,
        response: Response,
        limit: int = Query(20, ge=1, le=50),
        offset: int = Query(0, ge=0, le=1000000),
        history: int = Query(0, ge=0, le=1000000),
        category: int = Query(0, ge=0, le=3),
        size: str = Query("", max_length=40),
        low: int = Query(0, ge=0, le=100000000),
        high: int = Query(100000000, ge=0, le=100000000),
        available: bool = False,
        sort: int = Query(0, ge=0, le=3),
        q: str = Query("", max_length=128),
        include: str = Query("", max_length=1500),
        kind: str = "all",
        page: str = "catalog",
    ):
        shop = shop_for(slug)
        if (
            kind not in ("ids", "all")
            or page not in ("catalog", "browse", "orders")
            or "\x00" in size + q
        ):
            raise Problem("Проверьте фильтры")
        if include and not re.fullmatch(r"[0-9]{1,9}(,[0-9]{1,9}){0,99}", include):
            raise Problem("Некорректные товары")
        selected = tuple(map(int, include.split(","))) if include else ()
        buyer, admin, role = identity(request, slug)

        def render(db, uid, role):
            result = snapshot(
                db,
                uid,
                role,
                limit=limit,
                offset=offset,
                history=history,
                category=category,
                size=size,
                low=low,
                high=high,
                available=available,
                sort=sort,
                q=q,
                include=selected,
                kind=kind,
                page=page,
            )
            result.update(name=shop.name, accent=shop.accent)
            return result

        if re.fullmatch("[a-zA-Z0-9_-]{43}", buyer):
            with atomic(shop.target, read=True) as db:
                row = db.execute(
                    "SELECT id FROM buyers WHERE token=?", (buyer,)
                ).fetchone()
                if (
                    row
                    and not db.execute(
                        "SELECT 1 FROM orders WHERE status=? AND expires<=? LIMIT 1",
                        (HELD, int(time.time())),
                    ).fetchone()
                ):
                    return render(db, row["id"], role)
            if row:
                with transaction(shop.target) as db:
                    return render(db, row["id"], role)
        access.limit((slug, request.client.host, "new"), 120, 60)
        buyer = secrets.token_urlsafe(32)
        with transaction(shop.target) as db:
            uid = buyer_id(db, buyer)
            issue(response, slug, "buyer", buyer)
            return render(db, uid, False)

    @app.get("/{slug}/audit")
    def audit(
        slug: str, request: Request, before: int = Query(2**63 - 1, gt=0, le=2**63 - 1)
    ):
        shop = shop_for(slug)
        if identity(request, slug)[2] != "owner":
            raise Problem("Только для владельца", 403)
        with atomic(shop.target, read=True) as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM audit WHERE id<? ORDER BY id DESC LIMIT 50",
                    (before,),
                )
            ]

    @app.post("/{slug}/{action}")
    async def write(slug: str, action: str, request: Request, response: Response):
        shop = shop_for(slug)
        if action not in ("create", "change", "edit", "login", "logout"):
            raise Problem("Нет страницы", 404)
        try:
            data = json.loads(await request.body())
            if not isinstance(data, dict):
                raise ValueError()
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError):
            raise Problem("Проверьте данные")
        buyer, admin, role = identity(request, slug)
        ip = request.client.host
        access.limit((slug, ip, "write"), 120, 60)

        def apply():
            with transaction(shop.target) as db:
                row = db.execute(
                    "SELECT id FROM buyers WHERE token=?", (buyer,)
                ).fetchone()
                if not row:
                    raise Problem("Обновите страницу", 401)
                uid = row["id"]
                if action == "login":
                    token, new_role = access.login(
                        slug, shop.keys, data.get("key"), admin, buyer, ip
                    )
                    issue(response, slug, "admin", token)
                    log(db, f"{new_role}:{uid}", "login")
                elif action == "logout":
                    access.logout(slug, admin)
                    issue(response, slug, "admin", "")
                    if role:
                        log(db, f"{role}:{uid}", "logout")
                else:
                    return mutate(db, uid, role, action, data, f"{role}:{uid}")
                return True

        return await run_in_threadpool(apply)

    @app.get("/{slug}/")
    @app.get("/{slug}/{asset}")
    def files(slug: str, asset: str = "index.html"):
        shop_for(slug)
        if asset not in ("index.html", "app.js", "style.css") and not re.fullmatch(
            r"[0-5]\.jpg", asset
        ):
            raise Problem("Нет страницы", 404)
        return FileResponse(ROOT / "frontend" / asset)

    return app


if __name__ == "__main__":
    import socket

    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", PORT))
        app = create_app(prepare(ROOT, os.getenv("DROPSTORE_DATABASE_URL")))
        uvicorn.Server(
            uvicorn.Config(
                app, proxy_headers=False, access_log=False, timeout_keep_alive=5
            )
        ).run(sockets=[sock])
