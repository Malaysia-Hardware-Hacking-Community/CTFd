"""Send read-only Herdr reviews. Require a fresh direct callback from each pane."""

import json
import os
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERDR = shutil.which("herdr")
REVIEWS = {
    "grok": "Check scripts/ble.py and scripts/ble_brand.py for safe guide upgrades, preserved 100/250/500 scores and conflict rejection.",
    "opencode": "Review scripts/ble_commands.md and all 20 tasks in scripts/ble_tasks.json for clear toolkit choices, placeholders, actions and order.",
}


def review(agent, pane):
    with tempfile.TemporaryDirectory(prefix=f"ctfd-{agent}-") as directory:
        reply = Path(directory) / "reply"
        prompt = (
            f"Read-only MHHC-BLE review. {REVIEWS[agent]} Read only the named files. "
            "No edits, database or answers. Mandatory ping back to the waiting Codex process: "
            f"run printf '%s\\n' 'PASS evidence' > {reply} with your own brief evidence "
            "or use ISSUES or BLOCKED instead. One plain text line, under 15 words including status."
        )
        subprocess.run(  # noqa: S603 - fixed CLI arguments, no shell
            [HERDR, "agent", "prompt", pane, prompt],
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=15,
        )
        deadline = time.monotonic() + 600
        while time.monotonic() < deadline:
            if reply.is_file() and not reply.is_symlink() and reply.stat().st_size:
                message = reply.read_text().strip()
                status, _, evidence = message.partition(" ")
                if (
                    not evidence.strip()
                    or evidence.strip().casefold() == "evidence"
                    or status not in {"PASS", "ISSUES", "BLOCKED"}
                    or len(message.split()) > 25
                    or not message.isprintable()
                ):
                    raise ValueError(f"{agent}: invalid callback")
                print(f"{agent}: {message}", flush=True)
                return status == "PASS"
            time.sleep(1)
        raise TimeoutError(f"{agent} did not ping back")


def main():
    if not HERDR:
        raise RuntimeError("Herdr CLI unavailable")
    workspace = os.environ["HERDR_WORKSPACE_ID"]
    result = subprocess.check_output(  # noqa: S603 - workspace ID is a single argument
        [HERDR, "pane", "list", "--workspace", workspace]
    )
    panes = json.loads(result)["result"]["panes"]
    targets = {}
    for agent in REVIEWS:
        matches = [p for p in panes if p.get("agent") == agent]
        if len(matches) != 1 or matches[0]["agent_status"] not in ("idle", "done"):
            raise RuntimeError(f"Expected one available {agent} pane in {workspace}")
        pane = matches[0]
        if Path(pane["cwd"]).resolve() != Path.cwd():
            raise RuntimeError(f"{agent} is in a different project")
        targets[agent] = pane["pane_id"]
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        callbacks = [
            pool.submit(review, agent, pane) for agent, pane in targets.items()
        ]
        results = [callback.result() for callback in callbacks]
        if not all(results):
            raise SystemExit("Review failed. Resolve findings and get fresh replies.")


if __name__ == "__main__":
    main()
