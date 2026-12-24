# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
from datetime import datetime, timedelta, timezone

from npp import cache, db, reviews, settings

per_page = 50
# name in the link, name on the page, tags of the feed with the value to look for
filters = {
    "unreferenced": ("No references", {"reference": "0"}),
    "orphan": ("Orphans", {"linkcount": "0"}),
    "uncategorized": ("No categories", {"category_count": "0"}),
    "copyvio": ("Possible copyright problem", {"copyvio": None}),
    "recreated": ("Deleted before", {"recreated": "1"}),
    "newcomer": ("New editors", {"user_autoconfirmed": "0"}),
    "blocked": ("Blocked creators", {"user_block_status": "1"}),
    "nominated": ("Nominated for deletion", {"afd_status": "1", "csd_status": "1", "prod_status": "1", "blp_prod_status": "1"}),
}
notes = [
    ("afd_status", "1", "AfD"), ("csd_status", "1", "CSD"), ("prod_status", "1", "PROD"), ("blp_prod_status", "1", "BLP PROD"),
    ("copyvio", None, "Copyvio?"), ("recreated", "1", "Deleted before"), ("reference", "0", "No references"),
    ("category_count", "0", "No categories"), ("linkcount", "0", "Orphan"), ("user_autoconfirmed", "0", "New editor"), ("user_block_status", "1", "Blocked"),
]


def tags():
    return cache.get("tags", 86400, lambda: {r["ptrt_tag_name"]: r["ptrt_tag_id"] for r in db.query("SELECT ptrt_tag_id, ptrt_tag_name FROM pagetriage_tags")})


def has(value, wanted):
    return bool(value) if wanted is None else value == wanted


def pages(redirects=False, only="", creator="", newest=False, number=1):
    ids, where, values = tags(), "", []
    if only == "soon":
        # a week or less until search engines can show them
        now = datetime.now(timezone.utc)
        where += " AND ptrp_created BETWEEN %s AND %s"
        values += [reviews.stamp(now - timedelta(days=settings.index_days)), reviews.stamp(now - timedelta(days=settings.index_days - 7))]
    elif only in filters:
        # a tag that the wiki doesn't have matches nothing
        any_of = []
        for tag, wanted in filters[only][1].items():
            any_of.append("(ptrpt_tag_id = %s AND ptrpt_value " + ("<> ''" if wanted is None else "= %s") + ")")
            values += [ids.get(tag, 0)] + ([] if wanted is None else [wanted])
        where += f" AND EXISTS (SELECT 1 FROM pagetriage_page_tags WHERE ptrpt_page_id = ptrp_page_id AND ({' OR '.join(any_of)}))"
    if creator:
        where += " AND ptrp_page_id IN (SELECT ptrpt_page_id FROM pagetriage_page_tags WHERE ptrpt_tag_id = %s AND ptrpt_value = %s)"
        values += [ids.get("user_name", 0), creator]
    order = "DESC" if newest else "ASC"
    rows = db.query(
        f"SELECT page_id AS id, page_title AS page, ptrp_created AS created, page_len AS size FROM pagetriage_page JOIN page ON page_id = ptrp_page_id "
        f"WHERE ptrp_reviewed = 0 AND page_namespace = 0 AND page_is_redirect = %s{where} "
        f"ORDER BY ptrp_created {order}, ptrp_page_id {order} LIMIT %s OFFSET %s",
        (int(redirects), *values, per_page + 1, (number - 1) * per_page),
    )
    more, rows = len(rows) > per_page, rows[:per_page]
    if not rows:
        return [], False
    names = {v: k for k, v in ids.items()}
    numbers = [r["id"] for r in rows]
    details = {}
    for t in db.query("SELECT ptrpt_page_id AS id, ptrpt_tag_id AS tag, ptrpt_value AS value FROM pagetriage_page_tags WHERE ptrpt_page_id IN %s", (numbers,)):
        details.setdefault(t["id"], {})[names.get(t["tag"])] = t["value"]
    # the tags still have the name when it is hidden on the wiki
    hidden = {r["rev_page"] for r in db.query("SELECT rev_page FROM revision WHERE rev_page IN %s AND rev_parent_id = 0 AND rev_deleted & 4", (numbers,))}
    found = []
    for r in rows:
        d = details.get(r["id"], {})
        wanted = [name for tag, value, name in notes if tag in d and has(d[tag], value)]
        if redirects:
            wanted = [n for n in wanted if n not in ("No references", "No categories", "Orphan")]
        found.append({
            "page": reviews.show(r["page"]), "about": "" if redirects else (d.get("snippet") or "").strip(), "created": reviews.when(r["created"]),
            "size": r["size"], "creator": None if r["id"] in hidden else d.get("user_name"), "notes": wanted,
        })
    return found, more
