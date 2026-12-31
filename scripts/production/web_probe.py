"""Exercise the real private proxy only inside the networkless restore."""

import os
import re
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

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
app = create_app()
with app.app_context():
    admin = Admins.query.filter_by(banned=False).first()
    name = admin.name
    admin.password = password
    db.session.commit()

client = requests.Session()
client.trust_env = False
staff = os.environ["CTFD_HOST"]
client.headers.update(Host=staff)


def request(path, expected, port=8008, session=client, **kwargs):
    result = session.request(
        "POST" if "data" in kwargs or "json" in kwargs else "GET",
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

if sys.argv[1] in ("test-event", "test-booth"):
    client.cookies.clear()
    client.headers.update(
        {
            "Host": "ctf.myhardwarehacking.org",
            "CF-Connecting-IP": "192.0.2.18",
            "X-Forwarded-Host": staff,
        }
    )
    from unittest.mock import patch

    from event import reset, schedule
    from leaderboard import current_ranking

    from CTFd.models import Challenges, Configs, Flags, Submissions, Users

    opens = int(time.time()) + 4
    visitors = 300 if sys.argv[1] == "test-booth" else 1
    closes = opens + 900
    with app.app_context():
        Configs.query.filter(Configs.key.in_(("start", "end", "freeze"))).update(
            {"value": None}, synchronize_session=False
        )
        schedule(opens, closes)
        try:
            reset(opens, closes)
        except ValueError:
            db.session.rollback()
        else:
            raise SystemExit("FAIL premature reset allowed")
    proxy = subprocess.Popen(  # noqa: S603 - fixed binary on the disposable restore
        [
            "/opt/player-proxy",
            "players",
            "/run/site/web.sock",
            str(opens),
            str(closes),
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

    def play(_):
        with requests.Session() as session:
            session.headers.update(client.headers)
            session.trust_env = False

            def visit(path, expected, **kwargs):
                return request(path, expected, 8010, session=session, **kwargs)

            signup = visit("/register", 200)
            player = "rehearsal-" + secrets.token_hex(6)
            visit(
                "/register",
                302,
                data={
                    "name": player,
                    "email": player + "@example.org",
                    "password": secrets.token_hex(20),
                    "nonce": re.search(
                        r'name="nonce"[^>]*value="([^"]+)"', signup.text
                    )[1],
                },
            )
            catalog = visit("/api/v1/challenges", 200).json()["data"]
            (gift,) = (row for row in catalog if row["name"].startswith("Flag 1 — "))
            detail = visit(f"/api/v1/challenges/{gift['id']}", 200).json()["data"]
            guide = visit("/ble-commands", 200)
            nonce = re.search(r"'csrfNonce': \"([0-9a-f]+)\"", guide.text)[1]
            code = re.search(r"gift flag `([^`]+)`", detail["description"])[1]
            result = visit(
                "/api/v1/challenges/attempt",
                200,
                headers={"CSRF-Token": nonce},
                json={"challenge_id": gift["id"], "submission": f"M0DUL0CTF{{{code}}}"},
            )
            if result.json()["data"]["status"] != "correct":
                raise SystemExit("FAIL gift submission")
            return player

    # Five boards share the booth address. Leave room for the registration rate limit.
    players = set()
    with ThreadPoolExecutor(max_workers=5) as pool:
        for first in range(0, visitors, 5):
            if first and first % 10 == 0:
                time.sleep(5.2)
            players.update(pool.map(play, range(first, min(first + 5, visitors))))
            if len(players) % 50 == 0:
                print(f"PASS {len(players)} registrations and solves", flush=True)
    board = request("/api/v1/scoreboard", 200, 8010).json()["data"]
    if len(players) != visitors or not players <= {
        r["name"] for r in board if r["score"] == 100
    }:
        raise SystemExit("FAIL player missing from scoreboard")
    with app.app_context():
        ranks = current_ranking()["rankings"]
        if not players <= {r["name"] for r in ranks if r["score"] == 100}:
            raise SystemExit("FAIL leaderboard export")
        with patch("event.time.time", return_value=closes + 1):
            reset(opens, closes)
        if (
            Users.query.count()
            or Submissions.query.count()
            or Challenges.query.count() != 20
            or Flags.query.count() != 20
        ):
            raise SystemExit("FAIL event reset")
