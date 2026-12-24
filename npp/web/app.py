# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import pymysql
import requests
from flask import Flask, Response, jsonify, redirect, render_template, request, url_for
from markupsafe import Markup

from npp import awards, cache, creators, db, drives, feed, reports, reviews, settings, version, wiki
from npp.web.table import Table, plain

app = Flask(__name__)
app.json.sort_keys = False
most_rows = 1000
menu = [
    ("queue", "Queue", ()),
    ("reviewers", "Reviewers", ("inactive", "expiring", "reviewer", "fast", "unreviewed", "outcome")),
    ("creator", "Creators", ("candidates",)),
    ("drive", "Drives", ("drive_awards",)),
    ("report_during", "Reports", ("report_after", "report_rfd", "report_old", "report_worklist")),
]
reviewer_tabs = [("reviewers", "All"), ("reviewer", "One reviewer"), ("inactive", "Inactive"), ("expiring", "Rights ending")]
one_tabs = [("reviewer", "Days"), ("fast", "Fast reviews"), ("unreviewed", "Unreviewed"), ("outcome", "Deleted later")]
creator_tabs = [("creator", "One creator"), ("candidates", "Autopatrolled")]
drive_tabs = [("drive", "Leaderboard"), ("drive_awards", "Awards")]
report_tabs = [
    ("report_during", "During AfD"), ("report_after", "AfD after review"), ("report_rfd", "RfD"), ("report_old", "Old pages"), ("report_worklist", "Worklist"),
]


class Wrong(Exception):
    pass


def kept(names):
    # the form stays filled when changing the tab
    return {n: request.args[n] for n in names or () if request.args.get(n)}


@app.context_processor
def common():
    return {"cdn": settings.cdn, "repo": settings.repo, "commit": version.commit(), "menu": menu, "kept": kept}


@app.template_filter("when")
def when(value, day=False):
    # the script in base.html makes "5 minutes ago" of it
    if day:
        return f"{value:%Y-%m-%d}"
    return Markup('<time datetime="{0}T{1}Z" title="{0} {1} UTC">{0} {2}</time>').format(value.date(), f"{value:%H:%M:%S}", f"{value:%H:%M}")


@app.template_filter("wiki")
def wiki_link(title):
    return "https://en.wikipedia.org/wiki/" + requests.utils.quote(str(title).replace(" ", "_"), safe="/:")


def wants(kind):
    return request.args.get("format") == kind


def answer(title, data=None, tables=(), code=200, wikitext=None, template="page.html", **more):
    # every page is also there as json with ?format=json and its tables as wikitext with ?format=wikitext
    tables = list(tables)
    if wikitext is None and tables:
        wikitext = "\n\n".join((f"=== {t.title} ===\n" if t.title and len(tables) > 1 else "") + t.wikitext() for t in tables)
    if wants("wikitext") and wikitext is not None:
        return Response(wikitext, code, {"Access-Control-Allow-Origin": "*"}, mimetype="text/plain")
    if wants("json"):
        data = {k: plain(v) for k, v in (data or {}).items()}
        if len(tables) == 1:
            data["rows"] = tables[0].data()
        elif tables:
            data["tables"] = {t.title: t.data() for t in tables}
        resp = jsonify(data)
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp, code
    links = []
    if data is not None or tables:
        args = request.args.to_dict()
        names = [("JSON", "json")] + ([("Wikitext", "wikitext")] if wikitext is not None else [])
        links = [(name, f"{request.path}?{urlencode({**args, 'format': kind})}") for name, kind in names]
    return render_template(template, title=title, links=links, tables=tables, **more), code


def problem(code, title, text):
    if wants("json"):
        return jsonify(error=text), code, {"Access-Control-Allow-Origin": "*"}
    return render_template("page.html", title=title, tables=[], notices=[("warning", text)]), code


@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.errorhandler(Wrong)
def wrong(e):
    return problem(400, "Check the form", str(e))


@app.errorhandler(db.TooSlow)
def too_slow(e):
    return problem(503, "Took too long", "The database needed too long for this. Please try a shorter period.")


@app.errorhandler(db.Busy)
@app.errorhandler(pymysql.Error)
def database_error(e):
    app.logger.error("database: %r", e)
    return problem(503, "Try again", "The database is not answering right now. Please try again in a minute.")


