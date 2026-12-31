# M0DUL0CTF private setup

Run these commands as `dev` on the projects VM. Start in `~/projects/CTFd`. The preview and production have separate accounts. Neither needs a rebuild after an account reset.

## Create the first production admin

Use a private interactive terminal. Keep web access off during setup.

```sh
cd ~/projects/CTFd
systemctl --user start m0dul0-data.service
scripts/production/ctl check
scripts/production/ctl setup
```

When the check reports `unclaimed`, setup asks for a new name, email and password. It creates one hidden administrator, retains the event settings, challenges and guide, and takes a backup. If the check reports `claimed`, skip setup. Restarting storage preserves accounts.

## Open private production access

After setup, run the following from the VM.

```sh
cd ~/projects/CTFd
scripts/production/ctl private
```

Open the printed HTTPS admin URL on an enrolled laptop connected to Tailscale. Keep that URL private. Production requires the existing CTFd node, laptop grants and Serve mapping. The command refuses an unclaimed event or a running preview proxy. If the private policy check fails, inspect the CTFd node enrollment, laptop grants and Serve mapping. Keep the preview and production proxy separate.

Gunicorn uses a Unix socket under the operator’s runtime directory. The organizer proxy accepts only the enrolled private host on loopback port 8008. It rejects setup requests and the public hostname. The website and private proxy start on demand. No public listener, Cloudflare route or event schedule is installed by this procedure.

To stop private access while keeping backups running, run `scripts/production/ctl offline`. This stops the production web service and its private CTFd node. It leaves the desktop node alone.

To rehearse without claiming production or starting Tailscale, run `scripts/production/ctl test-web`. It verifies the latest snapshot and runs Gunicorn, Redis and the compiled private proxy in a disposable network namespace. It checks login, private admin access, the command guide, the catalog and access denials. It cannot confirm connectivity from an enrolled laptop.

## Player access for a scheduled event

The VM uses `scripts/ctfd-event.sh` from the reviewed omen-dotfiles checkout. See that checkout’s `docs/ctfd.md` for the dedicated Cloudflare tunnel, restricted outbound connection and activation steps. The player origin is `http://127.0.0.1:8010`. Keep port 8008 private. Install the event files first, then run `scripts/production/ctl test-event` here to exercise both proxies on an isolated restore. No Cloudflare credentials are needed for this rehearsal.

The schedule is disabled by default. Arming it makes the countdown public immediately. On Saturday, 30 January 2027 the server opens registration at 09:00 Malaysia time (UTC+8) and sends waiting visitors to the registration page. The public connector stops at 17:00. The clock on a visitor’s device cannot unlock early access. For early shutdown, run `scripts/ctfd-event.sh --disable` in the omen-dotfiles checkout before stopping any web services. An armed timer can restart the production web service during the window.

## Run the SQLite preview instead

```sh
cd ~/projects/CTFd
scripts/production/ctl setup-preview
podman start mhhc-ctfd
```

Use `setup-preview` once while the preview is stopped. On later launches, just start the container. Open `http://127.0.0.1:8000/` on the VM. To stop it, run `podman stop mhhc-ctfd`. The preview has its own [rehearsal and erasure procedure](../phase2/README.md). Never use `scripts/event-reset --erase` to restart or manage production.

## Storage and recovery

```sh
systemctl --user status m0dul0-data.service m0dul0-backup.timer
scripts/production/ctl backup
scripts/production/ctl verify
```

The timer takes a snapshot 45 seconds after startup and every five minutes thereafter. Each snapshot under `~/.local/state/m0dul0ctf/backups/` contains a MariaDB dump, uploads and SHA-256 checksums. Complete snapshots expire after at least a week. Keep these files private. Older backups may contain password hashes and player data. VM-local backups cannot survive loss of the VM. Copy a verified backup and the private configuration to protected off-VM storage before the event.

Verification restores the latest snapshot in a disposable MariaDB container and compares the restored dump and extracted uploads. It boots CTFd in isolation and tests routing. It verifies login, the guide and all 20 challenges using a disposable password on the restored copy. For an unclaimed backup it creates a temporary admin there. It never replaces production. Quiesce uploads before a final backup because SQL and uploads are captured separately.

To stop storage and its timer, run `systemctl --user stop m0dul0-data.service`. Use `disable --now` instead of `stop` to keep it off across reboots, then `enable --now` to restore automatic startup.

## Close production without losing the event

After disabling the event timer and stopping web traffic, run these commands on the VM. They preserve the accounts, scores and challenges for the next start.

```sh
cd ~/projects/CTFd
scripts/production/ctl offline &&
scripts/production/ctl backup &&
scripts/production/ctl verify &&
systemctl --user disable --now m0dul0-data.service
```

Keep the MariaDB and upload volumes. Production leaderboard CSV export and destructive retirement need a separate procedure before public use. The SQLite eraser targets only the preview.

## First installation only

The VM needs the stopped SQLite preview, the local Podman images named in `ctl`, and the private hostname in `~/.local/state/ctfd/proxy.env`. The source must contain no players or uploads. Run `scripts/production/ctl stage` for a disposable migration. Run `scripts/production/ctl init` once on a new VM to create persistent volumes, private credentials and the first verified backup. It refuses existing state. The seed omits the rehearsal admin and activity.

Install the storage units with `scripts/ctfd-storage.sh` from the reviewed omen-dotfiles checkout. The installer pins a copy of the controller. Stop private access and storage and rerun the installer after changing that controller. Then run `scripts/ctfd-web.sh` from the same omen-dotfiles checkout to pin the private proxy and install the inactive web units. The installer checks the existing private node policy files before proceeding. Redis is an ephemeral cache. Only the MariaDB volume and uploads persist.

If initialization stops before creating `ready`, keep the private state, secret and volumes. Never delete them automatically or retry against a populated database. Check the recorded container IDs and volumes against Podman. If both containers exist and the data is complete, run `ctl check`, `ctl backup` and `ctl verify` from the checkout. Only after all three pass, restore the completion marker with `touch ~/.local/state/m0dul0ctf/ready`. For partial imports or missing resources, keep the original intact and rebuild from the stopped preview in a clean environment.
