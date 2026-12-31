"""Import the reviewed MHHC-BLE catalog, or verify it without changing challenges."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from CTFd import create_app
from CTFd.cache import clear_challenges, clear_config, clear_pages, clear_standings
from CTFd.constants.themes import DEFAULT_THEME
from CTFd.models import Challenges, Flags, Pages, db
from CTFd.utils import get_config
from scripts.ble_brand import CATEGORY, NAME, OLD_CATEGORIES, PREVIOUS, rename_event
from scripts.ble_source import load_source

SOURCE = Path(__file__).resolve().parents[2] / "MHHC-BLE"
POINTS = {"Easy": 100, "Medium": 250, "Hard": 500}
TIERS = {
    "Easy": (1, 2, 3, 4, 5, 6, 7, 20),
    "Medium": (8, 9, 10, 11, 12, 13, 14, 17),
    "Hard": (15, 16, 18, 19),
}
SUBMIT = (
    "Write the raw flag as ASCII to UUID `0xff02` on the `M0DUL0CTF` badge. "
    "For flags longer than 20 bytes, use a long write or increase the ATT MTU.\n\n"
    "In CTFd, submit `M0DUL0CTF{VALUE}`. Replace `VALUE` with the exact flag, keeping the braces."
)
COMMANDS = {
    "title": "BLE commands",
    "route": "ble-commands",
    "content": Path(__file__).with_name("ble_commands.md").read_text("utf-8"),
    "draft": False,
    "hidden": False,
    "auth_required": True,
    "format": "markdown",
    "link_target": None,
}
PREVIOUS_GUIDE = "f77b80504b432d262dcc55678294b4129c465d03de343b80ce7f839fbc061d9e"
REVIEWED = "7f7fc6ac8303ae6ed7e49da66f35969a044ff0f35a79b13521fab8b580e94858"


def catalog(root=SOURCE):
    source = load_source(root)
    tasks = json.loads(Path(__file__).with_name("ble_tasks.json").read_text("utf-8"))
    if not isinstance(tasks, list) or len(tasks) != len(source):
        raise ValueError("Expected one task per source flag")
    levels = {n: level for level, numbers in TIERS.items() for n in numbers}
    if set(levels) != set(source) or sum(map(len, TIERS.values())) != len(source):
        raise ValueError("Each challenge must have exactly one difficulty")
    result = {}
    for n, (name, answer) in source.items():
        page = (root / f"docs/challenges/flag{n}.md").read_text("utf-8")
        task = tasks[n - 1]
        uuids = set(re.findall(r"`0x[\da-f]{4}`", page))
        if (
            not isinstance(task, str)
            or not task.endswith(".")
            or len(task.split()) > 60
            or task.count("`") % 2
            or not uuids
            or any(uuid not in task + SUBMIT for uuid in uuids)
            or re.search(
                r"[<>\n\r]|  |\b(?:TODO|TBD|etc|something|somehow)\b", task, re.I
            )
        ):
            raise ValueError(f"Flag {n} has invalid wording or missing UUIDs")
        description = f"**{levels[n]}**\n\n{task}\n\n{SUBMIT}"
        for i, (_, wrapped) in source.items():
            raw = wrapped.removeprefix("M0DUL0CTF{").removesuffix("}")
            if raw in COMMANDS["content"] or (
                raw in name + description and (i, n) != (1, 1)
            ):
                raise ValueError(f"Flag {n} exposes an answer")
        result[n] = (
            {
                "name": name,
                "category": CATEGORY,
                "position": n,
                "description": description,
                "type": "standard",
                "state": "visible",
                "value": POINTS[levels[n]],
                "function": "static",
                "max_attempts": 0,
                "logic": "any",
                "requirements": None,
                "scheduled_at": None,
            },
            answer,
        )
    public = [fields for fields, _ in result.values()]
    digest = hashlib.sha256(
        json.dumps([COMMANDS, public], sort_keys=True).encode()
    ).hexdigest()
    if digest != REVIEWED:
        raise ValueError(
            f"Review changed player copy before updating REVIEWED to {digest}"
        )
    return result


def reconcile(records, apply=False):
    if get_config("ctf_theme") != DEFAULT_THEME:
        raise ValueError("Expected the default CTFd theme")
    names = set()
    for fields, _ in records.values():
        name = fields["name"]
        if not name or name != name.strip() or name.casefold() in names:
            raise ValueError("Noncanonical or duplicate catalog name")
        names.add(name.casefold())
    existing = {}
    categories = {label.casefold() for label in (CATEGORY, *OLD_CATEGORIES)}
    for row in Challenges.query.all():
        key = (row.name or "").strip().casefold()
        category = (row.category or "").strip().casefold()
        if category in categories or key in names:
            if key not in names or key in existing:
                raise ValueError(f"Unexpected or duplicate challenge ID {row.id}")
            existing[key] = row
    missing = []
    upgrades = []
    for n, (fields, answer) in records.items():
        row = existing.get(fields["name"].casefold())
        if row is None:
            missing.append((fields, answer))
            continue
        # Only migrate the original, unlabelled 100-point version.
        legacy = (
            apply
            and row.value == 100
            and row.description == fields["description"].partition("\n\n")[2]
        )
        if legacy:
            upgrades.append((row, fields))
        for field, expected in fields.items():
            if apply and field == "category" and row.category in OLD_CATEGORIES:
                continue
            if legacy and field in ("value", "description"):
                continue
            if getattr(row, field) != expected:
                raise ValueError(f"Flag {n} differs in {field}")
        if any(
            (
                row.files,
                row.hints,
                row.solution,
                row.tags,
                row.connection_info,
                row.attribution,
                row.next_id,
            )
        ):
            raise ValueError(f"Flag {n} has unreviewed player content")
        if len(row.flags) != 1 or (
            row.flags[0].type,
            row.flags[0].content,
            row.flags[0].data,
        ) != ("static", answer, None):
            raise ValueError(f"Flag {n} has a conflicting answer configuration")
    if missing and not apply:
        raise ValueError(f"Missing {len(missing)} BLE challenges")
    page = Pages.query.filter_by(route=COMMANDS["route"]).one_or_none()
    if page is None:
        if not apply:
            raise ValueError("Missing BLE commands page")
        db.session.add(Pages(**COMMANDS))
    elif page.files or any(
        getattr(page, key) != value
        for key, value in COMMANDS.items()
        if key != "content"
    ):
        raise ValueError("Conflicting BLE commands page")
    elif page.content != COMMANDS["content"]:
        content = page.content or ""
        if content.startswith(f"# {PREVIOUS} commands\n"):
            content = content.replace(PREVIOUS, NAME, 1)
        if not apply or hashlib.sha256(content.encode()).hexdigest() != PREVIOUS_GUIDE:
            raise ValueError("Conflicting BLE commands page")
    if apply:
        rename_event()
        if page is not None and page.content != COMMANDS["content"]:
            page.content = COMMANDS["content"]
    for row, fields in upgrades:
        row.value = fields["value"]
        row.description = fields["description"]
    for fields, answer in missing:
        db.session.add(
            Challenges(**fields, flags=[Flags(type="static", content=answer)])
        )
    if apply and (missing or upgrades or page is None or db.session.dirty):
        db.session.commit()
        clear_config()
        clear_pages()
        clear_challenges()
        clear_standings()
    return len(missing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Insert missing challenges and upgrade original scores",
    )
    args = parser.parse_args()
    records = catalog()
    with create_app().app_context():
        added = reconcile(records, args.apply)
        db.session.remove()
        reconcile(records)
        print(
            f"{NAME}: {added} added, {len(records)} verified, theme {DEFAULT_THEME}, BLE commands verified"
        )
