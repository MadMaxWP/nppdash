# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import functools
import json
import os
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
    # 2027-01-01 or 2027-01-01T00:00:00Z
    found = datetime.fromisoformat(value)
    return found.astimezone(timezone.utc).replace(tzinfo=None) if found.tzinfo else found


def months(start, end):
    # a drive that ends at midnight still belongs to the month before
    end -= timedelta(seconds=1)
    if (start.year, start.month) == (end.year, end.month):
        return f"{start:%B %Y}"
    return f"{start:%B}–{end:%B %Y}" if start.year == end.year else f"{start:%B %Y}–{end:%B %Y}"


def weeks(start, end, first=1):
    # seven days each, the last one goes on until the end of the drive
    number = max(1, (end - start).days // 7)
    days = [start + timedelta(days=7 * i) for i in range(number)] + [end]
    return [{"name": f"Week {first + i}", "start": days[i], "end": days[i + 1]} for i in range(number)]


def read(name, data, shared):
    # a drive file only has what is different from settings.json
    unknown = set(data) - set(shared) - {"start", "end", "setting", "name", "periods"}
    if unknown:
        raise ValueError(f"{name}: unknown {', '.join(sorted(unknown))}")
    drive = {**shared, **data, "id": name, "columns": columns[data["setting"]], "start": moment(data["start"]), "end": moment(data["end"])}
    if drive["start"] >= drive["end"]:
        raise ValueError(f"{name}: it ends before it starts")
    # redirects count in full when the drive has nothing else
    full = dict.fromkeys(drive["columns"], 1) if data["setting"] == "NPP-redir" else {}
    drive["weights"] = {**shared["weights"], **full, **data.get("weights", {})}
    drive["awards"] = {**shared["awards"], **data.get("awards", {})}
    drive["name"] = data.get("name") or months(drive["start"], drive["end"])
    if "periods" in data:
        drive["periods"] = [{"name": p["name"], "start": moment(p["start"]), "end": moment(p["end"])} for p in data["periods"]]
    else:
        drive["periods"] = weeks(drive["start"], drive["end"], drive["first_week"])
    # a page name can use the ones before it
    known = {"id": name, "name": drive["name"]}
    for key, title in {**shared["pages"], **data.get("pages", {})}.items():
        known[key] = title.format(**known)
    drive["pages"] = known
    return drive


@functools.cache
def every():
    # newest first
    files = {f[:-5]: f for f in os.listdir(settings.drives) if f.endswith(".json")}
    data = {}
    for name, file in files.items():
        with open(os.path.join(settings.drives, file), encoding="utf-8") as f:
            data[name] = json.load(f)
    shared = data.pop("settings")
    return sorted((read(name, d, shared) for name, d in data.items()), key=lambda d: d["start"], reverse=True)


def config(drive):
    # the copy for the wiki, the way the configs there always looked
    def iso(value):
        return f"{value:%Y-%m-%dT%H:%M:%SZ}"
    return {
        "start": iso(drive["start"]), "end": iso(drive["end"]), "setting": drive["setting"], "leaderboard": drive["pages"]["leaderboard"],
        "participants": drive["pages"]["participants"], "periods": [{"name": p["name"], "start": iso(p["start"]), "end": iso(p["end"])} for p in drive["periods"]],
        "weights": {c: drive["weights"][c] for c in drive["columns"]}, "twinkle": drive["twinkle"], "days_after": drive["days_after"],
    }


def state(drive):
    return "upcoming" if now() < drive["start"] else "running" if now() < drive["end"] else "ended"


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


def twinkle(users, logs, start, end):
    # deletion nominations made with twinkle, from the logs that it keeps in user pages
    pages = {f"User:{user}/{log}": user for user in users for log in logs}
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
            if start <= time < end:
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
    users = participants(drive["pages"]["participants"])
    found = reviews.events(users, drive["start"], drive["end"] - timedelta(seconds=1))
    if drive["twinkle"]:
        found += twinkle(users, drive["twinkle_logs"], drive["start"], drive["end"])
    return {"updated": now(), "users": tally(drive, users, found)}


def board(drive):
    # a running drive is counted every 10 minutes, the old ones rarely change
    return cache.get(("board", drive["id"]), 600 if state(drive) == "running" else 3600, lambda: count(drive))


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