@app.errorhandler(requests.RequestException)
@app.errorhandler(wiki.Problem)
def wiki_error(e):
    app.logger.error("wiki: %r", e)
    return problem(503, "Try again", "Wikipedia did not answer. Please try again in a minute.")


@app.errorhandler(404)
def not_found(e):
    return problem(404, "Not found", "There is no such page.")


@app.errorhandler(500)
def broken(e):
    return problem(500, "Something went wrong", "This page has a problem. Please report it with the link at the bottom.")


def today():
    return datetime.now(timezone.utc).date()


def number(name, default, least, most):
    value = request.args.get(name, "").strip()
    if not value:
        return default
    if not (value.isascii() and value.isdigit() and least <= int(value) <= most):
        raise Wrong(f"This has to be a number from {least} to {most:,}: {name}.")
    return int(value)


def day(name, default):
    value = request.args.get(name, "").strip()
    try:
        return date.fromisoformat(value) if value else default
    except ValueError:
        raise Wrong(f"This is not a date: {value}. Dates look like {today()}.") from None


def period(days, most):
    # first and last second of the period, and the two fields for the form
    end = day("to", today())
    try:
        start = day("from", end - timedelta(days=days - 1))
        if start > end:
            raise Wrong("The first day is after the last day.")
        if (end - start).days >= most:
            raise Wrong(f"The period can have {most} days at most.")
        first, last = datetime(start.year, start.month, start.day), datetime(end.year, end.month, end.day, 23, 59, 59)
    except OverflowError:
        raise Wrong("There are no reviews that old.") from None
    return first, last, [
        {"name": "from", "label": "From", "type": "date", "value": start}, {"name": "to", "label": "To", "type": "date", "value": end},
    ]


def user_name():
    value = wiki.clean(re.sub(r"^\s*(?:https?://en\.wikipedia\.org/wiki/)?user(?:[ _]talk)?:", "", request.args.get("user", ""), flags=re.IGNORECASE))
    return value.split("/")[0]


def user_field(name, label="User"):
    return {"name": "user", "label": label, "type": "text", "value": name, "required": True}


def cut(rows):
    # very long lists make the page slow
    return rows[:most_rows], f"Only the first {most_rows:,} of {len(rows):,}." if len(rows) > most_rows else ""


@app.route("/healthz")
def healthz():
    return "ok", 200, {"Content-Type": "text/plain", "Cache-Control": "no-store"}


@app.route("/")
def home():
    now = drives.now()
    backlog = cache.get("backlog", 300, reviews.backlog)
    last_day = cache.get("last day", 300, lambda: reviews.reviewed_since(now - timedelta(days=1)))
    last_week = cache.get("last week", 900, lambda: reviews.reviewed_since(now - timedelta(days=7)))
    latest = cache.get("latest", 30, reviews.latest)
    try:
        running = [d for d in drives.every()[0] if drives.state(d) == "running"]
    except (requests.RequestException, wiki.Problem) as e:
        # the numbers are still good without it
        app.logger.error("drives: %r", e)
        running = []
    tiles = [
        ("Unreviewed articles", backlog["articles"]["pages"], url_for("queue"), backlog["articles"]["oldest"]),
        ("Unreviewed redirects", backlog["redirects"]["pages"], url_for("queue", type="redirects"), backlog["redirects"]["oldest"]),
        ("Articles reviewed in 24 hours", last_day["articles"], None, None),
        ("Articles reviewed in 7 days", last_week["articles"], url_for("reviewers", **{"from": today() - timedelta(days=6)}), None),
    ]
    table = Table([("page", "Page", "page"), ("type", "Type", "text"), ("user", "Reviewer", "reviewer"), ("time", "Reviewed", "time")], latest, "Latest reviews")
    data = {
        "unreviewed": {k: {"pages": v["pages"], "oldest": plain(v["oldest"])} for k, v in backlog.items()},
        "reviewed_24_hours": last_day, "reviewed_7_days": last_week,
    }
    return answer("New page patrol", data, [table], tiles=tiles, running=running, template="home.html")


