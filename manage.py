"""Tiny management CLI.

Usage::

    python manage.py initdb     # create tables
    python manage.py seed       # seed demo data
    python manage.py reset      # drop + recreate + seed
    python manage.py drop       # drop all tables
"""
from __future__ import annotations

import asyncio
import sys

from app.db.session import AsyncSessionLocal, Base, engine, init_models
from app.db.seed import seed_all


async def _initdb() -> None:
    await init_models()
    print("Tables created.")


async def _seed() -> None:
    async with AsyncSessionLocal() as session:
        await seed_all(session)
    print("Seed complete.")


async def _drop() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    print("Tables dropped.")


async def _reset() -> None:
    await _drop()
    await _initdb()
    await _seed()


COMMANDS = {
    "initdb": _initdb,
    "seed": _seed,
    "drop": _drop,
    "reset": _reset,
}


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "reset"
    fn = COMMANDS.get(command)
    if fn is None:
        print(f"Unknown command '{command}'. Options: {', '.join(COMMANDS)}")
        raise SystemExit(1)
    asyncio.run(fn())


if __name__ == "__main__":
    main()
