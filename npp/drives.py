# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import re
from datetime import datetime, timedelta, timezone

from npp import cache, reviews, settings, wiki

columns = {
    "NPP": ("Patrol", "Deletion tag", "Draftify"),
    "NPP-redir": ("Redirect patrol", "Redirect deletion tag"),
    "NPP-combo": ("Patrol", "Deletion tag", "Draftify", "Redirect patrol", "Redirect deletion tag"),
}
signed = re.compile(r"(\d\d:\d\d, \d{1,2} [A-Z][a-z]+ \d{4}) \(UTC\)")


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def moment(value):
    value = str(value)
    if re.fullmatch(r"\d{14}", value):
        return reviews.when(value)
    found = datetime.fromisoformat(value)
    return found.astimezone(timezone.utc).replace(tzinfo=None) if found.tzinfo else found


def months(start, end):
    # a drive that ends at midnight still belongs to the month before
    end -= timedelta(seconds=1)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start:%B %Y}"
    return f"{start:%B}–{end:%B %Y}" if start.year == end.year else f"{start:%B %Y}–{end:%B %Y}"


def read(title, text):
    data = json.loads(text)
    if data.get("setting") not in columns:
        return None
    start, end = moment(data["start"]), moment(data["end"])
    periods = [{"name": str(p["name"]), "start": moment(p["start"]), "end": moment(p["end"])} for p in data.get("periods", [])]
    kind = data["setting"]
    # redirects count in full when the drive has nothing else
    full = dict.fromkeys(columns[kind], 1) if kind == "NPP-redir" else {}
    weights = {**settings.weights, **full, **data.get("weights", {})}
    return {
        "id": title[len(settings.drives):-len("/config.json")], "name": data.get("name") or months(start, end), "config": title, "setting": kind,
        "start": start, "end": end, "periods": periods, "participants": data["participants"], "leaderboard": data["leaderboard"],
        "columns": columns[kind], "weights": weights, "twinkle": bool(data.get("twinkle")), "bot": data.get("bot", True),
        "point_awards": data.get("point_awards") or settings.point_awards, "streak_awards": data.get("streak_awards") or settings.streak_awards,
    }


def every():
    # newest first, and what is wrong with the ones that can't be read
    found, broken = [], []
    for title, text in wiki.below(settings.drives).items():
        if not title.endswith("/config.json"):
            continue
        try:
            drive = read(title, text)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            broken.append(f"{title}: {type(e).__name__} {e}")
            continue
        if drive:
            found.append(drive)
    return sorted(found, key=lambda d: d["start"], reverse=True), broken


def state(drive):
    return "upcoming" if now() < drive["start"] else "running" if now() <= drive["end"] else "ended"


def participants(title):
    # a mass message list, or a page with one user in every list line
    text = wiki.page(title) or ""
    try:
        targets = json.loads(text)["targets"]
        titles = [t["title"] for t in targets if t.get("site", "en.wikipedia.org") == "en.wikipedia.org"]
    except (ValueError, KeyError, TypeError):
        titles = []
        for line in text.splitlines():
            match = re.match(r"\s*(?:[*#:]+|\{\{\s*#target\s*:)", line)
            link = match and re.search(r"(user(?:[ _]talk)?\s*:[^\]|}#/]+)", line, re.IGNORECASE)
            short = match and re.search(r"\{\{\s*(?:user\w*|u|ping|noping)\s*\|\s*(?:1\s*=\s*)?([^|}]+)", line, re.IGNORECASE)
            if link or short:
                titles.append(link[1] if link else "User:" + short[1])
    users = []
    for name in titles:
        match = re.fullmatch(r":?user(?: talk)?\s*:([^/#]+)", wiki.clean(name), re.IGNORECASE)
        user = wiki.clean(match[1]) if match else ""
        if user and user not in users:
            users.append(user)
    return users