@app.route("/queue")
def queue():
    redirects = request.args.get("type") == "redirects"
    only, newest = request.args.get("show", ""), request.args.get("order") == "newest"
    if only != "soon" and only not in feed.filters:
        only = ""
    creator, page = user_name(), number("page", 1, 1, 1000)
    rows, more = feed.pages(redirects, only, creator, newest, page)
    options = [("", "Everything"), ("soon", "Indexed within a week"), *((k, v[0]) for k, v in feed.filters.items())]
    fields = [
        {"name": "type", "label": "Type", "type": "select", "value": "redirects" if redirects else "", "options": [("", "Articles"), ("redirects", "Redirects")]},
        {"name": "show", "label": "Show", "type": "select", "value": only, "options": options},
        {"name": "order", "label": "First", "type": "select", "value": "newest" if newest else "", "options": [("", "Oldest"), ("newest", "Newest")]},
        {"name": "user", "label": "Creator", "type": "text", "value": creator},
    ]
    args = {k: v for k, v in request.args.to_dict().items() if k not in ("page", "format")}
    pager = {
        "newer": url_for("queue", **args, page=page - 1) if page > 1 else None, "older": url_for("queue", **args, page=page + 1) if more else None, "page": page,
    }
    table = Table([("page", "Page", "page"), ("created", "Created", "time"), ("size", "Bytes", "number"), ("creator", "Creator", "creator"), ("notes", "Notes", "labels")], rows)
    return answer("Queue", {"page": page, "more": more}, [table], fields=fields, pager=pager, intro=f"Pages waiting for a review. Search engines can show an article after {settings.index_days} days without one.")


@app.route("/reviewers")
def reviewers():
    start, end, fields = period(30, 62)
    rows = cache.get(("reviewers", start, end), 900, lambda: reviews.by_reviewer(start, end))
    rows = [{"rank": i, **r} for i, r in enumerate(rows, 1)]
    table = Table([
        ("rank", "Rank", "number"), ("user", "User", "reviewer"), ("articles", "Articles", "number"), ("redirects", "Redirects", "number"),
        ("tagged", "Deletion tags", "number"), ("days", "Active days", "number"),
    ], rows)
    return answer("Reviewers", {"from": start, "to": end}, [table], fields=fields, tabs=reviewer_tabs, intro="From the page curation log. A page counts once per reviewer.")


@app.route("/reviewers/inactive")
def inactive():
    days = number("days", 180, 30, 3650)

    def make():
        people = reviews.holders()
        last = reviews.last_reviews([p["actor"] for p in people])
        return [{"user": p["user"], "last": last.get(p["actor"]), "until": p["until"]} for p in people]
    people = cache.get("holders", 3600, make)
    before = drives.now() - timedelta(days=days)
    rows = sorted((p for p in people if not p["last"] or p["last"] < before), key=lambda p: (p["last"] or datetime.min, p["user"]))
    table = Table([("user", "User", "reviewer"), ("last", "Last review", "time"), ("until", "Right ends", "time")], rows, f"{len(rows):,} of {len(people):,} reviewers")
    fields = [{"name": "days", "label": "Days without a review", "type": "number", "value": days, "min": 30, "max": 3650}]
    return answer("Inactive reviewers", {"days": days, "reviewers": len(people)}, [table], fields=fields, tabs=reviewer_tabs)


@app.route("/reviewers/expiring")
def expiring():
    people = [p for p in cache.get("rights", 900, reviews.holders) if p["until"]]
    people.sort(key=lambda p: p["until"])
    since = drives.now() - timedelta(days=90)

    def make():
        return {u: sum(e["kind"] == "Patrol" and not e["redirect"] for e in found) for u, found in group(reviews.events([p["user"] for p in people], since, drives.now())).items()}
    counts = cache.get("rights reviews", 900, make) if people else {}
    rows = [{**p, "reviews": counts.get(p["user"], 0)} for p in people]
    table = Table([("user", "User", "reviewer"), ("until", "Right ends", "time"), ("reviews", "Articles reviewed in 90 days", "number")], rows, empty="Nobody has the right for a limited time.")
    return answer("Rights ending", {}, [table], tabs=reviewer_tabs, intro="Reviewers who have the right for a limited time.")


def group(found):
    users = {}
    for e in found:
        users.setdefault(e["user"], []).append(e)
    return users


