"""Exercise the real private proxy only inside the networkless restore."""

import os
import re
import secrets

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


def request(path, expected, **kwargs):
    result = client.request(
        "POST" if "data" in kwargs else "GET",
        "http://127.0.0.1:8008" + path,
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
