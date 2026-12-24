# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import re
from datetime import datetime

from npp import db, settings, wiki

# "reviewed" was split into article and redirect in november 2023
reviewed = ("reviewed", "reviewed-article", "reviewed-redirect")
unreviewed = ("unreviewed", "unreviewed-article", "unreviewed-redirect")

# deletion tags that are only for redirects
redirect_tag = re.compile(r"db-r(2|3|edirnone)$|rfd|\[\[Wikipedia:Redirects for discussion", re.IGNORECASE)


def when(value):
    return datetime.strptime(value, "%Y%m%d%H%M%S") if value else None


def stamp(value):
    return f"{value:%Y%m%d%H%M%S}"


def show(title):
    return title.replace("_", " ")


def strings(params):
    # log parameters are serialized by php, only the texts in them matter here
    return re.findall(r's:\d+:"(.*?)";', params or "", re.DOTALL)


def user_ids(names):
    found = {}
    for part in db.parts({wiki.clean(n) for n in names}):
        for row in db.query("SELECT actor_id, actor_name FROM actor WHERE actor_name IN %s", (part,)):
            found[row["actor_id"]] = row["actor_name"]
    return found


def new_redirects(ids):
    # pages that are deleted now and were made as a redirect
    found = set()
    for part in db.parts(ids):
        rows = db.query(
            "SELECT log_page FROM logging_logindex JOIN change_tag ON ct_log_id = log_id JOIN change_tag_def ON ctd_id = ct_tag_id "
            "WHERE log_page IN %s AND log_type = 'create' AND ctd_name = 'mw-new-redirect'", (part,), slow=True,
        )
        found.update(row["log_page"] for row in rows)
    return found


def events(names, start, end):
    # everything these users did as reviewers: Patrol, Deletion tag, Draftify and Unreview, oldest first
    users, rows = user_ids(names), []
    for part in db.parts(users, 100):
        rows += db.query(
            """
            SELECT log_id, log_actor, log_timestamp, log_type, log_action, log_title, log_page, log_params, page_is_redirect
            FROM logging_userindex LEFT JOIN page ON page_id = log_page
            WHERE log_actor IN %s AND log_type IN ('pagetriage-curation', 'patrol', 'move')
              AND log_timestamp BETWEEN %s AND %s AND log_namespace = 0
              AND log_action IN %s
            """,
            (part, stamp(start), stamp(end), (*reviewed, *unreviewed, "delete", "patrol", "move", "move_redir")), slow=True,
        )
    rows.sort(key=lambda r: (r["log_timestamp"], r["log_id"]))
    unknown = {r["log_page"] for r in rows if r["log_type"] == "patrol" and r["page_is_redirect"] is None and r["log_page"]}
    made_as_redirect = new_redirects(unknown) if unknown else set()
    curated = {(r["log_actor"], r["log_title"]) for r in rows if r["log_type"] == "pagetriage-curation" and r["log_action"] in reviewed}
    found, seen = [], set()
    for r in rows:
        action, redirect = r["log_action"], bool(r["page_is_redirect"])
        if r["log_type"] == "move":
            target = next((s for s in strings(r["log_params"]) if s.startswith("Draft:")), "")
            if not target or target.startswith("Draft:Move/"):
                continue
            kind, redirect = "Draftify", False
        elif action in unreviewed:
            kind, redirect = "Unreview", redirect if action == "unreviewed" else action.endswith("redirect")
        elif action == "delete":
            kind, redirect = "Deletion tag", any(redirect_tag.match(s) for s in strings(r["log_params"]))
        else:
            kind = "Patrol"
            if r["log_type"] == "patrol":
                # most reviews are in both logs, the page curation log knows better what it was
                if (r["log_actor"], r["log_title"]) in curated:
                    continue
                redirect = redirect or r["log_page"] in made_as_redirect
            elif action != "reviewed":
                redirect = action == "reviewed-redirect"
        # doing the same thing to a page again is no new review
        same = (r["log_actor"], kind, redirect, r["log_title"])
        if kind != "Unreview" and same in seen:
            continue
        seen.add(same)
        found.append({
            "user": users[r["log_actor"]], "time": when(r["log_timestamp"]), "kind": kind, "redirect": redirect,
            "page": show(r["log_title"]), "id": r["log_page"],
        })
    return found


def all_reviews(start, end):
    # reviews of articles by everyone, each page once per user
    rows = db.query(
        """
        SELECT actor_name AS user, MIN(log_timestamp) AS time, log_title AS page, log_page AS id
        FROM logging_logindex JOIN actor_logging ON actor_id = log_actor
        WHERE log_type = 'pagetriage-curation' AND log_action IN ('reviewed', 'reviewed-article')
          AND log_timestamp BETWEEN %s AND %s AND log_namespace = 0
        GROUP BY log_actor, log_title
        """,
        (stamp(start), stamp(end)), slow=True,
    )
    return [{**r, "time": when(r["time"]), "page": show(r["page"])} for r in rows]


def latest(number=20):
    rows = db.query(
        """
        SELECT actor_name AS user, log_timestamp AS time, log_action AS action, log_title AS page
        FROM logging_logindex JOIN actor_logging ON actor_id = log_actor
        WHERE log_type = 'pagetriage-curation' AND log_action IN %s AND log_namespace = 0
        ORDER BY log_timestamp DESC LIMIT %s
        """, (reviewed, number),
    )
    return [{"time": when(r["time"]), "page": show(r["page"]), "type": "Redirect" if r["action"] == "reviewed-redirect" else "Article", "user": r["user"]} for r in rows]


