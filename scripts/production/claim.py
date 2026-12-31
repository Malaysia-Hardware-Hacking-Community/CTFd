"""Create the first organizer privately, preserving event settings and pages."""

import getpass
import os
import sys
import warnings

from sqlalchemy.engine.url import make_url

from CTFd import create_app
from CTFd.config import ServerConfig
from CTFd.models import Admins, Configs, Users, db
from CTFd.utils import get_config, validators


def claim(app, name, email, password):
    if not 1 <= len(name) <= 128 or validators.validate_email(name):
        raise ValueError("Choose a username, not an email address")
    if len(email) > 128 or not validators.validate_email(email):
        raise ValueError("Invalid email address")
    if not 12 <= len(password) <= 128:
        raise ValueError("Use 12–128 characters for the password")
    with app.app_context():
        if get_config("ctf_name") != "M0DUL0CTF" or get_config("user_mode") != "users":
            raise ValueError("Unexpected event")
        # Claim and insert in one transaction, including when two operators race.
        if (
            Configs.query.filter_by(key="setup", value="0").update({"value": "1"}) != 1
            or Users.query.first() is not None
        ):
            db.session.rollback()
            raise ValueError("Setup requires a fresh event with no accounts")
        db.session.add(Admins(name=name, email=email, password=password, hidden=True))
        db.session.commit()
        app.cache.clear()


if __name__ == "__main__":
    url = make_url(ServerConfig.SQLALCHEMY_DATABASE_URI)
    if os.listdir("/sys/class/net") != ["lo"] or (url.host, url.database) not in (
        (None, "/data/ctfd.db"),
        ("127.0.0.1", "ctfd_event"),
    ):
        sys.exit("Requires the isolated event or preview")
    if not sys.stdin.isatty():
        sys.exit("Use an interactive VM terminal")
    warnings.simplefilter("error", getpass.GetPassWarning)
    name = input("New admin name: ").strip()
    email = input("Admin email: ").strip()
    password = getpass.getpass("New password (12–128 characters): ")
    if password != getpass.getpass("Repeat password: "):
        sys.exit("Passwords differ")
    try:
        claim(create_app(), name, email, password)
    except ValueError as error:
        sys.exit(str(error))
    print("PASS private admin created")
