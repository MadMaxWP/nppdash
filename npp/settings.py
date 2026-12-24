# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import os

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
repo = "https://github.com/MadMaxWP/nppdash"
user_agent = "nppdash/2.0 (https://nppdash.toolforge.org; https://meta.wikimedia.org/wiki/User:Max)"
cdn = "https://tools-static.wmflabs.org/cdnjs/ajax/libs/twitter-bootstrap"

api = "https://en.wikipedia.org/w/api.php"
database = "enwiki_p"
web_host = os.environ.get("NPP_WEB_HOST", "enwiki.web.db.svc.wikimedia.cloud")
# for the slow queries
slow_host = os.environ.get("NPP_SLOW_HOST", "enwiki.analytics.db.svc.wikimedia.cloud")

# every <name>/config.json below this page is a drive, new ones are found without any change here
drives = os.environ.get("NPP_DRIVES", "User:DreamRimmer bot III/Task 1/Drives/")
leaderboard_summary = "[[User:DreamRimmer bot III|Task 1]]: update leaderboard (bot)"

afd = "Articles for deletion/"
rfd_log = "Wikipedia:Redirects for discussion/Log/{year} {month} {day}"
twinkle_logs = ("CSD log", "XfD log")

# search engines can show an unreviewed article after this many days
index_days = 90

# points for one action, a drive can have its own in "weights"
weights = {"Patrol": 1, "Deletion tag": 1, "Draftify": 1, "Redirect patrol": 0.2, "Redirect deletion tag": 0.2}

# points needed in total, name and image. a drive can have its own in "point_awards"
point_awards = [
    (500, "The Order of the Superior Scribe of Wikipedia", "SuperiorContentReviewScribe.png"),
    (350, "The Order of the Lesser Scribe of Wikipedia", "Order of the lesser scribe of Wikipedia.png"),
    (200, "The Special Edition New Page Patroller's Barnstar", "NPPbarnstar SE.png"),
    (100, "The New Page Patroller's Barnstar", "NPPbarnstar.jpg"),
    (50, "The Reviewer Barnstar", "Reviewer Barnstar Hires.png"),
    (25, "The Tireless Contributor Barnstar", "Tireless Contributor Barnstar.gif"),
    (10, "The Working Wikipedian's Barnstar", "Working Wikimedian's Barnstar.png"),
    (5, "The Invisible Barnstar", "Invisible Barnstar Hires.png"),
]

# points needed in every week. a drive can have its own in "streak_awards"
streak_awards = [
    (150, "Unnecessarily complicated Gears", "Unnecessarily complicated gears a.gif"),
    (100, "Planetary Gear", "Planetary Gear Animation.gif"),
    (50, "Asymmetric Epicyclic Gears", "Asymmetric Epicyclic Gearing Stationary Ring.gif"),
    (25, "Geneva mechanism", "Geneva mechanism 6spoke animation.gif"),
    (15, "Rack and pinion", "Rack and pinion animation.gif"),
    (7, "Worm Gear", "Worm Gear.gif"),
]
top_award = ("The Content Review Medal of Merit", "CRM.png")
