# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
from string import Template

from npp import drives, wiki


def reviewed(drive, rows):
    # "12 articles and 34 redirects", as far as the drive had both
    counts = drives.sums(drive, rows)["counts"]
    parts = [f"{counts[c]:,} {word}" for c, word in (("Patrol", "articles"), ("Redirect patrol", "redirects")) if c in counts]
    return " and ".join(parts)


def box(award, image, text, color, size, align):
    # the name of the award stands on the line when the rest is at the top
    name = "middle" if align == "middle" else "bottom"
    return (
        f'{{| style="border: 1px solid gray; background-color: {color};"\n'
        f'|rowspan="2" style="vertical-align: {align};" | [[File:{image}|{size}]]\n|rowspan="2" |\n'
        f"|style=\"font-size: x-large; padding: 0; vertical-align: {name}; height: 1.1em;\" | '''{award}'''\n"
        f'|-\n|style="vertical-align: {align}; border-top: 1px solid gray; width: 100%;" | {text}\n|}}'
    )


def award(drive, kind, points, done, why):
    # the best one for these points, or nothing
    data = drive["awards"][kind]
    tier = next((t for t in sorted(data["tiers"], key=lambda t: -t[0]) if points >= t[0]), None)
    if not tier:
        return []
    needed, name, image = tier
    values = {"drive": drive["name"], "points": needed or int(points), "reviewed": done}
    title, text = (Template(data[x]).substitute(values) for x in ("title", "text"))
    return [{"award": name, "why": why.format(needed), "title": title, "text": box(name, image, text, data["color"], data["size"], data["align"])}]


def winners(drive, rows):
    # one award for the points, one for the points in every week and one for the top reviewer
    done, found = reviewed(drive, rows), []
    for r in rows:
        if r["total"] <= 0:
            continue
        got = award(drive, "points", r["total"], done, "{} points")
        got += award(drive, "streak", min(r["periods"].values()), done, "{} points every week")
        if r["rank"] == 1:
            got += award(drive, "top", r["total"], done, "most points")
        if got:
            found.append({"rank": r["rank"], "user": r["user"], "total": r["total"], "weeks": list(r["periods"].values()), "awards": got})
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