def one_reviewer(title, make, extra=(), intro="", **values):
    # the four pages about a reviewer have the same form
    user = user_name()
    start, end, fields = period(30, 366)
    page = {"fields": [user_field(user, "Reviewer"), *fields, *extra], "tabs": reviewer_tabs, "tab": "reviewer", "pills": one_tabs, "keep": ("user", "from", "to"), "intro": intro}
    data = {"user": user, "from": start, "to": end, **values}
    if not user:
        return answer(title, None, **page)
    found = cache.get(("events", user, start, end), 300, lambda: reviews.events([user], start, end))
    tables, notices = make(found)
    return answer(title, data, tables, **page, notices=notices, about=user)


@app.route("/reviewer")
def reviewer():
    def make(found):
        days, names = {}, {"Patrol": "articles", "Deletion tag": "tagged", "Draftify": "drafts", "Unreview": "unreviewed"}
        for e in found:
            row = days.setdefault(e["time"].date(), dict.fromkeys(("articles", "redirects", "tagged", "drafts", "unreviewed"), 0))
            row["redirects" if e["kind"] == "Patrol" and e["redirect"] else names[e["kind"]]] += 1
        columns = [("articles", "Articles", "number"), ("redirects", "Redirects", "number"), ("tagged", "Deletion tags", "number"), ("drafts", "Draftified", "number"), ("unreviewed", "Unreviewed", "number")]
        rows = [{"day": str(d), **days[d]} for d in sorted(days, reverse=True)]
        total = {key: sum(r[key] for r in rows) for key, _, _ in columns}
        return [Table(columns, [total] if rows else [], "Total"), Table([("day", "Day", "text"), *columns], rows, "By day")], []
    return one_reviewer("Reviewer", make)


@app.route("/reviewer/fast")
def fast():
    seconds = number("seconds", 60, 1, 3600)

    def make(found):
        rows, last = [], None
        for e in found:
            if e["kind"] != "Patrol" or e["redirect"]:
                continue
            gap = int((e["time"] - last).total_seconds()) if last else None
            if gap is not None and gap < seconds:
                rows.append({"page": e["page"], "reviewed": e["time"], "gap": gap})
            last = e["time"]
        rows, note = cut(rows)
        state = reviews.status([r["page"] for r in rows]) if rows else {}
        rows = [{**r, "status": state[r["page"]]} for r in rows]
        everything = sum(e["kind"] == "Patrol" and not e["redirect"] for e in found)
        columns = [("page", "Page", "page"), ("reviewed", "Reviewed", "time"), ("gap", "Seconds since the one before", "number"), ("status", "Status now", "status")]
        return [Table(columns, rows, f"{len(rows):,} of {everything:,} article reviews", note=note)], []
    extra = [{"name": "seconds", "label": "Less than this many seconds", "type": "number", "value": seconds, "min": 1, "max": 3600}]
    return one_reviewer("Fast reviews", make, extra, "Articles reviewed shortly after the one before.", seconds=seconds)


@app.route("/reviewer/unreviewed")
def unreviewed():
    def make(found):
        rows = [{"page": e["page"], "time": e["time"], "type": "Redirect" if e["redirect"] else "Article"} for e in reversed(found) if e["kind"] == "Unreview"]
        rows, note = cut(rows)
        state = reviews.status([r["page"] for r in rows]) if rows else {}
        rows = [{**r, "status": state[r["page"]]} for r in rows]
        return [Table([("page", "Page", "page"), ("type", "Type", "text"), ("time", "Marked as unreviewed", "time"), ("status", "Status now", "status")], rows, note=note)], []
    return one_reviewer("Unreviewed", make, intro="Pages this user marked as unreviewed.")


outcome_columns = [
    ("page", "Page", "page"), ("reviewer", "Reviewer", "reviewer"), ("reviewed", "Reviewed", "time"), ("afd", "Discussion", "page"),
    ("nominated", "Nominated", "time"), ("nominator", "Nominator", "user"), ("deleted", "Deleted", "time"),
]


@app.route("/reviewer/outcome")
def outcome():
    def make(found):
        rows = reports.later_gone([e for e in found if e["kind"] == "Patrol" and not e["redirect"]])
        rows, note = cut(rows)
        return [Table([c for c in outcome_columns if c[0] != "reviewer"], rows, note=note)], []
    return one_reviewer("Deleted later", make, intro="Articles that were nominated for deletion or deleted after this user reviewed them.")


