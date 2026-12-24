# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import re

import requests

from npp import cache, db, settings

# everything that is not an article
prefixes = {
    "user", "wikipedia", "wp", "project", "file", "image", "mediawiki", "template", "tm", "help", "category", "portal", "draft",
    "mos", "timedtext", "module", "event", "talk", "wt", "special", "media", "book", "education program", "topic",
}


class Problem(Exception):
    pass


def clean(title):
    title = re.sub(r"[\s_]+", " ", title.split("#")[0]).strip().lstrip(":").strip()
    return title[:1].upper() + title[1:]


def is_article(title):
    prefix = title.partition(":")[0].strip().lower() if ":" in title else ""
    return bool(title) and prefix not in prefixes and not prefix.endswith(" talk")


def key(title):
    # the way titles are in the database
    return clean(title).replace(" ", "_")


def call(values, session=None):
    values = {"format": "json", "formatversion": 2, "maxlag": 5, **values}
    r = (session or requests).post(settings.api, data=values, headers={"User-Agent": settings.user_agent}, timeout=60)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        if data["error"]["code"] in ("maxlag", "readonly", "ratelimited"):
            raise requests.RequestException(data["error"]["code"])
        raise Problem(f"{data['error']['code']}: {data['error'].get('info', '')}")
    return data


def follow(values, session=None):
    more = {}
    while True:
        data = call({**values, **more}, session)
        yield data.get("query", {})
        if "continue" not in data:
            return
        more = data["continue"]


def content(page):
    revisions = page.get("revisions")
    return revisions[0].get("slots", {}).get("main", {}).get("content") if revisions else None


def pages(titles, session=None):
    # wikitext of many pages, the ones that don't exist are left out
    found, wanted = {}, {}
    for title in titles:
        wanted.setdefault(clean(title), []).append(title)
    for part in db.parts(wanted, 50):
        names = {}
        for query in follow({"action": "query", "prop": "revisions", "rvprop": "content", "rvslots": "main", "titles": "|".join(part)}, session):
            names.update({n["to"]: n["from"] for n in query.get("normalized", [])})
            for page in query.get("pages", []):
                text = content(page)
                if text is not None:
                    for title in wanted.get(names.get(page["title"], page["title"]), []):
                        found[title] = text
    return found


def page(title):
    return pages([title]).get(title)


def below(prefix):
    # wikitext of all user pages that start with this
    space, _, rest = prefix.partition(":")
    if space.lower() != "user":
        raise Problem("the drives have to be in a user page")

    def load():
        found = {}
        for query in follow({
            "action": "query", "generator": "allpages", "gapnamespace": 2, "gapprefix": rest, "gaplimit": 50,
            "prop": "revisions", "rvprop": "content", "rvslots": "main",
        }):
            for p in query.get("pages", []):
                text = content(p)
                if text is not None:
                    found[p["title"]] = text
        return found
    return cache.get(("below", prefix), 600, load)


def login(name, password):
    session = requests.Session()
    token = call({"action": "query", "meta": "tokens", "type": "login"}, session)["query"]["tokens"]["logintoken"]
    result = call({"action": "login", "lgname": name, "lgpassword": password, "lgtoken": token}, session)["login"]
    if result["result"] != "Success":
        raise Problem(f"login failed: {result.get('reason', result['result'])}")
    return session


def save(session, title, text, summary):
    if (pages([title], session).get(title) or "").strip() == text.strip():
        return False
    token = call({"action": "query", "meta": "tokens"}, session)["query"]["tokens"]["csrftoken"]
    result = call({"action": "edit", "title": title, "text": text, "summary": summary, "bot": 1, "assert": "user", "token": token}, session)["edit"]
    if result.get("result") != "Success":
        raise Problem(f"could not save {title}: {result}")
    return True
