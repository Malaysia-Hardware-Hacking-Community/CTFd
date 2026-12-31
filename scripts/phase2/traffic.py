"""Exercise real HTTP sessions only in the networkless rehearsal container."""

import os
import re
import secrets
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import requests

ORIGIN = "http://127.0.0.1:8000"
PLAYERS = 300
ATTEMPT = "/api/v1/challenges/attempt"
EXPECTED = {(f"trial{i:03}", 100) for i in range(PLAYERS)}


def check(response, status):
    if response.status_code != status:
        raise RuntimeError(
            f"{response.request.path_url} returned {response.status_code}"
        )
    if any(value in response.text for value in ("staff.test", ".ts.net", "MHHC-BLE")):
        raise RuntimeError("Private hostname exposed")


def register(number):
    session = requests.Session()
    session.trust_env = False
    session.headers.update(Host="players.test", Connection="close")
    page = session.get(ORIGIN + "/register", timeout=15)
    check(page, 200)
    nonce = re.search(r'name="nonce"[^>]*value="([^"]+)"', page.text)[1]
    form = {
        "name": f"trial{number:03}",
        "email": f"trial{number}@example.org",
        "password": secrets.token_hex(20),
        "nonce": nonce,
    }
    response = session.post(
        ORIGIN + "/register", data=form, allow_redirects=False, timeout=20
    )
    check(response, 302)
    return session


def gift_attempt(session):
    # Obtain only the gift visible to players. Challenge IDs vary across imports.
    catalog = session.get(ORIGIN + "/api/v1/challenges", timeout=15)
    check(catalog, 200)
    (gift,) = (
        row for row in catalog.json()["data"] if row["name"].startswith("Flag 1 — ")
    )
    detail = session.get(ORIGIN + f"/api/v1/challenges/{gift['id']}", timeout=15)
    check(detail, 200)
    match = re.search(r"gift flag `([^`]+)`", detail.json()["data"]["description"])
    if not match or gift["value"] != 100:
        raise RuntimeError("Missing 100-point gift")
    return {"challenge_id": gift["id"], "submission": f"M0DUL0CTF{{{match[1]}}}"}


def exercise(item):
    session, path, ready, payload = item
    ready.wait()
    start = time.monotonic()
    response = session.request(
        "POST" if path == ATTEMPT else "GET",
        ORIGIN + path,
        json=payload,
        allow_redirects=False,
        timeout=60,
    )
    duration = time.monotonic() - start
    check(response, 200)
    if path == "/api/v1/challenges" and len(response.json()["data"]) != 20:
        raise RuntimeError("Wrong catalog size")
    if path == "/ble-commands":
        if "M0DUL0CTF commands" not in response.text:
            raise RuntimeError("Missing player guide")
        session.headers["CSRF-Token"] = re.search(
            r"'csrfNonce': \"([0-9a-f]+)\"", response.text
        )[1]
    if path == ATTEMPT:
        result = response.json()
        if not result["success"] or result["data"]["status"] != "correct":
            raise RuntimeError("Gift submission rejected")
    if path == "/api/v1/scoreboard":
        result = response.json()
        scores = {(r["name"], r["score"]) for r in result["data"]}
        if not result["success"] or not EXPECTED <= scores:
            raise RuntimeError("Missing or incorrect trial scores")
    return duration


def run():
    if (
        os.listdir("/sys/class/net") != ["lo"]
        or os.environ.get("CTFD_ADMIN_HOST") != "staff.test"
    ):
        raise SystemExit("Requires the isolated trial")
    for _ in range(40):
        try:
            page = requests.get(ORIGIN, headers={"Host": "players.test"}, timeout=3)
            check(page, 200)
            break
        except requests.ConnectionError:
            time.sleep(1)
    else:
        raise RuntimeError("Application failed to start")
    if "ble-hero" not in page.text or "M0DUL0CTF" not in page.text:
        raise RuntimeError("Missing MHHC home")
    for path in ("/admin", "/admin/config", "/setup"):
        denied = requests.get(
            ORIGIN + path,
            headers={"Host": "players.test"},
            allow_redirects=False,
            timeout=5,
        )
        check(denied, 404)
    staff = requests.get(
        ORIGIN + "/admin",
        headers={"Host": "staff.test"},
        allow_redirects=False,
        timeout=5,
    )
    if staff.status_code != 302 or "/login" not in staff.headers["Location"]:
        raise RuntimeError("Private login unavailable")
    print("PASS private admin routing and player landing page", flush=True)
    sessions = []
    # A booth may share one NAT address. Respect the standard 10 registrations/5 s.
    with ThreadPoolExecutor(max_workers=10) as pool:
        for first in range(0, PLAYERS, 10):
            if first:
                time.sleep(5.2)
            sessions.extend(pool.map(register, range(first, first + 10)))
            if len(sessions) % 50 == 0:
                print(f"Registered {len(sessions)} players", flush=True)
    for path in ("/api/v1/challenges", "/ble-commands", ATTEMPT, "/api/v1/scoreboard"):
        payload = gift_attempt(sessions[0]) if path == ATTEMPT else None
        print(f"Starting {PLAYERS} simultaneous requests to {path}", flush=True)
        with ThreadPoolExecutor(max_workers=PLAYERS) as pool:
            ready = Barrier(PLAYERS, timeout=15)
            batch = ((s, path, ready, payload) for s in sessions)
            timings = list(pool.map(exercise, batch))
        p95 = statistics.quantiles(timings, n=100)[94]
        print(
            f"{path} success={len(timings)} p95={p95:.2f}s max={max(timings):.2f}s",
            flush=True,
        )


if __name__ == "__main__":
    run()
