import os
import sqlite3
import subprocess
from pathlib import Path

import pytest

from CTFd.models import Users
from CTFd.utils import get_config, set_config
from scripts.production.claim import claim
from scripts.production.seed import seed
from tests.helpers import create_ctfd, destroy_ctfd


def test_controller_refuses_early_finish_reset_and_active_recovery(tmp_path):
    (tmp_path / ".local/state/m0dul0ctf").mkdir(parents=True)
    runner = tmp_path / ".local/libexec/ctfd_event.py"
    runner.parent.mkdir()
    runner.write_text("def load_config(): return 100, 200\ndef now(): return 199\n")
    for name, command in (
        ("podman", 'test "$1" = info && echo true'),
        ("systemctl", 'test "$2" = show && echo active'),
    ):
        stub = tmp_path / name
        stub.write_text("#!/usr/bin/env bash\n" + command + "\n")
        stub.chmod(0o700)
    env = {
        "HOME": str(tmp_path),
        "XDG_RUNTIME_DIR": str(tmp_path),
        "PATH": f"{tmp_path}:{os.environ['PATH']}",
    }
    for args, reason in (
        (["finish"], "Event has not ended"),
        (["reset-after-event"], "Event has not ended"),
        (["recover", "20261231T162329898213444Z"], "stop ctfd-event-reconcile.timer"),
    ):
        result = subprocess.run(
            ["scripts/production/ctl", *args], env=env, capture_output=True, text=True
        )
        assert result.returncode != 0 and reason in result.stderr


def test_private_setup_once():
    app = create_ctfd(setup=False)
    try:
        with app.app_context():
            set_config("ctf_name", "M0DUL0CTF")
            set_config("user_mode", "users")
            set_config("setup", "0")
        with pytest.raises(ValueError):
            claim(app, "organizer", "invalid", "long-test-password")
        claim(app, "organizer", "operator@example.org", "long-test-password")
        with pytest.raises(ValueError):
            claim(app, "other", "other@example.org", "long-test-password")
        with app.app_context():
            assert get_config("setup")
            admin = Users.query.one()
            assert admin.hidden and admin.type == "admin" and admin.name == "organizer"
    finally:
        destroy_ctfd(app)


def test_seed_never_copies_admin_or_overwrites_players(tmp_path):
    source = tmp_path / "source.db"
    destination = tmp_path / "copy.db"
    with sqlite3.connect(source) as db:
        db.executescript(
            """
            CREATE TABLE config(key, value);
            INSERT INTO config VALUES ('ctf_name','M0DUL0CTF'), ('user_mode','users'),
            ('ctf_theme','core'), ('setup','1');
            CREATE TABLE users(type, hidden, banned);
            INSERT INTO users VALUES ('admin',1,0);
            CREATE TABLE files(id);
            CREATE TABLE teams(id);
            CREATE TABLE awards(id);
            CREATE TABLE unlocks(id);
            CREATE TABLE solves(id);
            INSERT INTO solves VALUES (1);
            CREATE TABLE submissions(id);
            CREATE TABLE tracking(id);
            CREATE TABLE challenges(category, value);
            CREATE TABLE pages(route, auth_required, content);
            """
        )
        db.executemany(
            "INSERT INTO challenges VALUES ('BLE', ?)",
            [(100,)] * 8 + [(250,)] * 8 + [(500,)] * 4,
        )
        db.execute(
            "INSERT INTO pages VALUES ('ble-commands',1,?)",
            (Path("scripts/ble_commands.md").read_text(),),
        )
    original = source.read_bytes()
    seed(source, destination)
    assert source.read_bytes() == original
    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT * FROM users").fetchall() == []
        assert db.execute("SELECT * FROM solves").fetchall() == []
        assert db.execute("SELECT value FROM config WHERE key='setup'").fetchone() == (
            "0",
        )
    seed(destination, tmp_path / "repeated.db")
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO users VALUES ('user',0,0)")
    with pytest.raises(ValueError, match="hidden admin"):
        seed(source, tmp_path / "rejected.db")
    with pytest.raises(ValueError, match="overwrite"):
        seed(source, destination)


def test_clock_is_atomic_and_reset_requires_the_same_ended_window():
    from freezegun import freeze_time

    from CTFd.models import Challenges, Submissions, db
    from scripts.production.event import reset, schedule
    from tests.helpers import gen_challenge, gen_solve, gen_user

    app = create_ctfd(ctf_name="M0DUL0CTF")
    start, end = 1801270800, 1801299600
    try:
        with app.app_context():
            for key, value in (
                ("setup", "1"),
                ("start", None),
                ("end", None),
                ("freeze", None),
            ):
                set_config(key, value)
            with freeze_time("2027-01-01"):
                assert not get_config("start")
                schedule(start, end)
                schedule(start, end)
                assert (get_config("start"), get_config("end")) == (start, end)
                with pytest.raises(ValueError, match="conflicts"):
                    schedule(start, end + 60)
                db.session.rollback()
                assert get_config("end") == end
            with freeze_time("2027-01-30 08:59:59"):
                account = gen_user(db)
                task = gen_challenge(db, value=100)
                gen_solve(db, account.id, challenge_id=task.id)
                with pytest.raises(ValueError, match="not ended"):
                    reset(start, end)
                db.session.rollback()
                assert Submissions.query.count() == 1
            with freeze_time("2027-01-30 09:00:00"):
                with pytest.raises(ValueError, match="schedule changed"):
                    reset(start, end - 60)
                db.session.rollback()
                reset(start, end)
                assert not get_config("setup")
                assert not get_config("start") and not get_config("end")
                assert Users.query.count() == Submissions.query.count() == 0
                assert Challenges.query.count() == 1
                claim(app, "organizer", "staff@example.org", "long-test-password")
                assert Users.query.one().type == "admin"
    finally:
        destroy_ctfd(app)
