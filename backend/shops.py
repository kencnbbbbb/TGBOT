"""Resolve only known store names. No client-controlled file or schema names."""

from dataclasses import dataclass
from pathlib import Path
import secrets
from backend.storage import Postgres
from backend.store import PRODUCTS, initialize


@dataclass
class Shop:
    target: object
    keys: dict
    name: str
    accent: str


def prepare(root, url=None):
    private = root / ".private"
    private.mkdir(mode=0o700, exist_ok=True)
    shops = {}
    for slug, name, accent in [
        ("archive", "Archive", "#ededed"),
        ("noir", "Noir", "#fa513e"),
    ]:
        local = root / f"shop-{slug}.sqlite"
        target = Postgres(url, "drop_" + slug) if url else local
        source = (
            local
            if url and local.exists()
            else (root / "shop.sqlite" if slug == "archive" else None)
        )
        selection = range(len(PRODUCTS)) if slug == "archive" else [1, 3]
        initialize(target, source, [(i, PRODUCTS[i]) for i in selection])
        keys = {role: secrets.token_urlsafe(24) for role in ("owner", "manager")}
        for role, key in keys.items():
            dest = private / f"{slug}-{role}.txt"
            dest.touch(mode=0o600)
            dest.write_text(key)
        shops[slug] = Shop(target, keys, name, accent)
    return shops
