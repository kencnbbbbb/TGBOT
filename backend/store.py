"""One local shop. Every write and expiry check holds a single SQLite transaction."""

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
        db.execute(
            "UPDATE orders SET status=? WHERE status=? AND expires<=?",
            (CANCELLED, HELD, int(time.time())),
        )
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


def occupied(db):
    return {
        i: r["status"]
        for r in db.execute(
            "SELECT items,status FROM orders WHERE status IN (?,?)", (HELD, SOLD)
        )
        for i in json.loads(r["items"])
    }


def snapshot(db, uid, seller):
    seller = seller if seller in ("manager", "owner") else False
    query = "SELECT * FROM orders"
    rows = db.execute(
        query + ("" if seller else " WHERE buyer=?") + " ORDER BY id DESC",
        () if seller else (uid,),
    )
    orders = [dict(dict(row), items=json.loads(row["items"])) for row in rows]
    return dict(
        buyer=uid,
        seller=seller,
        orders=orders,
        busy=occupied(db),
        products=[dict(r) for r in db.execute("SELECT * FROM products ORDER BY id")],
    )


def mutate(db, uid, seller, action, data):
    if not isinstance(data, dict):
        raise Problem("Ожидается объект")
    now = int(time.time())
    if action == "create":
        items = data.get("items")
        if (
            not isinstance(items, list)
            or not 1 <= len(items) <= 10
            or any(type(i) != int for i in items)
            or len(set(items)) != len(items)
        ):
            raise Problem("Некорректная корзина")
        prices = {
            r["id"]: r["price"] for r in db.execute("SELECT id,price FROM products")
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
        if set(items) & occupied(db).keys():
            raise Problem("Товар уже занят", 409)
        total = sum(prices[i] for i in items)
        if type(data.get("total")) != int or data["total"] != total:
            raise Problem("Цена изменилась. Проверьте корзину", 409)
        cur = db.execute(
            "INSERT INTO orders(buyer,items,total,status,created) VALUES(?,?,?,?,?) RETURNING id",
            (uid, json.dumps(items), total, NEW, now),
        )
        return {"id": cur.fetchone()["id"]}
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
        if not db.execute(
            "UPDATE products SET description=?,price=? WHERE id=?",
            (text.strip(), price, oid),
        ).rowcount:
            raise Problem("Товар не найден", 404)
    elif action == "change":
        status = data.get("status")
        row = db.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone()
        if not row:
            raise Problem("Заявка не найдена", 404)
        if status not in {NEW: [HELD, CANCELLED], HELD: [SOLD, CANCELLED]}.get(
            row["status"], []
        ):
            raise Problem("Этот переход недоступен", 409)
        if status == HELD and set(json.loads(row["items"])) & occupied(db).keys():
            raise Problem("Товар уже занят", 409)
        db.execute(
            "UPDATE orders SET status=?,expires=? WHERE id=?",
            (status, now + 1800 if status == HELD else None, oid),
        )
    else:
        raise Problem("Нет такого действия", 404)
    return {"ok": True}
