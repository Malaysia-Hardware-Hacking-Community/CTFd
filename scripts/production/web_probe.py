"""Exercise the real private proxy only inside the networkless restore."""

import os
import re
import secrets
import subprocess
import sys
import time

import requests
from sqlalchemy.engine.url import make_url

from CTFd import create_app
from CTFd.config import ServerConfig
from CTFd.models import Admins, db

url = make_url(ServerConfig.SQLALCHEMY_DATABASE_URI)
if (url.host, url.database) != ("127.0.0.1", "recovered") or os.listdir(
    "/sys/class/net"
) != ["lo"]:
    raise SystemExit("FAIL requires a networkless restore")

password = secrets.token_hex(24)
with create_app().app_context():
    admin = Admins.query.filter_by(banned=False).first()
    name = admin.name
    admin.password = password
    db.session.commit()

client = requests.Session()
client.trust_env = False
staff = os.environ["CTFD_HOST"]
client.headers.update(Host=staff)


def request(path, expected, port=8008, **kwargs):
    result = client.request(
        "POST" if "data" in kwargs else "GET",
        f"http://127.0.0.1:{port}" + path,
        allow_redirects=False,
        timeout=10,
        **kwargs,
    )
    if result.status_code != expected:
        raise SystemExit(f"FAIL {path} returned {result.status_code}")
    return result


request(
    "/", 421, headers={"Host": "ctf.myhardwarehacking.org", "X-Forwarded-Host": staff}
)
request("/setup", 404)
request("/setup/integrations", 404)
request("/admin", 302)
login = request("/login", 200)
nonce = re.search(r'name="nonce"[^>]*value="([^"]+)"', login.text)[1]
request("/login", 302, data={"name": name, "password": password, "nonce": nonce})
request("/admin/config", 200)
request("/ble-commands", 200)
if len(request("/api/v1/challenges", 200).json()["data"]) != 20:
    raise SystemExit("FAIL unexpected catalog")

if sys.argv[1] == "test-event":
    client.cookies.clear()
    client.headers.update(
        {
            "Host": "ctf.myhardwarehacking.org",
            "CF-Connecting-IP": "192.0.2.18",
            "X-Forwarded-Host": staff,
        }
    )
    opens = int(time.time()) + 4
    proxy = subprocess.Popen(  # noqa: S603 - fixed binary on the disposable restore
        [
            "/opt/player-proxy",
            "players",
            "/run/site/web.sock",
            str(opens),
            str(opens + 60),
            "/opt/launch",
        ],
        stdout=subprocess.PIPE,
    )
    if proxy.stdout.readline() != b"READY\n":
        raise SystemExit("FAIL player proxy readiness")
    page = request("/", 200, 8010)
    if "Registration opens in" not in page.text or staff in page.text:
        raise SystemExit("FAIL unexpected countdown")
    request("/register", 302, 8010)
    request("/register", 404, 8010, data={})
    request("/api/v1/challenges", 404, 8010)
    request("/launch/mhhc.svg", 200, 8010)
    request("/admin", 404, 8010)
    time.sleep(max(0, opens - time.time()) + 0.1)
    request("/register", 200, 8010)
    request("/", 421, 8010, headers={"Host": staff})
    for path, status in (
        ("/", 200),
        ("/admin", 404),
        ("/admin/config", 404),
        ("/setup", 404),
        ("/ble-commands", 302),
    ):
        result = request(path, status, 8010)
        if staff in result.text or staff in str(result.headers):
            raise SystemExit("FAIL private hostname leaked")
    login = request("/login", 200, 8010)
    nonce = re.search(r'name="nonce"[^>]*value="([^"]+)"', login.text)[1]
    request(
        "/login", 403, 8010, data={"name": name, "password": password, "nonce": nonce}
    )
