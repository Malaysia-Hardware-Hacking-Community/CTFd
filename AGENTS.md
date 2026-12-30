# MHHC-BLE in CTFd

Keep one writer in the main checkout. Reviewers can share its Herdr tabs read-only.
Use a separate worktree and disposable database for each concurrent writer.
Only the lead imports into the configured event database.

Minimize tokens across all agents. Target at least 95% fewer total tokens than a comparable baseline run. Record both totals before claiming the reduction. Send file paths and short findings instead of logs or repeated context.

## Workflow

1. Keep the private MHHC-BLE checkout beside CTFd. Install the locked Python 3.11 environment with `uv sync --frozen`. Run commands from the CTFd root.
2. Review the player command list in `scripts/ble_commands.md` and each changed task in `scripts/ble_tasks.json` against its source description, hint, write-up and firmware. Check the action, target UUID, encoding, order, expected response and submission format. Keep the gift in task 1. Never put other answers, write-ups, command sheets, logs or database files in player content or version control. Update `REVIEWED` in `scripts/ble.py` only after reviewing the changed copy and settings.
3. Run `scripts/ble-workflow import` in Herdr for the full workflow. It tests in isolation, requires both reviewer callbacks, rejects input changes during review, adds missing records and upgrades the original unlabelled 100-point challenges in place, then reloads and verifies all 20 records. Use `scripts/ble-workflow check` for an offline check without agent calls or imports. Resolve conflicts explicitly. Keep the default core theme. Use static scores from `scripts/ble.py`. Easy awards 100 points, Medium 250 and Hard 500. Challenges have no prerequisites.
4. Keep one idle Grok tab and one idle OpenCode tab in this checkout. Use `scripts/ble-workflow review` to repeat just the review. It sends parallel reviews and waits for a fresh callback from each. Every delegated agent must ping the lead directly with PASS, ISSUES or BLOCKED and evidence. Use the native agent mailbox for Codex workers and the requested callback path for Herdr reviewers. Idle tabs, silence and timeouts never count as approval. Resolve issues and rerun the affected checks and reviews before reporting completion.

The import preserves the CTFd setup wizard. On a fresh install, finish local administrator setup before exposing the server. Keep the device name and flag prefix `M0DUL0CTF` from MHHC-BLE. The organizer confirmed both gratttool and gatttool on hardware. Do not host ESP32 firmware.