def backlog():
    rows = db.query(
        "SELECT page_is_redirect AS redirect, COUNT(*) AS pages, MIN(ptrp_created) AS oldest "
        "FROM pagetriage_page JOIN page ON page_id = ptrp_page_id "
        "WHERE ptrp_reviewed = 0 AND page_namespace = 0 GROUP BY page_is_redirect"
    )
    found = {bool(r["redirect"]): r for r in rows}
    return {name: {"pages": found.get(k, {}).get("pages", 0), "oldest": when(found.get(k, {}).get("oldest"))} for k, name in ((False, "articles"), (True, "redirects"))}


def reviewed_since(start):
    rows = db.query(
        "SELECT log_action = 'reviewed-redirect' AS redirect, COUNT(DISTINCT log_title) AS pages FROM logging_logindex "
        "WHERE log_type = 'pagetriage-curation' AND log_action IN %s AND log_timestamp >= %s AND log_namespace = 0 GROUP BY redirect",
        (reviewed, stamp(start)),
    )
    found = {bool(r["redirect"]): r["pages"] for r in rows}
    return {"articles": found.get(False, 0), "redirects": found.get(True, 0)}


def by_reviewer(start, end):
    rows = db.query(
        """
        SELECT actor_name AS user, COUNT(DISTINCT IF(log_action IN ('reviewed', 'reviewed-article'), log_title, NULL)) AS articles,
          COUNT(DISTINCT IF(log_action = 'reviewed-redirect', log_title, NULL)) AS redirects,
          COUNT(DISTINCT IF(log_action = 'delete', log_title, NULL)) AS tagged, COUNT(DISTINCT LEFT(log_timestamp, 8)) AS days
        FROM logging_userindex JOIN actor_logging ON actor_id = log_actor
        WHERE log_type = 'pagetriage-curation' AND log_action IN %s AND log_timestamp BETWEEN %s AND %s AND log_namespace = 0
        GROUP BY log_actor
        """, ((*reviewed, "delete"), stamp(start), stamp(end)), slow=True,
    )
    return sorted(rows, key=lambda r: (-r["articles"], -r["redirects"], r["user"]))


def holders():
    # the new page reviewer right is called patroller
    rows = db.query(
        "SELECT user_name AS user, actor_id AS actor, ug_expiry AS until FROM user_groups "
        "JOIN user ON user_id = ug_user JOIN actor ON actor_user = ug_user WHERE ug_group = 'patroller'"
    )
    return [{**r, "until": when(r["until"])} for r in rows]


def last_reviews(actors):
    found = {}
    for part in db.parts(actors, 200):
        rows = db.query(
            """
            SELECT actor_id AS actor, (
              SELECT log_timestamp FROM logging_userindex
              WHERE log_actor = actor_id AND log_type = 'pagetriage-curation' AND log_action IN %s
              ORDER BY log_timestamp DESC LIMIT 1
            ) AS time
            FROM actor WHERE actor_id IN %s
            """, (reviewed, part), slow=True,
        )
        found.update({r["actor"]: when(r["time"]) for r in rows})
    return found


def status(titles):
    # what a page is right now: in the queue, reviewed or gone
    found = {}
    for part in db.parts({wiki.key(t) for t in titles}):
        rows = db.query(
            "SELECT page_title AS page, page_is_redirect AS redirect, ptrp_reviewed AS reviewed FROM page "
            "LEFT JOIN pagetriage_page ON ptrp_page_id = page_id WHERE page_namespace = 0 AND page_title IN %s", (part,),
        )
        for r in rows:
            found[show(r["page"])] = "Unreviewed" if r["reviewed"] == 0 else "Redirect" if r["redirect"] else "Reviewed"
    return {t: found.get(wiki.clean(t), "Deleted") for t in titles}


def nominations(names):
    # first edit of these discussion pages. names has the title of each page with its article
    found = {}
    for part in db.parts(names):
        rows = db.query(
            """
            SELECT page_title AS page, rev_timestamp AS time, actor_name AS user
            FROM page JOIN revision ON rev_page = page_id AND rev_parent_id = 0 LEFT JOIN actor_revision ON actor_id = rev_actor
            WHERE page_namespace = 4 AND page_title IN %s ORDER BY rev_timestamp DESC
            """, (part,), slow=True,
        )
        for r in rows:
            # an imported or merged page has more than one first edit, the oldest comes last
            found.setdefault(names[r["page"]], {})[r["page"]] = {"page": "Wikipedia:" + show(r["page"]), "time": when(r["time"]), "user": r["user"]}
    return found


def discussions(titles):
    # articles for deletion pages of these articles, the later ones have a number
    found = nominations({wiki.key(settings.afd + t): t for t in titles})
    more = nominations({wiki.key(f"{settings.afd}{t} ({n} nomination)"): t for t in found for n in ("2nd", "3rd", "4th", "5th")})
    return {t: sorted([*d.values(), *more.get(t, {}).values()], key=lambda x: x["time"]) for t, d in found.items()}


def deletions(titles):
    found = {}
    for part in db.parts({wiki.key(t) for t in titles}):
        rows = db.query(
            "SELECT log_title AS page, log_timestamp AS time FROM logging_logindex "
            "WHERE log_namespace = 0 AND log_title IN %s AND log_type = 'delete' AND log_action = 'delete' ORDER BY log_timestamp", (part,), slow=True,
        )
        for r in rows:
            found.setdefault(show(r["page"]), []).append(when(r["time"]))
    return found


def closed(text):
    # when a deletion discussion was closed, from the first signature after the result
    match = re.search(r"The result was.*?(\d\d:\d\d, \d{1,2} [A-Z][a-z]+ \d{4}) \(UTC\)", text or "", re.DOTALL)
    try:
        return datetime.strptime(match[1], "%H:%M, %d %B %Y") if match else None
    except ValueError:
        return None
