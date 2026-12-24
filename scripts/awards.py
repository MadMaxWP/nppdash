# Authored by Max (https://meta.wikimedia.org/wiki/User:Max)
# SPDX-License-Identifier: GPL-3.0-or-later
import pywikibot
import requests

drive = input("Drive, empty for the newest: ").strip()
send = False

site = pywikibot.Site("en", "wikipedia")
response = requests.get("https://nppdash.toolforge.org/drive/awards", params={"drive": drive, "format": "json"}, headers={"User-Agent": f"NPP awards (User:{site.username()})"}, timeout=300)
response.raise_for_status()
data = response.json()

if data["state"] != "ended":
    raise SystemExit(f"{data['name']} has not ended yet")

for winner in data["users"]:
    page = pywikibot.Page(site, f"User talk:{winner['user']}")
    messages = [f"== {award['title']} ==\n{award['text']}" for award in winner["awards"] if f"== {award['title']} ==" not in page.text]

    if not messages:
        continue

    text = f"{page.text.rstrip()}\n\n" + "\n\n".join(messages)
    pywikibot.showDiff(page.text, text.lstrip())

    if send:
        page.text = text.lstrip()
        page.save(summary=f"{data['name']} NPP drive awards")
