# nppdash

Dashboard for new page patrol on the English Wikipedia: https://nppdash.toolforge.org

| Page | What it shows |
| --- | --- |
| Reviewers | reviews by user, fast reviews, pages deleted later, inactive reviewers, rights that end soon |
| Creators | pages by one user, candidates for autopatrolled |
| Drives | leaderboard and awards of backlog drives |
| Reports | articles at AfD after a review, RfD, reviews of old pages |

Add `format=json` to a link for JSON, `format=wikitext` for wikitext. Data comes from the wiki replicas and the API, the tool has no database.

## Drives

Every drive is a file in `drives/`, named after the month:

    {
        "start": "2027-01-01",
        "end": "2027-02-01",
        "setting": "NPP-combo"
    }

`end` is the first day after the drive. `setting` is `NPP` (articles), `NPP-redir` (redirects) or `NPP-combo` (both).

Everything else comes from `drives/settings.json`. A drive can have its own value for any of it:

| Key | |
| --- | --- |
| `bot` | `false` stops the bot for the drive |
| `days_before`, `days_after` | days that the bot works before and after the drive. It waits until the drive page exists, and before the drive everyone has zero points |
| `mirror` | copy the config to the wiki |
| `twinkle`, `twinkle_logs` | also count nominations in these Twinkle logs |
| `weights` | points per action |
| `awards` | points needed, names, images and texts |
| `pages` | page names on the wiki |
| `summaries` | edit summaries |
| `first_week` | number of the first week |

`name` and `periods` can be set in a drive too. Without `periods` there are weeks of seven days, the last one goes on until the end.

The `leaderboard` job runs every hour. It saves the config and the leaderboard on the wiki, with a bot password that can edit pages and the user's own JSON:

    toolforge envvars create BOT_USERNAME
    toolforge envvars create BOT_PASSWORD

`python scripts/awards.py` shows the awards of a drive, with `send = True` it puts them on the talk pages. It needs pywikibot and skips awards that are already there.

## Deploy

Pushing to `main` deploys to Toolforge, with the repository secret `TOOLS_DEPLOY_TOKEN` (`toolforge components deploy-token create`).

    toolforge jobs logs web
    toolforge jobs restart leaderboard

## Run it locally

    pip install -r requirements.txt
    python -m unittest discover -s tests
    python -m npp.web.app

Pages with data need the wiki replicas.

## License

GPL-3.0-or-later

The [logo](https://commons.wikimedia.org/wiki/File:Wikipedia_New_page_reviewer.svg) is by [DatGuy](https://commons.wikimedia.org/wiki/User:DatGuy), [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
