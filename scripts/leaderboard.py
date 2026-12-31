"""Shared production and preview leaderboard formats."""

import csv
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def current_ranking():
    from CTFd.utils import get_config
    from CTFd.utils.scores import get_standings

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


def write_files(data, stage, captured):
    data["captured_utc"] = captured.isoformat()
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


if __name__ == "__main__":
    write_files(json.load(sys.stdin), Path(sys.argv[1]), datetime.now(timezone.utc))
