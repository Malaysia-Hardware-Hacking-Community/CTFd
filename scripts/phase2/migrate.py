"""Exercise CTFd's exporter and importer on a private snapshot in the trial container."""

import datetime
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from ble_brand import rename_event
from sqlalchemy import text
from sqlalchemy.engine.url import make_url

from CTFd import create_app
from CTFd.utils.exports import export_ctf, import_ctf


def compare(db, source):
    # Compare the actual rows, including password hashes and flags, without printing them.
    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as old:
        # Only fixed table names and columns from CTFd’s schema are used here.
        for table in (
            "users",
            "teams",
            "challenges",
            "flags",
            "pages",
            "submissions",
            "solves",
            "awards",
            "tracking",
            "files",
        ):
            result = old.execute(f"SELECT * FROM {table} ORDER BY id")  # noqa: S608
            columns = ", ".join(
                "`" + col[0].replace("`", "``") + "`" for col in result.description
            )
            migrated = db.execute(
                text(f"SELECT {columns} FROM `{table}` ORDER BY id")  # noqa: S608
            ).fetchall()
            rows = result.fetchall()
            if len(rows) != len(migrated):
                raise RuntimeError(f"{table} count mismatch")
            for before, after in zip(rows, migrated):
                for field, a, b in zip(result.description, before, after):
                    if field[0] == "requirements":
                        a, b = (
                            json.loads(v) if v is not None else None for v in (a, b)
                        )
                    if isinstance(b, datetime.datetime):
                        a = datetime.datetime.fromisoformat(a)
                    if a != b:
                        raise RuntimeError(f"Mismatch in {table}.{field[0]}")
        config = dict(db.execute(text("SELECT `key`,value FROM config")).fetchall())
        for key, value in old.execute("SELECT key,value FROM config"):
            if config.get(key) != value:
                raise RuntimeError(f"Mismatch in config key {key}")
        if old.execute("SELECT count(*) FROM files").fetchone()[0]:
            raise RuntimeError(
                "Stage uploaded files as well before using this rehearsal"
            )


def run(directory):
    source = directory / "source.db"
    archive = directory / "source.zip"
    url = make_url(os.environ["DATABASE_URL"])
    if (url.host, url.database) != ("127.0.0.1", "ctfd_trial"):
        sys.exit("Requires a network-isolated trial")
    with source.open("xb") as f:
        f.write(sys.stdin.buffer.read())
    subprocess.run(  # noqa: S603 - fixed interpreter, local script and arguments
        [sys.executable, __file__, "export", str(directory)],
        check=True,
        env={**os.environ, "DATABASE_URL": f"sqlite:///{source}", "REDIS_URL": ""},
    )
    app = create_app()
    with app.app_context():
        db = app.db.session
        if db.execute(text("SELECT count(*) FROM users")).scalar():
            sys.exit("Refusing to modify a populated target")
        db.close()
        with archive.open("rb") as backup:
            import_ctf(backup)
        compare(db, source)
        rename_event()
        db.commit()
        app.cache.clear()


if __name__ == "__main__":
    if os.listdir("/sys/class/net") != ["lo"]:
        sys.exit("Requires a network-isolated trial")
    if len(sys.argv) == 3 and sys.argv[1] == "export":
        directory = Path(sys.argv[2])
        if os.environ["DATABASE_URL"] != f"sqlite:///{directory / 'source.db'}":
            sys.exit("Unexpected export source")
        with create_app().app_context(), export_ctf() as backup:
            (directory / "source.zip").write_bytes(backup.read())
    else:
        with tempfile.TemporaryDirectory() as folder:
            run(Path(folder))
