"""Rename only the original event labels, preserving organizer edits and IDs."""

from CTFd.models import Challenges, Configs, Pages

NAME = "M0DUL0CTF"
PREVIOUS = "MHHC-BLE"
CATEGORY = "BLE"
OLD_CATEGORIES = (PREVIOUS, NAME)


def rename_event():
    name = Configs.query.filter_by(key="ctf_name", value=PREVIOUS).one_or_none()
    index = Pages.query.filter_by(route="index", title=PREVIOUS).one_or_none()
    guide = Pages.query.filter_by(route="ble-commands").one_or_none()
    previous_challenges = Challenges.query.filter(
        Challenges.category.in_(OLD_CATEGORIES)
    ).all()
    if name:
        name.value = NAME
    if index:
        index.title = NAME
    if guide and guide.content.startswith(f"# {PREVIOUS} commands\n"):
        guide.content = guide.content.replace(PREVIOUS, NAME, 1)
    for challenge in previous_challenges:
        challenge.category = CATEGORY
