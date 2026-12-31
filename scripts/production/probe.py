"""Boot only a restored copy, in-process, without opening an HTTP listener."""

import os
import re
import secrets

from claim import claim
from sqlalchemy.engine.url import make_url

from CTFd import create_app
from CTFd.config import ServerConfig
from CTFd.models import Admins, db
from CTFd.utils.config import is_setup

url = make_url(ServerConfig.SQLALCHEMY_DATABASE_URI)
if (url.host, url.database) != ("127.0.0.1", "recovered") or os.listdir(
    "/sys/class/net"
) != ["lo"]:
    raise SystemExit("Requires isolated recovery database")
app = create_app()
staff = app.config["ADMIN_HOST"]
players = "ctf.myhardwarehacking.org"
if (
    not staff
    or not staff.endswith(".ts.net")
    or set(app.config["TRUSTED_HOSTS"] or ()) != {staff, players}
):
    raise SystemExit("Missing organizer host isolation")

client = app.test_client()
password = secrets.token_hex(24)
name = "restore-test"
with app.app_context():
    fresh = not is_setup()
if fresh:
    if client.get("/setup", base_url=f"https://{players}").status_code != 404:
        raise SystemExit("Unexpected public setup")
    if client.get("/setup", base_url=f"https://{staff}").status_code != 200:
        raise SystemExit("Private admin setup unavailable")
    claim(app, name, "restore@example.org", password)
else:
    # The disposable restore has no access to live credentials.
    with app.app_context():
        admin = Admins.query.filter_by(banned=False).first()
        if admin is None:
            raise SystemExit("Private admin missing")
        name = admin.name
        admin.password = password
        db.session.commit()

for path, status in (
    ("/", 200),
    ("/admin", 404),
    ("/setup", 404),
    ("/ble-commands", 302),
):
    response = client.get(path, base_url=f"https://{players}")
    if response.status_code != status or staff.encode() in response.data:
        raise SystemExit(f"Unexpected public response from {path}")
client = app.test_client()
response = client.get("/admin", base_url=f"https://{staff}")
if response.status_code != 302 or "/login" not in response.location:
    raise SystemExit("Private admin login unavailable")
login = client.get("/login", base_url=f"https://{staff}")
nonce = re.search(r'name="nonce"[^>]*value="([^"]+)"', login.get_data(as_text=True))
if not nonce:
    raise SystemExit("Private admin login form unavailable")
result = client.post(
    "/login",
    base_url=f"https://{staff}",
    data={"name": name, "password": password, "nonce": nonce[1]},
)
if result.status_code != 302 or "/challenges" not in result.location:
    raise SystemExit("Private admin authentication failed")
for path in ("/admin/config", "/ble-commands", "/api/v1/challenges"):
    response = client.get(path, base_url=f"https://{staff}")
    if response.status_code != 200:
        raise SystemExit(f"Private admin access failed at {path}")
    if path == "/api/v1/challenges" and len(response.json["data"]) != 20:
        raise SystemExit("Unexpected recovered catalog")
