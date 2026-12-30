# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import sys
import traceback
from datetime import timedelta

from npp import drives, wiki


def same_json(text, data):
    # the wiki changes the spaces in json pages
    try:
        return json.loads(text) == data
    except (TypeError, ValueError):
        return False


def mirror(session, drive):
    # the config in github is the real one, this is a copy of it
    pages, data = drive["pages"], drives.config(drive)
    now = wiki.pages([pages["folder"], pages["config"]], session)
    if not same_json(now.get(pages["config"]), data):
        wiki.save(session, pages["config"], json.dumps(data, indent="\t", ensure_ascii=False), drive["summaries"]["config"])
        print(f"{drive['id']}: config saved", flush=True)
    if pages["folder"] not in now:
        links = "\n".join(f"* [[{pages[key]}]]" for key in ("config", "leaderboard"))
        wiki.save(session, pages["folder"], f"[[{pages['drive']}]]\n\n{links}", drive["summaries"]["config"])


def leaderboard(session, drive):
    rows, title = drives.board(drive)["users"], drive["pages"]["leaderboard"]
    if not rows:
        if drives.now() < drive["start"]:
            print(f"{drive['id']}: nobody has signed up yet")
            return
        raise wiki.Problem(f"no participants on {drive['pages']['participants']}")
    text = drives.wikitext(drive, rows)
    if not session:
        print(f"{drive['id']}: {len(rows)} users, not saved because BOT_USERNAME and BOT_PASSWORD are not set")
    elif (wiki.pages([title], session).get(title) or "").strip() == text.strip():
        print(f"{drive['id']}: {len(rows)} users, nothing new")
    else:
        wiki.save(session, title, text, drive["summaries"]["leaderboard"])
        print(f"{drive['id']}: {len(rows)} users, saved")


def main():
    now, name, password = drives.now(), os.environ.get("BOT_USERNAME"), os.environ.get("BOT_PASSWORD")
    due = [d for d in drives.every() if d["bot"] and d["start"] - timedelta(days=d["days_before"]) <= now < d["end"] + timedelta(days=d["days_after"])]
    if not due:
        print("no drive right now")
        return
    session = wiki.login(name, password) if name and password else None
    failed = False
    for drive in due:
        if wiki.page(drive["pages"]["drive"]) is None:
            print(f"{drive['id']}: waiting for {drive['pages']['drive']}")
            continue
        # before the drive everyone has zero points, so the page is there when it starts
        for task in [mirror, leaderboard] if session and drive["mirror"] else [leaderboard]:
            try:
                task(session, drive)
            except Exception:
                # one that fails doesn't stop the others
                traceback.print_exc()
                failed = True
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
