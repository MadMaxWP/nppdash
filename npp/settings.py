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

# one file for every backlog drive, settings.json has what they share
drives = os.path.join(root, "drives")

afd = "Articles for deletion/"
rfd_log = "Wikipedia:Redirects for discussion/Log/{year} {month} {day}"

# search engines can show an unreviewed article after this many days
index_days = 90