@app.route("/creator")
def creator():
    user = user_name()
    start, end, fields = period(365, 3660)
    page = {"fields": [user_field(user, "Creator"), *fields], "tabs": creator_tabs, "intro": "Articles, redirects and drafts by one user, from the creation log."}
    if not user:
        return answer("Creator", None, **page)
    who = cache.get(("user", user), 600, lambda: creators.user(user))
    if not who:
        return answer("Creator", {"user": user, "error": "no such user"}, **page, notices=[("warning", f"There is no user {user}.")])
    rows = cache.get(("creator", user, start, end), 300, lambda: creators.pages(user, start, end))
    order = ("Reviewed", "Unreviewed", "Redirect", "Draft", "Deleted", "Moved away")
    counts = {name: sum(r["status"] == name for r in rows) for name in order}
    first, note = cut(rows)
    tables = [
        Table([(k, k, "number") for k in order], [counts], "Total"),
        Table([("page", "Page", "page"), ("status", "Status", "status"), ("created", "Created", "time"), ("size", "Bytes", "number")], first, "Pages", note=note),
    ]
    return answer("Creator", {**who, "from": start, "to": end}, tables, **page, about=user, who=who)


@app.route("/creators")
def candidates():
    start, end, fields = period(30, 92)
    least = number("articles", 10, 3, 1000)
    rows = cache.get(("candidates", start, end, least), 3600, lambda: creators.candidates(start, end, least))
    fields.append({"name": "articles", "label": "At least this many articles", "type": "number", "value": least, "min": 3, "max": 1000})
    table = Table([("user", "User", "creator"), ("articles", "Articles", "number"), ("unreviewed", "Still unreviewed", "number"), ("deleted", "Deleted", "number")], rows)
    return answer("Autopatrolled candidates", {"from": start, "to": end, "articles": least}, [table], fields=fields, tabs=creator_tabs, intro="Users without autopatrolled who made the most articles.")


def pick_drive():
    found, broken = drives.every()
    for text in broken:
        app.logger.error("drive: %s", text)
    wanted = request.args.get("drive", "")
    chosen = next((d for d in found if d["id"] == wanted), None)
    if wanted and not chosen:
        raise Wrong("There is no such drive.")
    # without a link to one it's the newest that has started
    chosen = chosen or next((d for d in found if drives.state(d) != "upcoming"), found[0] if found else None)
    fields = [{"name": "drive", "label": "Drive", "type": "select", "value": chosen["id"], "options": [(d["id"], d["name"]) for d in found]}] if chosen else []
    page = {"fields": fields, "tabs": drive_tabs, "keep": ("drive",), "drive": chosen, "notices": [], "state": drives.state(chosen) if chosen else None}
    if broken:
        page["notices"].append(("warning", f"The settings of {len(broken)} drive{'' if len(broken) == 1 else 's'} can't be read: {'; '.join(broken)}"))
    if not chosen:
        page["notices"].append(("info", "There is no drive yet."))
        return None, page, {"drive": None}
    data = {"drive": chosen["id"], "name": chosen["name"], "state": page["state"], "start": chosen["start"], "end": chosen["end"]}
    if page["state"] == "upcoming":
        page["notices"].append(("info", f"This drive starts on {chosen['start']:%Y-%m-%d}."))
        return None, page, data
    return chosen, page, data


@app.route("/drive")
def drive():
    chosen, page, data = pick_drive()
    title = f"{page['drive']['name']} drive" if page["drive"] else "Drives"
    if not chosen:
        return answer(title, data, **page)
    found = drives.board(chosen)
    rows, total = found["users"], drives.sums(chosen, found["users"])
    data.update(updated=found["updated"], totals=total, users=rows)
    return answer(title, data, wikitext=drives.wikitext(chosen, rows), template="drive.html", **page, rows=rows, total=total, updated=found["updated"])


@app.route("/drive/awards")
def drive_awards():
    chosen, page, data = pick_drive()
    title = f"{page['drive']['name']} awards" if page["drive"] else "Awards"
    if not chosen:
        return answer(title, data, **page)
    found = awards.winners(chosen, drives.board(chosen)["users"])
    sent = awards.sent(found) if request.args.get("check") else None
    data["users"] = [{**w, "awards": [{**a, **({"sent": sent[w["user"]][i]} if sent else {})} for i, a in enumerate(w["awards"])]} for w in found]
    if page["state"] == "running":
        page["notices"].append(("warning", "The drive is still running, so this can change."))
    return answer(title, data, wikitext=awards.wikitext(found), template="awards.html", **page, winners=found, sent=sent)


