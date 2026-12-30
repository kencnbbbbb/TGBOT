import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from backend.storage import Postgres
from test_store import StoreTest
from backend.store import (
    initialize,
    transaction,
    mutate,
    Problem,
    snapshot,
    buyer_id,
    HELD,
)
import unittest
from pathlib import Path
import tempfile


class Integrity:
    def test_race(self):
        ids = [self.create(self.a), self.create(self.b)]

        def reserve(i):
            try:
                self.change(i, HELD)
                return True
            except Problem as ex:
                self.assertEqual(ex.code, 409)
                return False

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(reserve, ids)), 1)

    def test_manager(self):
        with self.assertRaises(Problem):
            self.run_action(
                "edit", seller="manager", id=0, description="test", price=20
            )

    def test_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "old.sqlite"
            initialize(src)
            with transaction(src) as db:
                uid = buyer_id(db, "seed")
                mutate(db, uid, False, "create", dict(items=[0], total=5900))
            dest = self.another(tmp)
            initialize(dest, src)
            initialize(dest, src)
            with transaction(dest) as db:
                uid = buyer_id(db, "second")
                self.assertGreater(uid, 1)
                self.assertEqual(len(snapshot(db, uid, "owner")["orders"]), 1)
                self.assertFalse(snapshot(db, uid, False)["orders"])
                self.assertGreater(
                    mutate(db, uid, False, "create", dict(items=[0], total=5900))["id"],
                    1,
                )
            with transaction(self.path) as db:
                self.assertEqual(snapshot(db, self.a, "owner")["orders"], [])

    def test_backup(self):
        from backend.backup import save, restore, dump

        self.change(self.create(), HELD)
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "copy.dsbackup"
            save(self.path, file)
            dest = self.another(tmp)
            restore(file, dest)
            self.assertEqual(dump(dest), dump(self.path))
            with self.assertRaises(FileExistsError):
                restore(file, dest)
            with transaction(dest) as db:
                self.assertGreater(buyer_id(db, "next"), self.b)
            file.write_bytes(file.read_bytes() + b"x")
            with self.assertRaises(ValueError):
                restore(file, self.path)


class SQLiteIntegrity(Integrity, unittest.TestCase):
    setUp = StoreTest.setUp
    change = StoreTest.change
    run_action = StoreTest.run_action
    create = StoreTest.create

    def another(self, tmp):
        return Path(tmp) / "new.sqlite"


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL suite"
)
class PostgreSQL(Integrity, StoreTest):
    def another(self, tmp=None):
        target = Postgres(
            os.environ["TEST_DATABASE_URL"], "drop_test_" + secrets.token_hex(8)
        )
        self.addCleanup(self.remove, target)
        return target

    def remove(self, target):
        import psycopg
        from psycopg import sql

        with psycopg.connect(target.url) as db:
            db.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(target.schema)
                )
            )

    def setUp(self):
        self.path = self.another()
        initialize(self.path)
        with transaction(self.path) as db:
            self.a = buyer_id(db, "a")
            self.b = buyer_id(db, "b")


del StoreTest
