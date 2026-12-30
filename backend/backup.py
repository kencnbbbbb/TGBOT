"""Portable per-store snapshots. Restore only into empty destinations."""

import argparse, hashlib, json, os
from pathlib import Path
from backend.storage import atomic, Postgres, migrate

TABLES = {
    "products": "id",
    "buyers": "id",
    "orders": "id",
    "stock": "product",
    "audit": "id",
}


def dump(target):
    if not isinstance(target, Postgres) and not Path(target).is_file():
        raise FileNotFoundError(target)
    with atomic(target, read=True) as db:
        return {
            name: [dict(r) for r in db.execute(f"SELECT * FROM {name} ORDER BY {pk}")]
            for name, pk in TABLES.items()
        }


def encoded(rows):
    return json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()


def save(target, file):
    payload = encoded(dump(target))
    with open(file, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(hashlib.sha256(payload).hexdigest().encode() + b"\n" + payload)
        f.flush()
        os.fsync(f.fileno())


def restore(file, target):
    digest, payload = Path(file).read_bytes().split(b"\n", 1)
    if digest != hashlib.sha256(payload).hexdigest().encode():
        raise ValueError("Backup checksum mismatch")
    rows = json.loads(payload)
    if set(rows) != set(TABLES):
        raise ValueError("Unsupported snapshot")
    if not isinstance(target, Postgres):
        fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    else:
        import psycopg

        with psycopg.connect(target.url) as conn:
            if conn.execute(
                "SELECT 1 FROM pg_namespace WHERE nspname=%s", (target.schema,)
            ).fetchone():
                raise FileExistsError(target.schema)
    migrate(target, [])
    with atomic(target) as db:
        for name, pk in TABLES.items():
            columns = [
                c[0] for c in db.execute(f"SELECT * FROM {name} LIMIT 0").description
            ]
            for row in rows[name]:
                if set(row) != set(columns):
                    raise ValueError("Snapshot schema mismatch")
                db.execute(
                    f"INSERT INTO {name} VALUES("
                    + ",".join("?" for _ in columns)
                    + ")",
                    tuple(row[c] for c in columns),
                )
            if db.pg and name in ("orders", "buyers", "audit"):
                db.execute(
                    f"SELECT setval(pg_get_serial_sequence('{name}','id'),COALESCE(max(id),0)+1,false) FROM {name}"
                )
        if not db.pg and db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("SQLite integrity check failed")
    if dump(target) != rows:
        raise ValueError("Restored data mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["save", "restore"])
    parser.add_argument("database", help="SQLite path or drop_ schema with --postgres")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--postgres", action="store_true")
    args = parser.parse_args()
    target = (
        Postgres(os.environ["DROPSTORE_DATABASE_URL"], args.database)
        if args.postgres
        else Path(args.database)
    )
    if args.action == "save":
        save(target, args.snapshot)
    else:
        restore(args.snapshot, target)
    print("OK")
