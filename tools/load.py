"""Reproducible loopback load smoke test. Never targets an existing shop."""

import asyncio, socket, threading, tempfile, time, statistics
from pathlib import Path
import httpx, uvicorn
from backend.app import create_app, prepare
from backend.storage import atomic


async def run(host):
    async with httpx.AsyncClient(
        base_url="http://" + host, trust_env=False, timeout=10
    ) as client:
        for slug in ["archive", "noir"]:
            (await client.get("/" + slug + "/state")).raise_for_status()
        samples = []

        async def browse(i):
            for j in range(25):
                slug = "archive" if i % 2 else "noir"
                started = time.perf_counter()
                response = await client.get(
                    f"/{slug}/state",
                    params=dict(
                        page="browse",
                        limit=20,
                        offset=j * 20 if i % 2 else 0,
                        sort=j % 3,
                    ),
                )
                response.raise_for_status()
                result = response.json()
                assert len(result["products"]) == (20 if i % 2 else 2)
                samples.append(1000 * (time.perf_counter() - started))

        start = time.perf_counter()
        await asyncio.gather(*(browse(i) for i in range(16)))
        print(
            "GET",
            len(samples),
            "rps",
            round(len(samples) / (time.perf_counter() - start), 1),
            "median_ms",
            round(statistics.median(samples), 1),
            "p95_ms",
            round(sorted(samples)[379], 1),
        )

    async def client_order(i):
        async with httpx.AsyncClient(
            base_url="http://" + host,
            trust_env=False,
            headers={"Origin": "http://" + host},
        ) as c:
            (await c.get("/archive/state")).raise_for_status()
            post = await c.post("/archive/create", json={"items": [1], "total": 11900})
            post.raise_for_status()
            return post.json()["id"]

    ids = await asyncio.gather(*(client_order(i) for i in range(16)))
    assert len(set(ids)) == 16
    return ids


async def race(host, key, ids):
    async with httpx.AsyncClient(
        base_url="http://" + host, trust_env=False, headers={"Origin": "http://" + host}
    ) as c:
        await c.get("/archive/state")
        (await c.post("/archive/login", json={"key": key})).raise_for_status()
        responses = await asyncio.gather(
            *(
                c.post("/archive/change", json={"id": i, "status": "Резерв"})
                for i in ids
            )
        )
        codes = [r.status_code for r in responses]
        assert codes.count(200) == 1 and codes.count(409) == 15, codes
        print("reservations: 1 accepted, 15 conflicts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        shops = prepare(Path(tmp))
        with atomic(shops["archive"].target) as db:
            db.db.executemany(
                "INSERT INTO products VALUES(?,?,?,?,?,?,?)",
                ((i, "Demo", 1, "43", i, "", "demo") for i in range(6, 10000)),
            )
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(shops, host), log_level="error", proxy_headers=False
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            ids = asyncio.run(run(host))
            asyncio.run(race(host, shops["archive"].keys["owner"], ids))
        finally:
            server.should_exit = True
            thread.join(10)
