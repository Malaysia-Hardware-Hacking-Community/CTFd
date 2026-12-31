"""Manage the CTFd clock and player data inside the isolated application image."""

import json
import os
import sys
import time

from flask import Flask
from sqlalchemy.engine.url import make_url

from CTFd.cache import cache, clear_config
from CTFd.config import ServerConfig
from CTFd.models import (
    Awards,
    Comments,
    Configs,
    Files,
    Notifications,
    Submissions,
    Teams,
    Tracking,
    Unlocks,
    Users,
    db,
)
from CTFd.utils import get_config


def settings():
    values = {
        c.key: c
        for c in Configs.query.filter(
            Configs.key.in_(
                ("ctf_name", "setup", "user_mode", "start", "end", "freeze")
            )
        ).with_for_update()
    }
    if (
        values["ctf_name"].value != "M0DUL0CTF"
        or values["user_mode"].value != "users"
        or values["setup"].value != "1"
    ):
        raise ValueError("Expected a claimed M0DUL0CTF event")
    return values


def schedule(start, end):
    values = settings()
    if not time.time() < start < end:
        raise ValueError("Only schedule a future event")
    for key, stamp in (("start", start), ("end", end)):
        if values[key].value not in (None, "", "0", str(stamp)):
            raise ValueError(f"Existing {key} conflicts with the tunnel schedule")
    values["start"].value = str(start)
    values["end"].value = str(end)
    db.session.commit()
    clear_config()
    if (get_config("start"), get_config("end")) != (start, end):
        raise RuntimeError("Clock verification failed")


def reset(start, end):
    values = settings()
    if (
        not 0 < start < end <= time.time()
        or values["start"].value != str(start)
        or values["end"].value != str(end)
    ):
        raise ValueError("Event has not ended or the schedule changed")
    if Files.query.first() is not None:
        raise ValueError("Review attached files before resetting this BLE event")
    # InnoDB cascades remove account tokens, solves, ratings and profile fields.
    for model in (
        Notifications,
        Comments,
        Submissions,
        Awards,
        Unlocks,
        Tracking,
        Users,
        Teams,
    ):
        db.session.execute(model.__table__.delete())
    values["setup"].value = "0"
    for key in ("start", "end", "freeze"):
        values[key].value = None
    db.session.commit()
    cache.clear()


def main():
    from leaderboard import current_ranking

    action = sys.argv[1]
    url = make_url(ServerConfig.SQLALCHEMY_DATABASE_URI)
    if os.listdir("/sys/class/net") != ["lo"] or url.host != "127.0.0.1":
        raise SystemExit("Expected an isolated database")
    app = Flask(__name__)
    app.config.from_object(ServerConfig)
    if action == "ranking":
        if url.database != "recovered" or app.config.get("REDIS_URL"):
            raise SystemExit("Only export a disposable restore")
        app.config["CACHE_TYPE"] = "SimpleCache"
    elif (
        url.database != "ctfd_event"
        or app.config["REDIS_URL"] != "redis://127.0.0.1:6379/0"
    ):
        raise SystemExit("Unexpected production target")
    db.init_app(app)
    cache.init_app(app)
    with app.app_context():
        if action == "ranking":
            settings()
            print(json.dumps(current_ranking()))
        elif action in ("schedule", "reset"):
            start, end = map(int, sys.argv[2:])
            if action == "schedule":
                schedule(start, end)
            else:
                reset(start, end)
        else:
            raise SystemExit("Unknown event action")


if __name__ == "__main__":
    main()
