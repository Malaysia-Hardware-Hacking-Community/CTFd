"""Prepare an empty event from a stopped, admin-only M0DUL0CTF preview."""

import sqlite3
import sys
from pathlib import Path


def seed(source, destination):
    if destination.exists():
        raise ValueError("Refusing to overwrite a snapshot")
    with sqlite3.connect(source.as_uri() + "?mode=ro", uri=True) as db:
        with sqlite3.connect(destination) as copy:
            db.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("Preview failed SQLite integrity check")
            config = dict(copy.execute("SELECT key, value FROM config"))
            if (
                config.get("ctf_name") != "M0DUL0CTF"
                or config.get("user_mode") != "users"
                or config.get("ctf_theme") != "core"
            ):
                raise ValueError("Expected the M0DUL0CTF preview")
            users = copy.execute("SELECT type,hidden,banned FROM users").fetchall()
            if not (
                (config.get("setup") == "0" and not users)
                or (config.get("setup") == "1" and users == [("admin", 1, 0)])
            ):
                raise ValueError("Expected an empty preview or one hidden admin")
            if copy.execute(
                "SELECT (SELECT count(*) FROM files) + (SELECT count(*) FROM teams)"
                " + (SELECT count(*) FROM awards) + (SELECT count(*) FROM unlocks)"
            ).fetchone()[0]:
                raise ValueError(
                    "Preview has additional data. Review before migration."
                )
            if copy.execute(
                "SELECT value,count(*) FROM challenges WHERE category='BLE' GROUP BY value ORDER BY value"
            ).fetchall() != [(100, 8), (250, 8), (500, 4)]:
                raise ValueError("Unexpected BLE catalog")
            if copy.execute(
                "SELECT content FROM pages WHERE route='ble-commands' AND auth_required=1"
            ).fetchone() != (Path("scripts/ble_commands.md").read_text(),):
                raise ValueError("Unexpected command guide")
            # Only the temporary copy loses the organizer's rehearsal activity.
            copy.execute("PRAGMA secure_delete=ON")
            copy.execute("DELETE FROM solves")
            copy.execute("DELETE FROM submissions")
            copy.execute("DELETE FROM tracking")
            copy.execute("DELETE FROM users")
            copy.execute("UPDATE config SET value='0' WHERE key='setup'")
            if copy.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Invalid foreign keys in event seed")


if __name__ == "__main__":
    seed(Path(".data/mhhc-preview/ctfd.db").resolve(), Path(sys.argv[1]))
