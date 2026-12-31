import sqlite3
from pathlib import Path

import pytest

from CTFd.models import Users
from CTFd.utils import get_config, set_config
from scripts.production.claim import claim
from scripts.production.seed import seed
from tests.helpers import create_ctfd, destroy_ctfd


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
