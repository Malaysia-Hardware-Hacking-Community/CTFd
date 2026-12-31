# M0DUL0CTF rehearsal

On the projects VM as dev, run from the CTFd checkout.

```sh
cd ~/projects/CTFd
scripts/ble-workflow check
scripts/phase2/rehearse
```

The rehearsal needs rootless Podman, the user systemd manager, the SQLite preview in `.data/mhhc-preview/ctfd.db` and the three local images named in `rehearse`. It uses the working copies of Git-tracked CTFd files. Allow about four minutes. No ports are published.

The runner snapshots SQLite read-only, imports into disposable MariaDB, checks the copied records, updates the event labels on the copy and runs CTFd with Redis. It refuses source uploads until their migration is implemented. If the preview is unclaimed, it creates an administrator only in the disposable copy. It registers 300 test accounts in batches of ten to respect the shared-IP limit. It sends waves of 300 concurrent requests to read the challenges and guide, submit the first gift and check that everyone has 100 points. This measures local traffic. Registration is staggered and public network capacity remains untested.

A transient user timer snapshots SQL and uploads every minute. The runner requires at least two timed snapshots. The runner verifies a final snapshot with the same backup script by restoring it into another database and comparing the dump and a sample upload. It removes the timer, containers, trial image and temporary data on exit. No persistent backups or production services are installed.

Before public use, configure durable backups and test recovery with real uploads. Restrict the origin to trusted proxies that overwrite Host and strip untrusted forwarding headers. Set `CTFD_ADMIN_HOST` to the private hostname and allow both expected hosts in `TRUSTED_HOSTS`. The host check is disabled when unset and cannot enforce network isolation by itself. The existing VM readiness guard expects SQLite. Update and test that guard before a real database cutover.

## Booth

Label five boards 01–05 with their distinct BLE addresses. Power them from the organizer laptop through a powered USB hub. Each player uses their own BLE laptop and only the assigned address. Have them disconnect and power-cycle that board between turns. Confirm it advertises again before handing it out. The scoreboard follows the player's CTFd account.

Five stations over 7½ hours give 300 visitors 7½ minutes each including handover, assuming every station stays busy. A five-minute introduction plus a minute to reset leaves room for delays. Let players queue again for longer challenges.

## Close the SQLite preview

For the separate production database, see [private setup and backups](../production/README.md).

In `~/projects/CTFd` on the VM, run `scripts/event-reset --preview` for a snapshot without stopping the site. Check the printed directory. Run the following command only after the event ends.

```sh
scripts/event-reset --preview --erase
```

The erase command rejects a future CTFd start or end. For an unscheduled event, invoking it confirms the event has ended. It disables the event timer and private proxy if installed, stops the tunnel and application, and takes a fresh snapshot after submissions stop. If export or verification fails, the stopped container and database remain. Resolve the failure before retrying.

Every invocation keeps a separate private `~/ctfd-results/<UTC timestamp>/` with `leaderboard.json` and `leaderboard.csv`. Final rankings include post-freeze points, use CTFd tie order and exclude hidden and banned accounts. JSON preserves names exactly. The CSV prefixes potential spreadsheet formulas with an apostrophe. These are standings only. Copy them off the VM if you need protection from VM loss.

Erasure removes the dedicated `mhhc-ctfd` container, its writable files including uploads, and the SQLite files in `.data/mhhc-preview/`. The site stays offline. The next fresh installation needs administrator setup and a challenge import before reopening ingress. Source, images, Tailscale enrollment, system journals, previous external backups and the separate developer seed remain. Other mounts or a MariaDB deployment are rejected. Adapt the reset procedure before migrating production.
