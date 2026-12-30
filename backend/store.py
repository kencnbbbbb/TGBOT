"""Catalog and order rules shared by SQLite and PostgreSQL."""

import json
from backend.storage import atomic, migrate
import time
from contextlib import contextmanager

PRODUCTS = [
    ("Denim Classic", 2, "W32", 5900, "Джинсы из тёмного денима. Размер по талии W32."),
    (
        "Nike Red",
        1,
        "43",
        11900,
        "Красные кроссовки с белой подошвой и сетчатым верхом.",
    ),
    (
        "Gucci Marmont",
        3,
        "One size",
        34900,
        "Чёрная стёганая сумка с золотистой цепочкой.",
    ),
    (
        "Nike Wheat",
        1,
        "42",
        12900,
        "Кеды в карамельном оттенке с контрастными деталями.",
    ),
    ("Leather Biker", 2, "L", 15900, "Чёрная косуха с металлическими молниями."),
    ("Grey Hoodie", 2, "M", 4900, "Серое худи с капюшоном свободного кроя."),
]
NEW, HELD, CANCELLED, SOLD = "Новая", "Резерв", "Отменена", "Продано"


class Problem(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def initialize(path, source=None, products=None):
    migrate(path, enumerate(PRODUCTS) if products is None else products, source)


@contextmanager
def transaction(path):
    with atomic(path) as db:
        expire(db)
        db.execute("SAVEPOINT request_write")
        try:
            yield db
        except Problem as ex:
            db.execute("ROLLBACK TO SAVEPOINT request_write")
            failure = ex
        else:
            failure = None
    if failure:
        raise failure


def buyer_id(db, token):
    db.execute(
        "INSERT INTO buyers(token) VALUES(?) ON CONFLICT(token) DO NOTHING", (token,)
    )
    return db.execute("SELECT id FROM buyers WHERE token=?", (token,)).fetchone()["id"]


def log(db, actor, event, ref=None, details=""):
    db.execute(
        "INSERT INTO audit(created,actor,event,ref,details) VALUES(?,?,?,?,?)",
        (int(time.time()), actor, event, ref, details),
    )


def expire(db):
    now = int(time.time())
    for row in db.execute(
        "SELECT id FROM orders WHERE status=? AND expires<=?", (HELD, now)
    ).fetchall():
        db.execute("DELETE FROM stock WHERE oid=?", (row["id"],))
        db.execute(
            "UPDATE orders SET status=?,expires=NULL WHERE id=?", (CANCELLED, row["id"])
        )
        log(db, "system", "expired", row["id"])


def placeholders(items):
    return ",".join("?" for _ in items)


def taken(db, items):
    return db.execute(
        f"SELECT 1 FROM stock WHERE product IN ({placeholders(items)}) LIMIT 1",
        tuple(items),
    ).fetchone()


def snapshot(
    db,
    uid,
    seller,
    *,
    limit=20,
    offset=0,
    history=0,
    category=0,
    size="",
    low=0,
    high=100000000,
    available=False,
    sort=0,
    q="",
    include=(),
    kind="all",
    page="catalog",
):
    seller = seller if seller in ("manager", "owner") else False
    rows = []
    if page in ("orders", "catalog"):
        rows = db.execute(
            "SELECT * FROM orders "
            + ("" if seller else "WHERE buyer=? ")
            + "ORDER BY id DESC LIMIT 21 OFFSET ?",
            (history,) if seller else (uid, history),
        ).fetchall()
    orders = [dict(dict(row), items=json.loads(row["items"])) for row in rows[:20]]
    extra = set(include)
    for o in orders:
        extra.update(o["items"])
    clauses = ["p.price BETWEEN ? AND ?"]
    args = [low, high]
    if category:
        clauses.append("p.category=?")
        args.append(category)
    if size:
        clauses.append("p.size=?")
        args.append(size)
    if q:
        clauses.append("p.search_text LIKE ? ESCAPE '!'")
        args.append(
            "%"
            + q.strip()
            .casefold()
            .replace("!", "!!")
            .replace("%", "!%")
            .replace("_", "!_")
            + "%"
        )
    if available:
        clauses.append("NOT EXISTS(SELECT 1 FROM stock WHERE product=p.id)")
    if kind == "ids":
        if include:
            clauses.append(f"p.id IN ({placeholders(include)})")
            args.extend(include)
        else:
            clauses.append("1=0")
    where = " WHERE " + " AND ".join(clauses)
    count = db.execute("SELECT count(*) AS n FROM products p" + where, args).fetchone()[
        "n"
    ]
    ordering = ["p.id", "p.price,p.id", "p.price DESC,p.id DESC", "p.id DESC"][sort]
    select = """SELECT p.id,p.size,p.price,p.name,p.description,p.category,o.status FROM products p
             LEFT JOIN stock s ON s.product=p.id LEFT JOIN orders o ON o.id=s.oid"""
    products = [
        dict(r)
        for r in db.execute(
            select + where + " ORDER BY " + ordering + " LIMIT ? OFFSET ?",
            (*args, limit, offset),
        )
    ]
    extra.difference_update(x["id"] for x in products)
    linked = (
        [
            dict(r)
            for r in db.execute(
                select + f" WHERE p.id IN ({placeholders(extra)})", tuple(extra)
            )
        ]
        if extra
        else []
    )
    return dict(
        buyer=uid,
        seller=seller,
        orders=orders,
        moreOrders=len(rows) > 20,
        busy={r["id"]: r["status"] for r in products + linked if r["status"]},
        products=products,
        linked=linked,
        total=count,
        sizes=[
            r["size"]
            for r in db.execute("SELECT DISTINCT size FROM products ORDER BY size")
        ],
    )


def mutate(db, uid, seller, action, data, actor=None):
    if not isinstance(data, dict):
        raise Problem("Ожидается объект")
    now = int(time.time())
    if action == "create":
        items = data.get("items")
        if (
            not isinstance(items, list)
            or not 1 <= len(items) <= 10
            or any(type(i) != int or not 0 <= i < 2**31 for i in items)
            or len(set(items)) != len(items)
        ):
            raise Problem("Некорректная корзина")
        prices = {
            r["id"]: r["price"]
            for r in db.execute(
                f"SELECT id,price FROM products WHERE id IN ({placeholders(items)})",
                tuple(items),
            )
        }
        if not set(items) <= prices.keys():
            raise Problem("Товар не найден", 404)
        if db.execute(
            "SELECT 1 FROM orders WHERE buyer=? AND status=?", (uid, NEW)
        ).fetchone():
            raise Problem("Уже есть заявка на рассмотрении", 409)
        for seconds, limit in [(300, 1), (3600, 3), (86400, 5)]:
            if (
                db.execute(
                    "SELECT count(*) AS n FROM orders WHERE buyer=? AND created>?",
                    (uid, now - seconds),
                ).fetchone()["n"]
                >= limit
            ):
                raise Problem("Лимит заявок. Попробуйте позже", 429)
        if taken(db, items):
            raise Problem("Товар уже занят", 409)
        total = sum(prices[i] for i in items)
        if type(data.get("total")) != int or data["total"] != total:
            raise Problem("Цена изменилась. Проверьте корзину", 409)
        cur = db.execute(
            "INSERT INTO orders(buyer,items,total,status,created) VALUES(?,?,?,?,?) RETURNING id",
            (uid, json.dumps(items), total, NEW, now),
        )
        oid = cur.fetchone()["id"]
        log(db, "buyer:" + str(uid), "created", oid)
        return {"id": oid}
    if seller != "owner" and not (seller == "manager" and action == "change"):
        raise Problem("Только для продавца", 403)
    oid = data.get("id")
    if type(oid) != int or not 0 <= oid < 2**63:
        raise Problem("Некорректный номер")
    if action == "edit":
        text, price = data.get("description"), data.get("price")
        if (
            not isinstance(text, str)
            or len(text) > 1200
            or chr(0) in text
            or type(price) != int
            or not 1 <= price <= 100000000
        ):
            raise Problem("Проверьте цену и описание")
        old = db.execute(
            "SELECT name,price FROM products WHERE id=?", (oid,)
        ).fetchone()
        if not old:
            raise Problem("Товар не найден", 404)
        if not db.execute(
            "UPDATE products SET description=?,price=?,search_text=? WHERE id=?",
            (text.strip(), price, (old["name"] + " " + text.strip()).casefold(), oid),
        ).rowcount:
            raise Problem("Товар не найден", 404)
        log(db, actor or seller, "edited", oid, str(old["price"]) + " → " + str(price))
    elif action == "change":
        status = data.get("status")
        row = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise Problem("Заявка не найдена", 404)
        if status not in {NEW: [HELD, CANCELLED], HELD: [SOLD, CANCELLED]}.get(
            row["status"], []
        ):
            raise Problem("Этот переход недоступен", 409)
        if status == HELD and taken(db, json.loads(row["items"])):
            raise Problem("Товар уже занят", 409)
        if status == HELD:
            for i in json.loads(row["items"]):
                db.execute("INSERT INTO stock VALUES(?,?)", (i, oid))
        elif status == CANCELLED:
            db.execute("DELETE FROM stock WHERE oid=?", (oid,))
        log(db, actor or seller, "status", oid, status)
        db.execute(
            "UPDATE orders SET status=?,expires=? WHERE id=?",
            (status, now + 1800 if status == HELD else None, oid),
        )
    else:
        raise Problem("Нет такого действия", 404)
    return {"ok": True}
