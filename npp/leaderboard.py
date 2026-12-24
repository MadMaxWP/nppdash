# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import os
import sys
from datetime import timedelta

from npp import drives, settings, wiki


def main():
    found, broken = drives.every()
    for problem in broken:
        print("can't read", problem, flush=True)
    # one more day, so that the last reviews are in it too
    open_drives = [d for d in found if d["bot"] and d["start"] <= drives.now() <= d["end"] + timedelta(days=1)]
    if not open_drives:
        print("no drive right now")
        return
    name, password = os.environ.get("BOT_USERNAME"), os.environ.get("BOT_PASSWORD")
    session = wiki.login(name, password) if name and password else None
    for drive in open_drives:
        rows = drives.board(drive)["users"]
        if not rows:
            sys.exit(f"no participants on {drive['participants']}")
        if not session:
            print(f"{drive['name']}: {len(rows)} users, not saved because BOT_USERNAME and BOT_PASSWORD are not set")
            continue
        saved = wiki.save(session, drive["leaderboard"], drives.wikitext(drive, rows), settings.leaderboard_summary)
        print(f"{drive['name']}: {len(rows)} users, {'saved' if saved else 'nothing new'}", flush=True)


if __name__ == "__main__":
    main()
