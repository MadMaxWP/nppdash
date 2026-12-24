# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import contextlib
import io
import json
import os
import threading
import time
import unittest
from datetime import datetime
from unittest import mock

from npp import awards, cache, drives, leaderboard, reports, reviews, settings, wiki
from npp.web.app import app

with open(os.path.join(settings.drives, "settings.json"), encoding="utf-8") as f:
    shared = json.load(f)


def drive(**more):
    # two weeks in march
    return drives.read("2026-03", {"start": "2026-03-01", "end": "2026-03-15", "setting": "NPP-combo", **more}, shared)


def event(user, day, page, kind="Patrol", redirect=False):
    return {"user": user, "time": datetime(2026, 3, day), "kind": kind, "redirect": redirect, "page": page}


class Drives(unittest.TestCase):
    def test_files(self):
        # everything in drives/ has to work
        found = drives.every()
        self.assertTrue(found)
        for d in found:
            self.assertEqual((d["periods"][0]["start"], d["periods"][-1]["end"]), (d["start"], d["end"]), d["id"])
            self.assertTrue(d["pages"]["leaderboard"].startswith("User:"), d["id"])
            awards.winners(d, drives.tally(d, ["A"], [event("A", 2, "P")]))

    def test_config(self):
        data = drives.config(drives.read("2026-09", {"start": "2026-09-01", "end": "2026-10-01", "setting": "NPP-combo"}, shared))
        self.assertEqual(data["participants"], "Wikipedia:New pages patrol/Backlog drives/September 2026/Participants")
        self.assertEqual(data["leaderboard"], "User:DreamRimmer bot III/Task 1/Drives/2026-09 New Page Patrol/leaderboard")
        self.assertEqual(data["periods"][3], {"name": "Week 4", "start": "2026-09-22T00:00:00Z", "end": "2026-10-01T00:00:00Z"})
        self.assertEqual(drives.months(datetime(2026, 1, 1), datetime(2026, 3, 1)), "January–February 2026")
        self.assertEqual(drive(setting="NPP-redir")["weights"]["Redirect patrol"], 1)
        self.assertEqual(drive(weights={"Draftify": 2})["weights"]["Patrol"], 1)
        for wrong in ({"twinkel": True}, {"end": "2026-01-01"}):
            with self.assertRaises(ValueError):
                drive(**wrong)

    def test_points(self):
        found = [event("A", 2, "P"), event("A", 3, "P"), event("A", 9, "R", redirect=True), event("B", 9, "Q", "Deletion tag"), event("C", 9, "Q"), event("A", 4, "U", "Unreview")]
        rows = drives.tally(drive(), ["A", "B", "Z"], found)
        self.assertEqual([(r["rank"], r["user"], r["total"]) for r in rows], [(1, "A", 1.2), (2, "B", 1), (None, "Z", 0)])
        self.assertEqual(rows[0]["periods"], {"Week 1": 1, "Week 2": 0.2})
        self.assertIn("| style=\"text-align:right;\" | 2.2\n", drives.wikitext(drive(), rows))

    def test_awards(self):
        found = [event("A", day, f"{day} {i}") for day in (2, 9) for i in range(8)] + [event("A", 9, "R", redirect=True)]
        rows = drives.tally(drive(), ["A", "B"], found)
        winners = awards.winners(drive(), rows)
        self.assertEqual([a["award"] for a in winners[0]["awards"]], ["The Working Wikipedian's Barnstar", "Worm Gear", "The Content Review Medal of Merit"])
        self.assertIn("16 articles and 1 redirects", winners[0]["awards"][0]["text"])

    def test_participants(self):
        targets = json.dumps({"targets": [{"title": "User talk:Foo bar"}, {"title": "User:Foo_bar"}, {"title": "User talk:X", "site": "de.wikipedia.org"}]})
        with mock.patch.object(wiki, "page", return_value=targets):
            self.assertEqual(drives.participants("x"), ["Foo bar"])
        with mock.patch.object(wiki, "page", return_value="[[User:No]]\n# [[User:foo]]\n* {{user|Bar}}\n* [[User talk:Foo/x]]"):
            self.assertEqual(drives.participants("x"), ["Foo", "Bar"])

    def test_twinkle(self):
        text = (
            "# [[:Red]]: [[WP:CSD#R3|CSD R3]] 10:00, 5 March 2026 (UTC)\n# [[:Art]]: nominated at [[WP:AFD|AfD]] 10:00, 6 March 2026 (UTC)\n"
            "#* '''Reason''': [[Other]] 10:00, 6 March 2026 (UTC)\n# [[:Draft:X]]: 10:00, 6 March 2026 (UTC)\n# [[:Late]]: 10:00, 6 April 2026 (UTC)"
        )
        with mock.patch.object(wiki, "pages", return_value={"User:A/CSD log": text}):
            found = drives.twinkle(["A"], ["CSD log"], datetime(2026, 3, 1), datetime(2026, 3, 31))
        self.assertEqual([(e["page"], e["redirect"]) for e in found], [("Red", True), ("Art", False)])

    def job(self, now, env, on_wiki=None):
        board, saved = {"users": drives.tally(drive(), ["A"], [event("A", 2, "P")])}, []
        with (
            mock.patch.object(drives, "every", return_value=[drive()]), mock.patch.object(drives, "now", return_value=now), mock.patch.object(drives, "board", return_value=board),
            mock.patch.object(wiki, "login", return_value="session"), mock.patch.object(wiki, "pages", return_value=on_wiki or {}),
            mock.patch.object(wiki, "save", lambda session, title, text, summary: saved.append(title.rpartition("/")[2])), mock.patch.dict("os.environ", env, clear=True),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            try:
                leaderboard.main()
            except SystemExit as e:
                self.assertEqual(e.code, 0)
        return saved

    def test_job(self):
        bot = {"BOT_USERNAME": "Bot@x", "BOT_PASSWORD": "y"}
        self.assertEqual(self.job(datetime(2026, 3, 10), {}), [])
        self.assertEqual(self.job(datetime(2026, 3, 10), bot), ["config.json", "2026-03 New Page Patrol", "leaderboard"])
        self.assertEqual(self.job(datetime(2026, 2, 25), bot), ["config.json", "2026-03 New Page Patrol"])
        self.assertEqual(self.job(datetime(2026, 2, 20), bot), [])
        self.assertIn("leaderboard", self.job(datetime(2026, 3, 22, 23), bot))
        self.assertEqual(self.job(datetime(2026, 3, 23), bot), [])
        pages = drive()["pages"]
        same = {pages["folder"]: "x", pages["config"]: json.dumps(drives.config(drive()))}
        self.assertEqual(self.job(datetime(2026, 3, 10), bot, same), ["leaderboard"])


class Wiki(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(wiki.clean(":foo_bar#x"), "Foo bar")
        self.assertTrue(wiki.is_article("Star Trek: Picard"))
        self.assertFalse(wiki.is_article("User talk:X") or wiki.is_article("WP:X") or wiki.is_article(""))

    def test_all_pages(self):
        # content comes in parts when it is long
        answers = [
            {"query": {"pages": [{"title": "User:A", "revisions": [{"slots": {"main": {"content": "a"}}}]}, {"title": "User:B"}]}, "continue": {"rvcontinue": "x"}},
            {"query": {"pages": [{"title": "User:A"}, {"title": "User:B", "revisions": [{"slots": {"main": {"content": "b"}}}]}]}},
        ]
        with mock.patch.object(wiki, "call", side_effect=answers):
            self.assertEqual(wiki.pages(["User:A", "User:B", "User:C"]), {"User:A": "a", "User:B": "b"})


class Reports(unittest.TestCase):
    def test_redirect_tags(self):
        for tag, redirect in (("db-r2", 1), ("db-redirnone", 1), ("[[Wikipedia:Redirects for discussion/Log/2026 March 1]]", 1), ("db-repost", 0), ("prod", 0), ("[[Wikipedia:Articles for deletion/X]]", 0)):
            self.assertEqual(bool(reviews.redirect_tag.match(tag)), bool(redirect), tag)

    def test_worklist(self):
        text = "[[A]]\n{| class=x\n! Page\n|-\n| [[A]] || [[B]]\n|-\n| [[B]]\n| more\n|}\n* [[A]]\n** under\n* [[User:X]]\nend"
        self.assertEqual("\n".join(b for _, b in reports.blocks(text)), text)
        with mock.patch.object(wiki, "page", return_value=text), mock.patch.object(reviews, "status", return_value={"A": "Reviewed", "B": "Unreviewed"}):
            rows, left = reports.worklist("x")
        self.assertEqual(left, "[[A]]\n{| class=x\n! Page\n|-\n| [[B]]\n| more\n|}\n* [[User:X]]\nend")
        self.assertEqual(len(rows), 2)

    def test_closed(self):
        self.assertEqual(reviews.closed("The result was '''keep'''. A 10:01, 5 March 2026 (UTC) 11:00, 6 March 2026 (UTC)"), datetime(2026, 3, 5, 10, 1))
        self.assertIsNone(reviews.closed("still open 10:01, 5 March 2026 (UTC)"))


class Web(unittest.TestCase):
    def test_pages(self):
        web = app.test_client()
        for path, code in (("/healthz", 200), ("/reviewer", 200), ("/creator", 200), ("/reports/worklist", 200), ("/nope", 404), ("/reviewers?from=x", 400), ("/reviewer/fast?seconds=0", 400)):
            self.assertEqual(web.get(path).status_code, code, path)

    def test_cache(self):
        made = []

        def make():
            made.append(1)
            time.sleep(0.05)
            return 5
        threads = [threading.Thread(target=cache.get, args=("test", 60, make)) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(made), cache.locks), (1, {}))


if __name__ == "__main__":
    unittest.main()
