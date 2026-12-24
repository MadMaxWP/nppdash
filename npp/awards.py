# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
from npp import drives, settings, wiki


def reviewed(drive, rows):
    # "12 articles and 34 redirects", as far as the drive had both
    counts = drives.sums(drive, rows)["counts"]
    parts = [f"{counts[c]:,} {word}" for c, word in (("Patrol", "articles"), ("Redirect patrol", "redirects")) if c in counts]
    return " and ".join(parts)


def box(award, image, text, color, size, align):
    return (
        f'{{| style="border: 1px solid gray; background-color: {color};"\n'
        f'|rowspan="2" style="vertical-align:{align};" | [[File:{image}|{size}]]\n|rowspan="2" |\n'
        f"|style=\"font-size: x-large; padding: 0; vertical-align: {'middle' if align == 'middle' else 'bottom'}; height: 1.1em;\" | '''{award}'''\n"
        f'|-\n|style="vertical-align: {align}; border-top: 1px solid gray; width:100%;" | {text} ~~~~\n|}}'
    )


def best(tiers, points):
    return next((t for t in sorted(tiers, key=lambda t: -t[0]) if points >= t[0]), None)


def winners(drive, rows):
    # one award for the points, one for the points in every week and one for the top reviewer
    title, done = f"{drive['name']} NPP backlog drive", reviewed(drive, rows)
    thanks = f"Your contributions helped review {done} during the drive. Thank you so much for taking part and helping reduce the backlog!"
    names = [p["name"] for p in drive["periods"]]
    weeks = [n for n in names if n.lower().startswith("week")] or names
    found = []
    for r in rows:
        if r["total"] <= 0:
            continue
        got = []
        tier = best(drive["point_awards"], r["total"])
        if tier:
            got.append({"award": tier[1], "why": f"{tier[0]} points", "title": f"{title} – Points award", "text": box(tier[1], tier[2], (
                f"This award is given in recognition of {{{{subst:PAGENAME}}}} for accumulating at least {tier[0]} points in the {title}. {thanks}"
            ), "#fdffe7", "160px", "top")})
        tier = best(drive["streak_awards"], min(r["periods"][w] for w in weeks)) if weeks else None
        if tier:
            got.append({"award": tier[1], "why": f"{tier[0]} points every week", "title": f"{title} – Streak award", "text": box(tier[1], tier[2], (
                f"This award is given in recognition of {{{{subst:PAGENAME}}}} for accumulating at least {tier[0]} points during each week of the {title}. {thanks}"
            ), "#e7dddf", "100px", "middle")})
        if r["rank"] == 1:
            got.append({"award": settings.top_award[0], "why": "most points", "title": f"{title} – Top reviewer", "text": box(*settings.top_award, (
                f"This award is given in recognition to {{{{subst:PAGENAME}}}} for accumulating the most points during the {title}. "
                f"Your contributions, which involved over {int(r['total'])} points, played a huge part in the {done} reviewed during the drive. "
                "Thank you so much for taking part and all that you do to help reduce the backlog! "
                "You are a truly amazing person, and we at the NPP coordination team are eternally grateful for your efforts."
            ), "#fdffe7", "80px", "top")})
        if got:
            found.append({"rank": r["rank"], "user": r["user"], "total": r["total"], "weeks": [r["periods"][w] for w in weeks], "awards": got})
    return found


def sent(found):
    # looks for the headings on the talk pages. True, False or None if there is no talk page
    texts = wiki.pages(f"User talk:{w['user']}" for w in found)
    return {w["user"]: [None if text is None else f"== {a['title']} ==" in text for a in w["awards"]] for w in found for text in [texts.get(f"User talk:{w['user']}")]}


def wikitext(found):
    text = '{| class="wikitable sortable"\n! Rank\n! User\n! Total\n! Awards\n'
    for w in found:
        text += f"|-\n| {w['rank']}\n| [[User:{w['user']}|{w['user']}]]\n| {w['total']:.1f}\n| {'<br>'.join(a['award'] for a in w['awards'])}\n"
    return text + "|}"