def twinkle(users, start, end):
    # deletion nominations made with twinkle, from the logs that it keeps in user pages
    pages = {f"User:{user}/{log}": user for user in users for log in settings.twinkle_logs}
    found = []
    for title, text in wiki.pages(pages).items():
        for line in text.splitlines():
            link = re.match(r"#\s*\[\[:?([^\]|]+)", line)
            time = signed.findall(line)
            if not link or not time or not wiki.is_article(wiki.clean(link[1])):
                continue
            try:
                time = datetime.strptime(time[-1], "%H:%M, %d %B %Y")
            except ValueError:
                continue
            if start <= time <= end:
                redirect = bool(re.search(r"WP:CSD#R\d|WP:RFD\b", line, re.IGNORECASE))
                found.append({"user": pages[title], "time": time, "kind": "Deletion tag", "redirect": redirect, "page": wiki.clean(link[1])})
    return found


def tally(drive, users, found):
    # articles and redirects have their own columns, a page counts once in a column
    rows = {u: {"user": u, "counts": dict.fromkeys(drive["columns"], 0), "periods": {p["name"]: 0 for p in drive["periods"]}} for u in users}
    points, seen = {}, set()
    for e in sorted(found, key=lambda e: e["time"]):
        column = f"Redirect {e['kind'][0].lower()}{e['kind'][1:]}" if e["redirect"] else e["kind"]
        if e["user"] not in rows or column not in drive["columns"] or (e["user"], column, e["page"]) in seen:
            continue
        seen.add((e["user"], column, e["page"]))
        row, weight = rows[e["user"]], drive["weights"][column]
        row["counts"][column] += 1
        points[e["user"]] = points.get(e["user"], 0) + weight
        for p in drive["periods"]:
            if p["start"] <= e["time"] < p["end"]:
                row["periods"][p["name"]] += weight
    result = []
    for row in rows.values():
        row["points"] = {c: round(n * drive["weights"][c], 1) for c, n in row["counts"].items()}
        row["periods"] = {name: round(n, 1) for name, n in row["periods"].items()}
        row["total"] = round(points.get(row["user"], 0), 1)
        result.append(row)
    result.sort(key=lambda r: -r["total"])
    for i, row in enumerate(result):
        same = i and result[i - 1]["total"] == row["total"]
        row["rank"] = None if row["total"] <= 0 else result[i - 1]["rank"] if same else i + 1
    return result


def count(drive):
    users = participants(drive["participants"])
    found = reviews.events(users, drive["start"], drive["end"])
    if drive["twinkle"]:
        found += twinkle(users, drive["start"], drive["end"])
    return {"updated": now(), "users": tally(drive, users, found)}


def board(drive):
    # a running drive is counted every 10 minutes, the old ones rarely change
    return cache.get(("board", repr(drive)), 600 if state(drive) == "running" else 3600, lambda: count(drive))


def sums(drive, rows):
    return {
        "total": round(sum(r["total"] for r in rows), 1),
        "counts": {c: sum(r["counts"][c] for r in rows) for c in drive["columns"]},
        "points": {c: round(sum(r["points"][c] for r in rows), 1) for c in drive["columns"]},
        "periods": {p["name"]: round(sum(r["periods"][p["name"]] for r in rows), 1) for p in drive["periods"]},
    }


def wikitext(drive, rows):
    names, right = [p["name"] for p in drive["periods"]], 'style="text-align:right;"'
    text = '{| class="wikitable sortable"\n|-\n!Rank\n!User\n!class="unsortable"|Log\n!Total\n'
    text += "".join(f"! {name}\n" for name in (*drive["columns"], *names))

    def cells(row):
        return "".join(f"| {right} | {n:.1f}\n" for n in (row["total"], *row["points"].values(), *row["periods"].values()))

    for r in rows:
        text += f'|-\n| style="text-align:center;" | {r["rank"] or "-"}\n! [[User:{r["user"]}|{r["user"]}]]\n'
        text += f'| [[Special:Log/pagetriage-curation/{r["user"]}|log]]\n{cells(r)}'
    return f'{text}|- class="sortbottom"\n! colspan="3" | Total\n{cells(sums(drive, rows))}|}}'
