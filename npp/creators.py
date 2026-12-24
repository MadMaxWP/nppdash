# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
from npp import db, reviews


def user(name):
    rows = db.query(
        "SELECT user_name AS user, user_editcount AS edits, user_registration AS registered, "
        "(SELECT GROUP_CONCAT(ug_group ORDER BY ug_group SEPARATOR ', ') FROM user_groups WHERE ug_user = user_id) AS rights "
        "FROM user WHERE user_name = %s", (name,),
    )
    return {**rows[0], "registered": reviews.when(rows[0]["registered"]), "rights": rows[0]["rights"] or ""} if rows else None


def pages(name, start, end):
    # from the creation log, so pages that are deleted now are here too
    rows = db.query(
        """
        SELECT log_timestamp AS created, log_title AS old, log_namespace AS old_space, page_title AS title, page_namespace AS space,
          page_is_redirect AS redirect, page_len AS size, ptrp_reviewed AS reviewed
        FROM actor JOIN logging_userindex ON log_actor = actor_id
        LEFT JOIN page ON page_id = log_page LEFT JOIN pagetriage_page ON ptrp_page_id = page_id
        WHERE actor_name = %s AND log_type = 'create' AND log_action = 'create' AND log_timestamp BETWEEN %s AND %s
          AND (log_namespace IN (0, 118) OR page_namespace IN (0, 118))
        ORDER BY log_timestamp DESC
        """, (name, reviews.stamp(start), reviews.stamp(end)), slow=True,
    )
    found = []
    for r in rows:
        if r["title"] is None:
            space, title, state = r["old_space"], r["old"], "Deleted"
        else:
            space, title = r["space"], r["title"]
            if space not in (0, 118):
                state = "Moved away"
            elif space == 118:
                state = "Draft"
            elif r["reviewed"] == 0:
                state = "Unreviewed"
            else:
                state = "Redirect" if r["redirect"] else "Reviewed"
        if space not in (0, 118):
            # the title now is in some other namespace, the one it was made with is enough
            space, title = r["old_space"], r["old"]
        prefix = "Draft:" if space == 118 else ""
        found.append({"page": prefix + reviews.show(title), "created": reviews.when(r["created"]), "size": r["size"], "status": state})
    return found


def candidates(start, end, least):
    # people who make many articles and don't have autopatrolled yet
    rows = db.query(
        """
        SELECT log_actor AS actor, actor_name AS user, COUNT(*) AS articles, SUM(ptrp_reviewed = 0) AS unreviewed
        FROM logging_userindex
        JOIN page ON page_id = log_page AND page_namespace = 0 AND page_is_redirect = 0
        JOIN actor_logging ON actor_id = log_actor AND actor_user IS NOT NULL
        LEFT JOIN pagetriage_page ON ptrp_page_id = page_id
        WHERE log_type = 'create' AND log_action = 'create' AND log_namespace IN (0, 2, 118) AND log_timestamp BETWEEN %s AND %s
          AND NOT EXISTS (SELECT 1 FROM user_groups WHERE ug_user = actor_user AND ug_group IN ('autoreviewed', 'sysop', 'bot'))
        GROUP BY log_actor HAVING articles >= %s ORDER BY articles DESC LIMIT 200
        """, (reviews.stamp(start), reviews.stamp(end), least), slow=True,
    )
    if not rows:
        return []
    gone = {r["actor"]: r["n"] for r in db.query(
        "SELECT log_actor AS actor, COUNT(*) AS n FROM logging_userindex LEFT JOIN page ON page_id = log_page "
        "WHERE log_actor IN %s AND log_type = 'create' AND log_action = 'create' AND log_namespace = 0 AND log_timestamp BETWEEN %s AND %s AND page_id IS NULL "
        "GROUP BY log_actor", ([r["actor"] for r in rows], reviews.stamp(start), reviews.stamp(end)), slow=True,
    )}
    return [{"user": r["user"], "articles": r["articles"], "unreviewed": int(r["unreviewed"] or 0), "deleted": gone.get(r["actor"], 0)} for r in rows]
