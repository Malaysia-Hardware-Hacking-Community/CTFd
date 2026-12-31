import csv
import json
import sqlite3
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import Mock

import pytest
from freezegun import freeze_time

from CTFd import create_app
from CTFd.config import TestingConfig
from CTFd.utils import set_config
from CTFd.utils.scores import get_standings
from scripts import event_reset
from scripts.event_reset import export_ranking
from tests.helpers import gen_award, gen_challenge, gen_solve, gen_user, setup_ctfd


class TestEventReset(unittest.TestCase):
    def test_final_ranking(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "ctfd.db"
            output = Path(root) / "results"
            output.mkdir()

            class Local(TestingConfig):
                SQLALCHEMY_DATABASE_URI = f"sqlite:///{source}"
                UPLOAD_FOLDER = LOG_FOLDER = root

            app = setup_ctfd(create_app(Local), ctf_name="M0DUL0CTF")
            with app.app_context():
                db = app.db
                players = [
                    gen_user(
                        db,
                        name=name,
                        email=f"p{i}@example.org",
                        banned=i == 3,
                        hidden=i == 4,
                    ).id
                    for i, name in enumerate(("Zee", "Amy", "=1+2", "Banned", "Hidden"))
                ]
                task = gen_challenge(db, value=100)
                with freeze_time("2026-01-01"):
                    for user_id in players[:2]:
                        gen_solve(db, user_id, challenge_id=task.id)
                set_config("freeze", 1767312000)  # 2026-01-02 UTC
                with freeze_time("2026-01-03"):
                    for user_id in players[2:]:
                        gen_solve(db, user_id, challenge_id=task.id)
                        gen_award(db, user_id, value=150)
                self.assertEqual([r.name for r in get_standings()], ["Zee", "Amy"])
                db.session.remove()
                db.engine.dispose()

            before = source.read_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter("error", DeprecationWarning)
                folder = export_ranking(source, output)
            self.assertEqual(folder.parent, output)
            data = json.loads((folder / "leaderboard.json").read_text())
            self.assertEqual(
                [
                    (r["rank"], r["account_id"], r["name"], r["score"])
                    for r in data["rankings"]
                ],
                [
                    (1, players[2], "=1+2", 250),
                    (2, players[0], "Zee", 100),
                    (3, players[1], "Amy", 100),
                ],
            )
            with (folder / "leaderboard.csv").open(
                encoding="utf-8-sig", newline=""
            ) as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([r["name"] for r in rows], ["'=1+2", "Zee", "Amy"])
            self.assertEqual([r["score"] for r in rows], ["250", "100", "100"])
            self.assertNotEqual(export_ranking(source, output), folder)
            self.assertTrue((folder / "leaderboard.json").is_file())
            self.assertEqual(source.read_bytes(), before)


def test_no_erasure_when_archive_fails(tmp_path, monkeypatch):

    database = tmp_path / "ctfd.db"
    database.write_bytes(b"invalid")
    command = Mock()
    monkeypatch.setattr(event_reset, "DATA", tmp_path)
    monkeypatch.setattr(event_reset, "RESULTS", tmp_path.parent / "archive")
    monkeypatch.setattr(event_reset, "command", command)
    monkeypatch.setattr(event_reset, "target", lambda: ("test-id", False))
    monkeypatch.setattr(event_reset, "stop_ingress", Mock())
    monkeypatch.setattr(event_reset, "check_event", Mock())
    monkeypatch.setattr(
        event_reset, "export_ranking", Mock(side_effect=OSError("disk full"))
    )
    with pytest.raises(OSError, match="disk full"):
        event_reset.reset(erase=True)
    command.assert_not_called()
    assert database.read_bytes() == b"invalid"


def test_future_event_keeps_site_running(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path / "ctfd.db") as source:
        source.execute("CREATE TABLE config (key TEXT, value TEXT)")
        source.execute(
            "INSERT INTO config VALUES ('ctf_name','M0DUL0CTF'),('end','4102444800')"
        )
    stop = Mock()
    monkeypatch.setattr(event_reset, "DATA", tmp_path)
    monkeypatch.setattr(event_reset, "target", lambda: ("test-id", True))
    monkeypatch.setattr(event_reset, "stop_ingress", stop)
    with pytest.raises(RuntimeError, match="future"):
        event_reset.reset(erase=True)
    stop.assert_not_called()


def test_production_requires_explicit_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["event-reset", "--erase"])
    assert event_reset.parse_args().erase
    (tmp_path / ".local/state/m0dul0ctf").mkdir(parents=True)
    with pytest.raises(SystemExit) as error:
        event_reset.parse_args()
    assert error.value.code == 2
    monkeypatch.setattr(sys, "argv", ["event-reset", "--preview", "--erase"])
    assert event_reset.parse_args().erase
