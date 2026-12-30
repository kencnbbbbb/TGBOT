import os
import secrets
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from backend.app import Server, prepare


class ApiTest(unittest.TestCase):
    def make_shops(self, root):
        return prepare(root)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.shops = self.make_shops(Path(tmp.name))
        self.server = Server(("127.0.0.1", 0), self.shops)
        threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        ).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.sessions = {}

    def call(self, user, path, data=None, status=200, shop="archive", origin=None):
        host = self.server.host
        cookies = self.sessions.setdefault(user, {})
        headers = {
            "Origin": origin or "http://" + host,
            "Content-Type": "application/json",
            "Cookie": "; ".join(cookies.values()),
        }
        conn = http.client.HTTPConnection(host, timeout=4)
        conn.request(
            "POST" if data is not None else "GET",
            "/" + shop + "/" + path,
            json.dumps(data) if data is not None else None,
            headers,
        )
        res = conn.getresponse()
        for key, value in res.getheaders():
            if key.lower() == "set-cookie":
                cookies[value.split("=")[0]] = value.split(";")[0]
        body = res.read()
        conn.close()
        self.assertEqual(res.status, status, body[:120])
        return json.loads(body)

    def test_order_and_permissions(self):
        call = self.call
        call("a", "state")
        order = call("a", "create", dict(items=[0], total=5900))
        self.assertFalse(call("b", "state")["orders"])
        patch_order = dict(id=order["id"], status="Резерв")
        call("b", "change", patch_order, 403)
        call("b", "login", dict(key="invalid"), 403)
        call("b", "login", dict(key=self.shops["archive"].keys["owner"]))
        call("b", "change", patch_order)
        self.assertEqual(call("a", "state")["busy"]["0"], "Резерв")
        call("b", "change", dict(id=order["id"], status="Продано"))
        self.assertEqual(call("a", "state")["busy"]["0"], "Продано")
        call("b", "logout", {"exit": True})
        self.assertFalse(call("b", "state")["seller"])

    def test_shops(self):
        c = self.call
        key = self.shops["archive"].keys["owner"]
        c("s", "state")
        c("s", "login", dict(key=key))
        c("s", "edit", dict(id=1, price=50, description="тест"))
        c("s", "create", dict(items=[1], total=50))
        state = c("s", "state", shop="noir")
        self.assertFalse(state["seller"])
        self.assertFalse(state["orders"])
        self.assertEqual(state["products"][0]["price"], 11900)
        c("s", "login", dict(key=key), 403, "noir")
        self.sessions["s"]["drop_noir_admin"] = self.sessions["s"][
            "drop_archive_admin"
        ].replace("archive", "noir", 1)
        c("s", "edit", dict(id=1, price=50, description="тест"), 403, "noir")
        c("s", "login", dict(key=self.shops["noir"].keys["manager"]), shop="noir")
        c("s", "edit", dict(id=1, price=50, description="тест"), 403, "noir")
        c("s", "change", dict(id=1, status="Резерв"), 404, "noir")
        c("s", "create", dict(items=[0], total=5900), 404, "noir")
        self.assertEqual(c("s", "state")["orders"][0]["status"], "Новая")

    def test_invalid(self):
        self.call("a", "state", status=404, shop="unknown")
        self.call("a", "create", {}, 403, origin="http://example.org")
        self.call("a", "login", [], 400)
        self.call("a", "create", dict(items=[0], total=5900), 401)

    def test_manager_can_reserve(self):
        c = self.call
        c("s", "state")
        c("s", "login", dict(key=self.shops["archive"].keys["manager"]))
        c("a", "state")
        order = c("a", "create", dict(items=[0], total=5900))
        c("s", "change", dict(id=order["id"], status="Резерв"))
        self.assertEqual(c("a", "state")["busy"]["0"], "Резерв")
        c("s", "edit", dict(id=0, price=100, description="тест"), 403)


@unittest.skipUnless(
    os.getenv("TEST_DATABASE_URL"), "Set TEST_DATABASE_URL to run PostgreSQL HTTP tests"
)
class PostgresApiTest(ApiTest):
    def make_shops(self, root):
        from unittest.mock import patch
        from backend.storage import Postgres
        from psycopg import connect, sql

        def isolated(url, schema):
            target = Postgres(url, "drop_test_" + secrets.token_hex(8))

            def cleanup():
                with connect(url) as db:
                    db.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                            sql.Identifier(target.schema)
                        )
                    )

            self.addCleanup(cleanup)
            return target

        with patch("backend.shops.Postgres", side_effect=isolated):
            return prepare(root, os.environ["TEST_DATABASE_URL"])
