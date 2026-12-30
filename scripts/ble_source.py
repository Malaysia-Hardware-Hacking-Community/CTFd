"""Read the private MHHC-BLE catalog without logging answer material."""

import re
from pathlib import Path


def _rows(path: Path) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    rows = [line for line in lines if line.lstrip().startswith("|")][2:]
    if len(rows) != 20 or any(
        not row.startswith(f"| {n} | ") for n, row in enumerate(rows, 1)
    ):
        raise ValueError(
            f"{path.name} must list flags 1 through 20 exactly once in order"
        )
    return rows


def load_source(root: Path) -> dict[int, tuple[str, str]]:
    docs = root / "docs"
    expected = {f"flag{n}.md" for n in range(1, 21)}
    for folder in ("challenges", "writeups", "hints"):
        files = {p.name for p in (docs / folder).glob("*.md")} - {"README.md"}
        if files != expected:
            raise ValueError(f"Expected flag1.md through flag20.md in {folder}")

    titles = _rows(docs / "challenges/README.md")
    links = _rows(docs / "writeups/README.md")
    answers = _rows(docs / "customized_flag_map.md")
    firmware = (root / "main/gatts_table_creat_demo.c").read_text(encoding="utf-8")
    lines = set(firmware.splitlines())
    names = [f"FLAG_{n:02}" for n in range(1, 21)]
    accepted = re.findall(r"bytes_equal\(value, len, (FLAG_\d+)\)", firmware)
    declared = re.findall(r"^static const char (FLAG_\d+)\[\]", firmware, re.M)
    if sorted(accepted) != names or sorted(declared) != names:
        raise ValueError("Firmware must declare and accept each flag exactly once")

    result = {}
    seen = set()
    for n, row in enumerate(answers, 1):
        file = f"flag{n}.md"
        page = (docs / "challenges" / file).read_text(encoding="utf-8")
        title = page.partition("\n")[0].removeprefix("# ")
        if (
            not page.startswith(f"# Flag {n} — ")
            or not re.fullmatch(r"Flag \d+ — [A-Za-z0-9]+(?:[ -][A-Za-z0-9]+)*", title)
            or titles[n - 1] != f"| {n} | [{title}]({file}) |"
            or f"]({file}) |" not in links[n - 1]
        ):
            raise ValueError(f"Flag {n} has an invalid title or index entry")

        match = re.fullmatch(r"\| \d+ \| [^|]+ \| [^|]+ \| `([0-9a-f]{1,100})` \|", row)
        if not match or match[1] in seen:
            raise ValueError(f"Flag {n} has an invalid or duplicate map entry")
        raw = match[1]
        seen.add(raw)
        wrapped = f"M0DUL0CTF{{{raw}}}"
        writeup = (docs / "writeups" / file).read_text(encoding="utf-8")
        if (
            not writeup.startswith(f"# Flag {n} intended solution — ")
            or re.findall(r"^- Raw ESP32 submission: (.*)$", writeup, re.M)
            != [f"`{raw}`"]
            or re.findall(r"^- CTFd flag: (.*)$", writeup, re.M) != [f"`{wrapped}`"]
            or writeup.count("M0DUL0CTF{") != 1
        ):
            raise ValueError(f"Flag {n} write-up disagrees with the organizer map")

        literal = "SAMPLE_DEVICE_NAME" if n == 4 else f'"{raw}"'
        if f"static const char FLAG_{n:02}[] = {literal};" not in lines:
            raise ValueError(f"Flag {n} declaration disagrees with the organizer map")
        if n == 4 and re.findall(
            r"^#define SAMPLE_DEVICE_NAME +(.+)$", firmware, re.M
        ) != [f'"{raw}"']:
            raise ValueError("Flag 4 device name disagrees with the organizer map")
        if n == 19:
            parts = re.findall(
                r'^static const char FLAG_19_(READ|NOTIFY)\[\] = "([0-9a-f]+)";$',
                firmware,
                re.M,
            )
            if [k for k, _ in parts] != ["READ", "NOTIFY"] or "".join(
                v for _, v in parts
            ) != raw:
                raise ValueError("Flag 19 parts disagree with the organizer map")
        result[n] = title, wrapped
    return result