@app.route("/reports")
def old_reports():
    return redirect(url_for("report_during"))


@app.route("/reports/during-afd")
def report_during():
    start, end, fields = period(14, 62)
    rows, note = cut(cache.get(("during", start, end), 1800, lambda: reports.during_afd(start, end)))
    table = Table([
        ("page", "Page", "page"), ("afd", "Discussion", "page"), ("nominated", "Nominated", "time"), ("nominator", "Nominator", "user"),
        ("reviewed", "Reviewed", "time"), ("reviewer", "Reviewer", "reviewer"),
    ], rows, note=note)
    return answer("Reviewed during AfD", {"from": start, "to": end}, [table], fields=fields, tabs=report_tabs, intro="Articles that somebody other than the nominator reviewed while the deletion discussion was open.")


@app.route("/reports/after-review")
def report_after():
    start, end, fields = period(14, 62)
    rows, note = cut(cache.get(("after", start, end), 1800, lambda: reports.after_review(start, end)))
    return answer("AfD after review", {"from": start, "to": end}, [Table(outcome_columns, rows, note=note)], fields=fields, tabs=report_tabs, intro="Articles reviewed in this period that were nominated for deletion later.")


@app.route("/reports/rfd")
def report_rfd():
    chosen = day("day", today() - timedelta(days=1))
    title, rows = cache.get(("rfd", chosen), 900, lambda: reports.at_rfd(chosen))
    page = {"fields": [{"name": "day", "label": "Day", "type": "date", "value": chosen}], "tabs": report_tabs, "intro": "Who reviewed the redirects that were nominated on this day.", "source": title}
    if rows is None:
        return answer("Redirects for discussion", {"day": str(chosen), "log": None}, **page, notices=[("info", "There is no log for this day.")])
    return answer("Redirects for discussion", {"day": str(chosen), "log": title}, [Table([("page", "Redirect", "page"), ("reviewer", "Reviewer", "reviewer"), ("reviewed", "Reviewed", "time")], rows)], **page)


@app.route("/reports/old-pages")
def report_old():
    start, end, fields = period(30, 62)
    days = number("days", 40, 1, 5000)
    found = drives.every()[0]
    chosen = next((d for d in found if d["id"] == request.args.get("drive", "")), None)
    users = set(cache.get(("participants", chosen["participants"]), 600, lambda: drives.participants(chosen["participants"]))) if chosen else None
    rows = cache.get(("old", start, end, days), 1800, lambda: reports.old_pages(start, end, days))
    rows = [r for r in rows if users is None or r["user"] in users]
    fields += [
        {"name": "days", "label": "Age in days", "type": "number", "value": days, "min": 1, "max": 5000},
        {"name": "drive", "label": "Users", "type": "select", "value": chosen["id"] if chosen else "", "options": [("", "Everyone"), *((d["id"], f"{d['name']} drive") for d in found)]},
    ]
    table = Table([("user", "User", "reviewer"), ("reviews", "Reviews", "number"), ("oldest", "Oldest, in days", "number")], rows)
    return answer("Reviews of old pages", {"from": start, "to": end, "days": days, "drive": chosen["id"] if chosen else None}, [table], fields=fields, tabs=report_tabs, intro="Articles that were at least this old when they were reviewed.")


@app.route("/reports/worklist")
def report_worklist():
    title = wiki.clean(request.args.get("title", ""))
    page = {
        "fields": [{"name": "title", "label": "Page on Wikipedia", "type": "text", "value": title, "required": True, "placeholder": "Wikipedia:..."}], "tabs": report_tabs,
        "intro": "Give a page with a list or table of articles or redirects. The wikitext has the same page without the ones that don't need a review any more.",
    }
    if not title:
        return answer("Worklist", None, **page)
    rows, text = reports.worklist(title)
    if rows is None:
        return answer("Worklist", {"title": title, "error": "no such page"}, **page, notices=[("warning", f"There is no page {title}.")])
    waiting = sum(r["status"] == "Unreviewed" for r in rows)
    first, note = cut(rows)
    table = Table([("page", "Page", "page"), ("status", "Status", "status")], first, f"{waiting:,} of {len(rows):,} still wait for a review", note=note)
    return answer("Worklist", {"title": title, "waiting": waiting}, [table], wikitext=text, **page, source=title)


if __name__ == "__main__":
    app.run()
