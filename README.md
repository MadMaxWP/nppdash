# nppdash

Dashboard for new page patrol on the English Wikipedia: https://nppdash.toolforge.org

| Page | What it shows |
| --- | --- |
| Queue | unreviewed articles and redirects, with filters |
| Reviewers | reviews by user, fast reviews, pages deleted later, inactive reviewers, rights that end soon |
| Creators | pages by one user, candidates for autopatrolled |
| Drives | leaderboard and awards of backlog drives |
| Reports | reviews during or before AfD, RfD, reviews of old pages, worklists |

Add `format=json` to a link for JSON, `format=wikitext` for wikitext. Data comes from the wiki replicas and the API, the tool has no database.

## Drives

Every `<name>/config.json` below the page in `drives` in `npp/settings.py` is a drive. New ones appear within 10 minutes.

    {
        "setting": "NPP-combo",
        "start": "2026-03-01T00:00:00Z",
        "end": "2026-03-31T23:59:59Z",
        "participants": "<mass message list>",
        "leaderboard": "<page for the table>",
        "periods": [{"name": "Week 1", "start": "2026-03-01T00:00:00Z", "end": "2026-03-08T00:00:00Z"}]
    }

`setting` is `NPP` (articles), `NPP-redir` (redirects) or `NPP-combo` (both). Optional:

| Key | |
| --- | --- |
| `name` | name of the drive, normally the month |
| `twinkle` | `true` also counts nominations in Twinkle's CSD and XfD logs |
| `bot` | `false` stops saving the leaderboard on the wiki |
| `weights` | points per action, such as `{"Redirect patrol": 0.5}` |
| `point_awards`, `streak_awards` | lists of `[points, award, image]` |

The `leaderboard` job saves the table every hour during a drive, if these are set:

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
