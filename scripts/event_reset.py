"""Archive the final scoreboard and optionally retire the VM's dedicated SQLite site."""

import argparse
import csv
import fcntl
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask

from CTFd.cache import cache
from CTFd.models import db
from CTFd.utils import get_config
from CTFd.utils.scores import get_standings

SITE = "mhhc-ctfd"
DATA = Path(__file__).resolve().parents[1] / ".data" / "mhhc-preview"
RESULTS = Path.home() / "ctfd-results"
DATABASE = "ctfd.db"
SITE_FILES = (DATABASE, "ctfd.db-wal", "ctfd.db-shm", "ctfd.db-journal")


def rankings(source):
    # Use a fresh cache and an in-memory copy. Never initialize or upgrade the site.
    app = Flask(__name__)
    app.config.update(
        CACHE_TYPE="SimpleCache",
        SQLALCHEMY_DATABASE_URI="sqlite://",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    cache.init_app(app)
    with app.app_context():
        snapshot = db.session.connection().connection.dbapi_connection
        with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as original:
            original.backup(snapshot)
        if snapshot.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Database integrity check failed")
        mode = get_config("user_mode")
        if mode not in ("users", "teams") or not get_config("setup"):
            raise RuntimeError("Expected a configured competition")
        # Admin standings include scores after a public freeze. Preserve CTFd tie order.
        rows = []
        for row in get_standings(admin=True):
            if not row.banned and not row.hidden:
                rows.append(
                    {
                        "rank": len(rows) + 1,
                        "account_id": row.account_id,
                        "name": row.name,
                        "score": int(row.score),
                    }
                )
        return {"event": get_config("ctf_name"), "mode": mode, "rankings": rows}


def export_ranking(db_path, output_parent):
    data = rankings(db_path)
    now = datetime.now(timezone.utc)
    data["captured_utc"] = now.isoformat()
    table = io.StringIO(newline="")
    writer = csv.writer(table)
    writer.writerow(["rank", "account_id", "name", "score"])
    for row in data["rankings"]:
        name = row["name"]
        if name.lstrip().startswith(("=", "+", "-", "@")) or name.startswith(
            ("\t", "\r", "\n")
        ):
            name = "'" + name
        writer.writerow([row["rank"], row["account_id"], name, row["score"]])

    output_parent.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output_parent, prefix=".pending-") as tmp:
        stage = Path(tmp)
        for filename, content in (
            ("leaderboard.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n"),
            ("leaderboard.csv", table.getvalue()),
        ):
            path = stage / filename
            raw = content.encode("utf-8")
            with path.open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            if path.read_bytes() != raw:
                raise RuntimeError(f"Archive verification failed for {filename}")
        result = output_parent / now.strftime("%Y%m%dT%H%M%S.%fZ")
        stage.rename(result)
        for directory in (result, output_parent, output_parent.parent):
            fd = os.open(directory, os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    print(f"Verified {len(data['rankings'])} ranked accounts in {result}", flush=True)
    return result


def command(*args):
    return subprocess.check_output(args, text=True, timeout=90).strip()  # noqa: S603


def target():
    if (
        DATA.resolve() != DATA
        or RESULTS.resolve() != RESULTS
        or DATA == RESULTS
        or DATA in RESULTS.parents
    ):
        raise RuntimeError("Unsafe data or archive path")
    if not (DATA / DATABASE).is_file() or any(
        p.name not in SITE_FILES
        or p.is_symlink()
        or not p.is_file()
        or p.stat().st_nlink != 1
        for p in DATA.iterdir()
    ):
        raise RuntimeError("Unexpected site files. Inspect the SQLite directory.")
    if os.environ.get("CONTAINER_HOST") or os.environ.get("CONTAINER_CONNECTION"):
        raise RuntimeError("Expected local Podman")
    (site,) = json.loads(command("podman", "container", "inspect", SITE))
    mounts = [(m["Type"], m["Source"], m["Destination"]) for m in site["Mounts"]]
    urls = [v for v in site["Config"]["Env"] if v.startswith("DATABASE_URL=")]
    if (
        site["Name"] != SITE
        or site["HostConfig"]["AutoRemove"]
        or mounts != [("bind", str(DATA), "/data")]
        or urls != ["DATABASE_URL=sqlite:////data/ctfd.db"]
    ):
        raise RuntimeError("Unexpected container or persistent storage")
    return site["Id"], site["State"]["Running"]


def stop_ingress():
    for unit in (
        "ctfd-event-reconcile.timer",
        "ctfd-event-reconcile.service",
        "ctfd-event-tunnel.service",
        "ctfd-proxy.service",
    ):
        ctl = ("systemctl", "--user")
        if command(*ctl, "show", "-p", "LoadState", "--value", unit) == "not-found":
            continue
        if unit.endswith(".timer") or unit == "ctfd-proxy.service":
            command(*ctl, "disable", "--now", unit)
        else:
            command(*ctl, "stop", unit)
        if command(*ctl, "show", "-p", "ActiveState", "--value", unit) != "inactive":
            raise RuntimeError(f"Could not stop {unit}")


def check_event():
    with sqlite3.connect((DATA / DATABASE).as_uri() + "?mode=ro", uri=True) as source:
        settings = dict(
            source.execute(
                "SELECT key, value FROM config WHERE key IN ('ctf_name', 'start', 'end')"
            )
        )
    if settings.get("ctf_name") not in ("M0DUL0CTF", "MHHC-BLE"):
        raise RuntimeError("Unexpected competition name")
    if any(int(settings.get(key) or 0) >= time.time() for key in ("start", "end")):
        raise RuntimeError("Competition has a future start or end. Refusing to erase.")


def reset(erase=False):
    container, running = target()
    if erase:
        check_event()
        stop_ingress()
        if running:
            command("podman", "stop", "--time", "30", container)
        if target() != (container, False):
            raise RuntimeError("Site changed during shutdown")
        check_event()
    archive = export_ranking(DATA / DATABASE, RESULTS)
    if erase:
        if target() != (container, False):
            raise RuntimeError("Site changed during backup")
        command("podman", "rm", "--volumes", container)
        for filename in SITE_FILES:
            (DATA / filename).unlink(missing_ok=True)
        print("Removed the CTFd container and SQLite data. Ingress stays off.")
    return archive


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--erase",
        action="store_true",
        help="stop ingress, archive final ranks, remove container and database",
    )
    parser.add_argument(
        "--preview", action="store_true", help="explicitly select the SQLite preview"
    )
    args = parser.parse_args()
    if (Path.home() / ".local/state/m0dul0ctf").exists() and not args.preview:
        parser.error(
            "Production storage exists. Use scripts/production/ctl backup for MariaDB "
            "or add --preview to select the SQLite site."
        )
    return args


if __name__ == "__main__":
    args = parse_args()
    with Path(__file__).open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        reset(args.erase)
