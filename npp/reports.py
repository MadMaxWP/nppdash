# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import re

from npp import db, reviews, settings, wiki

no_redirect = re.compile(r"\{\{\s*no redirect\s*\|\s*(?:1\s*=\s*)?([^}|]+)", re.IGNORECASE)


def during_afd(start, end):
    # reviewed by somebody else while the deletion discussion was open
    found = reviews.all_reviews(start, end)
    talks = reviews.discussions({r["page"] for r in found})
    rows = []
    for r in found:
        before = [d for d in talks.get(r["page"], []) if d["time"] < r["time"]]
        if before and before[-1]["user"] != r["user"]:
            rows.append({"page": r["page"], "afd": before[-1]["page"], "nominated": before[-1]["time"], "nominator": before[-1]["user"], "reviewed": r["time"], "reviewer": r["user"]})
    texts = wiki.pages({r["afd"] for r in rows})
    open_then = []
    for r in rows:
        end_of_it = reviews.closed(texts.get(r["afd"]))
        if not end_of_it or r["reviewed"] < end_of_it:
            open_then.append(r)
    return sorted(open_then, key=lambda r: r["reviewed"], reverse=True)


def later_gone(found, only_afd=False):
    # what happened to these pages after the review
    titles = {r["page"] for r in found}
    talks = reviews.discussions(titles)
    gone, rows = reviews.deletions(talks if only_afd else titles), []
    for r in found:
        afd = next((d for d in talks.get(r["page"], []) if d["time"] > r["time"]), None)
        deleted = next((t for t in gone.get(r["page"], []) if t > r["time"]), None)
        if afd or deleted:
            rows.append({
                "page": r["page"], "reviewer": r["user"], "reviewed": r["time"], "afd": afd and afd["page"], "nominated": afd and afd["time"],
                "nominator": afd and afd["user"], "deleted": deleted,
            })
    return sorted(rows, key=lambda r: r["reviewed"], reverse=True)


def after_review(start, end):
    return [r for r in later_gone(reviews.all_reviews(start, end), only_afd=True) if r["afd"] and r["nominator"] != r["reviewer"]]


def at_rfd(day):
    # who reviewed the redirects that were nominated on this day
    title = settings.rfd_log.format(year=day.year, month=f"{day:%B}", day=day.day)
    text = wiki.page(title)
    if text is None:
        return title, None
    names = list(dict.fromkeys(wiki.clean(n) for n in no_redirect.findall(text)))
    rows = []
    for part in db.parts([wiki.key(n) for n in names if wiki.is_article(n)]):
        rows += db.query(
            """
            SELECT log_title AS page, MIN(log_timestamp) AS time, actor_name AS user
            FROM logging_logindex JOIN actor_logging ON actor_id = log_actor
            WHERE log_namespace = 0 AND log_title IN %s
              AND ((log_type = 'pagetriage-curation' AND log_action IN %s) OR (log_type = 'patrol' AND log_action = 'patrol'))
            GROUP BY log_title, log_actor
            """, (part, reviews.reviewed), slow=True,
        )
    order = {n: i for i, n in enumerate(names)}
    found = [{"page": reviews.show(r["page"]), "reviewer": r["user"], "reviewed": reviews.when(r["time"])} for r in rows]
    return title, sorted(found, key=lambda r: (order.get(r["page"], 0), r["reviewed"]))


def old_pages(start, end, days):
    # reviews of articles that were at least this old
    rows = db.query(
        """
        SELECT actor_name AS user, COUNT(DISTINCT page_id) AS reviews, MAX(DATEDIFF(log_timestamp, rev_timestamp)) AS oldest
        FROM logging_logindex JOIN actor_logging ON actor_id = log_actor
        JOIN page ON page_namespace = 0 AND page_title = log_title
        JOIN revision ON rev_page = page_id AND rev_parent_id = 0
        WHERE log_type = 'pagetriage-curation' AND log_action IN ('reviewed', 'reviewed-article') AND log_namespace = 0
          AND log_timestamp BETWEEN %s AND %s AND rev_timestamp <= DATE_FORMAT(log_timestamp - INTERVAL %s DAY, '%%Y%%m%%d%%H%%i%%S')
        GROUP BY log_actor
        """, (reviews.stamp(start), reviews.stamp(end), days), slow=True,
    )
    return sorted(rows, key=lambda r: (-r["reviews"], r["user"]))


def blocks(text):
    # rows of tables and list lines, everything else stays as it is
    lines, block, kind = text.split("\n"), [], None
    for line in lines:
        if kind == "row" and not line.startswith(("|-", "|}")) or kind == "item" and re.match(r"[*#]+[*#:]", line):
            block.append(line)
            continue
        if block:
            yield kind, "\n".join(block)
        block, kind = [line], "row" if line.startswith("|-") else "item" if re.match(r"[*#](?![*#:])", line) else None
    if block:
        yield kind, "\n".join(block)


def worklist(title):
    # which pages of a list on the wiki are still in the queue, and the list without the others
    text = wiki.page(title)
    if text is None:
        return None, ""
    parts = []
    for kind, block in blocks(text):
        page = None
        if kind and not re.search(r"^!", block, re.MULTILINE):
            links = (wiki.clean(x) for x in re.findall(r"\[\[([^\]|]+)", block))
            page = next((x for x in links if wiki.is_article(x)), None)
        parts.append((page, block))
    state = reviews.status({p for p, _ in parts if p})
    rows = [{"page": p, "status": state[p]} for p in dict.fromkeys(p for p, _ in parts if p)]
    return rows, "\n".join(block for p, block in parts if not p or state[p] == "Unreviewed")
