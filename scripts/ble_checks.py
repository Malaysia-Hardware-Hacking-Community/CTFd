"""Exercise the full import and player workflow in a disposable CTFd instance."""

import hashlib
import logging
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from CTFd.config import TestingConfig
from CTFd.models import Challenges, Pages, db
from CTFd.utils import get_config, set_config
from scripts.ble import SOURCE, catalog, reconcile
from scripts.ble_review import review
from tests.helpers import create_ctfd, login_as_user, register_user, setup_ctfd


class BleChecks(unittest.TestCase):
    def test_required_callback(self):
        def respond(command, **kwargs):
            path = command[-1].split("> ")[1].split()[0]
            Path(path).write_text(message)

        with (
            patch("builtins.print"),
            patch("scripts.ble_review.subprocess.run", side_effect=respond),
        ):
            message = "PASS checked repeat import"
            self.assertTrue(review("grok", "test"))
            message = "ISSUES duplicate"
            self.assertFalse(review("grok", "test"))
            message = "PASS"
            with self.assertRaises(ValueError):
                review("grok", "test")
        with (
            patch("scripts.ble_review.subprocess.run"),
            patch("scripts.ble_review.time.monotonic", side_effect=[0, 601]),
        ):
            with self.assertRaises(TimeoutError):
                review("grok", "test")

    def test_source_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for directory in ("docs", "main"):
                shutil.copytree(SOURCE / directory, root / directory)
            for path, old, new in [
                ("docs/writeups/flag3.md", "M0DUL0CTF{", "wrong{"),
                ("docs/challenges/flag2.md", "0xff03", "0xdead"),
                ("docs/customized_flag_map.md", "| 1 |", "| 2 |"),
                ("main/gatts_table_creat_demo.c", "FLAG_20", "FLAG_21"),
            ]:
                file = root / path
                original = file.read_text()
                file.write_text(original.replace(old, new))
                with self.assertRaises(ValueError, msg=path):
                    catalog(root)
                file.write_text(original)
            (root / "docs/challenges/flag21.md").touch()
            with self.assertRaises(ValueError):
                catalog(root)
            (root / "docs/challenges/flag21.md").unlink()
            (root / "docs/hints/flag1.md").unlink()
            with self.assertRaises(ValueError):
                catalog(root)

    def test_import_and_play(self):
        with tempfile.TemporaryDirectory() as tmp:

            class Config(TestingConfig):
                SQLALCHEMY_DATABASE_URI = "sqlite://"
                LOG_FOLDER = tmp

            app = create_ctfd(config=Config, setup=False)
            records = catalog()
            logging.getLogger("submissions").disabled = True
            with app.app_context():
                for name in (
                    records[1][0]["name"].upper(),
                    records[2][0]["name"] + " ",
                ):
                    invalid = records.copy()
                    invalid[2] = ({**records[2][0], "name": name}, records[2][1])
                    with self.assertRaisesRegex(ValueError, "catalog name"):
                        reconcile(invalid, apply=True)
                    self.assertEqual(Challenges.query.count(), 0)
                self.assertEqual(reconcile(records, apply=True), 20)
                db.session.remove()
                self.assertEqual(reconcile(records, apply=True), 0)
                ids = {row.position: row.id for row in Challenges.query.all()}
                self.assertEqual({row.category for row in Challenges.query.all()}, {"BLE"})
                for row in Challenges.query.all():
                    row.category = "M0DUL0CTF"
                db.session.commit()
                self.assertEqual(reconcile(records, apply=True), 0)
                db.session.remove()
                self.assertEqual(reconcile(records), 0)
                set_config("ctf_name", "MHHC-BLE")
                guide = Pages.query.filter_by(route="ble-commands").one()
                guide_id = guide.id
                old = "# M0DUL0CTF commands\n\nOld guide"
                digest = hashlib.sha256(old.encode()).hexdigest()
                with patch("scripts.ble.PREVIOUS_GUIDE", digest):
                    guide.content = old
                    guide.auth_required = False
                    with self.assertRaisesRegex(ValueError, "Conflicting BLE commands"):
                        reconcile(records, apply=True)
                    db.session.rollback()
                    for row in Challenges.query.all():
                        row.category = "MHHC-BLE"
                    for content in (old.replace("M0DUL0CTF", "MHHC-BLE"), old):
                        guide = db.session.get(Pages, guide_id)
                        guide.content = content
                        db.session.commit()
                        with self.assertRaisesRegex(
                            ValueError, "category|Conflicting BLE commands"
                        ):
                            reconcile(records)
                        self.assertEqual(reconcile(records, apply=True), 0)
                        db.session.remove()
                        self.assertEqual(reconcile(records), 0)
                        saved = Pages.query.filter_by(route="ble-commands").one()
                        self.assertEqual(saved.id, guide_id)
                self.assertEqual(get_config("ctf_name"), "M0DUL0CTF")
                self.assertEqual(reconcile(records), 0)
                for row in Challenges.query.all():
                    row.value = 100
                    row.description = row.description.partition("\n\n")[2]
                db.session.commit()
                with self.assertRaisesRegex(ValueError, "description"):
                    reconcile(records)
                self.assertEqual(reconcile(records, apply=True), 0)
                self.assertEqual(
                    {row.position: row.id for row in Challenges.query.all()}, ids
                )
                last = Challenges.query.filter_by(position=19).one()
                last.value = 100
                with self.assertRaisesRegex(ValueError, "differs in value"):
                    reconcile(records, apply=True)
                db.session.rollback()
                setup_ctfd(app)
                register_user(app)
                client = login_as_user(app)
                self.assertEqual(client.get("/challenges").status_code, 200)
                self.assertIn(b"ble-commands", client.get("/challenges").data)
                commands = client.get("/ble-commands")
                self.assertEqual(commands.status_code, 200)
                for text in (
                    b"gratttool --scan",
                    b"gatttool -b",
                    b"--char-write-req",
                    b"wamble scan -n M0DUL0CTF",
                    b"write-req ff02",
                    b"wble-central -i INTERFACE interactive",
                    b"write SUBMIT_HANDLE",
                    b"0xff02",
                    b"M0DUL0CTF{VALUE}",
                ):
                    self.assertIn(text, commands.data)
                Pages.query.filter_by(route="ble-commands").one().content = "unreviewed"
                with self.assertRaisesRegex(ValueError, "Conflicting BLE commands"):
                    reconcile(records, apply=True)
                db.session.rollback()
                listing = client.get("/api/v1/challenges").get_json()["data"]
                self.assertEqual(len(listing), 20)
                self.assertEqual({item["category"] for item in listing}, {"BLE"})
                self.assertEqual(
                    [item["value"] for item in listing],
                    [100] * 7 + [250] * 7 + [500] * 2 + [250, 500, 500, 100],
                )
                set_config("incorrect_submissions_per_min", 1000)
                for n, item in enumerate(listing, 1):
                    fields, answer = records[n]
                    self.assertEqual(item["name"], fields["name"])
                    url = f"/api/v1/challenges/{item['id']}"
                    page = client.get(url).get_json()["data"]
                    self.assertEqual(page["description"], fields["description"])
                    self.assertEqual(page["value"], item["value"])
                    level = {100: "Easy", 250: "Medium", 500: "Hard"}[item["value"]]
                    self.assertTrue(page["description"].startswith(f"**{level}**\n\n"))
                    self.assertTrue("flags" not in page and answer not in str(page))
                    for value, expected in [
                        (answer[10:-1], "incorrect"),
                        (answer.lower(), "incorrect"),
                        (records[n % 20 + 1][1], "incorrect"),
                        (answer, "correct"),
                        (answer, "already_solved"),
                    ]:
                        response = client.post(
                            "/api/v1/challenges/attempt",
                            json={
                                "challenge_id": item["id"],
                                "submission": value,
                            },
                        )
                        self.assertEqual(
                            response.get_json()["data"]["status"], expected, f"Flag {n}"
                        )
                scores = client.get("/api/v1/scoreboard").get_json()["data"]
                self.assertEqual(scores[0]["score"], 4800)
                self.assertEqual(reconcile(records), 0)
                last = Challenges.query.filter_by(position=20).one()
                last.flags[0].content = "wrong"
                with self.assertRaisesRegex(ValueError, "answer configuration"):
                    reconcile(records, apply=True)
                db.session.rollback()
                last.description = "wrong"
                with self.assertRaisesRegex(ValueError, "description"):
                    reconcile(records, apply=True)
                db.session.rollback()
                db.session.add(Challenges(**records[1][0]))
                with self.assertRaisesRegex(ValueError, "duplicate"):
                    reconcile(records, apply=True)
                db.session.rollback()
                set_config("ctf_theme", "other")
                with self.assertRaisesRegex(ValueError, "theme"):
                    reconcile(records, apply=True)


if __name__ == "__main__":
    unittest.main()
