import tempfile, unittest, sqlite3
from pathlib import Path
from backend.store import *


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite"
        initialize(self.path)
        with transaction(self.path) as db:
            self.a = buyer_id(db, "a")
            self.b = buyer_id(db, "b")

    def run_action(self, action, uid=1, seller=False, **data):
        with transaction(self.path) as db:
            return mutate(db, uid, seller, action, data)

    def create(self, uid=1):
        return self.run_action("create", uid, items=[0], total=5900)["id"]

    def change(self, oid, status):
        self.run_action("change", seller="owner", id=oid, status=status)

    def test_isolation(self):
        self.create()
        with transaction(self.path) as db:
            self.assertFalse(snapshot(db, self.b, False)["orders"])
        for action in ["edit", "change"]:
            with self.assertRaises(Problem) as e:
                self.run_action(action, id=1)
            self.assertEqual(e.exception.code, 403)

    def test_reject(self):
        for items in [[0, 0], [True], [99], [], [0]]:
            with self.assertRaises(Problem):
                self.run_action("create", items=items, total=1)

    def test_limit(self):
        oid = self.create()
        with self.assertRaises(Problem):
            self.create()
        self.change(oid, CANCELLED)
        with self.assertRaises(Problem) as e:
            self.create()
        self.assertEqual(e.exception.code, 429)

    def test_conflict(self):
        a, b = self.create(), self.create(2)
        self.change(a, HELD)
        with self.assertRaises(Problem):
            self.change(b, HELD)
        self.change(a, SOLD)
        with self.assertRaises(Problem):
            self.change(b, HELD)

    def test_expiry(self):
        self.change(self.create(), HELD)
        with transaction(self.path) as db:
            db.execute("UPDATE orders SET expires=1")
        self.create(2)

    def test_price(self):
        self.create()
        self.run_action("edit", seller="owner", id=0, price=300, description="тест")
        with transaction(self.path) as db:
            state = snapshot(db, 1, "owner")
            self.assertEqual(state["orders"][0]["total"], 5900)
            self.assertEqual(state["products"][0]["price"], 300)

    def test_unknown_role(self):
        self.create()
        with transaction(self.path) as db:
            self.assertFalse(snapshot(db, self.b, "other")["orders"])
        with self.assertRaises(Problem):
            self.run_action("edit", seller="other", id=0, description="", price=1)

    def test_expiry_survives_rejected_change(self):
        from backend.storage import atomic

        oid = self.create()
        self.change(oid, HELD)
        with transaction(self.path) as db:
            db.execute("UPDATE orders SET expires=1")
        with self.assertRaises(Problem):
            self.change(oid, SOLD)
        with atomic(self.path) as db:
            self.assertEqual(
                db.execute("SELECT status FROM orders").fetchone()["status"], CANCELLED
            )
