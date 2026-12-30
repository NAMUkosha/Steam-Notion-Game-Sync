# Syncade

Bring your Steam games into Notion from a local web app. Syncade updates game data while keeping your ratings, reviews, purchase prices, and personal progress intact.

### Your Steam library, anywhere.

Sync your Steam games to Notion on your computer, then browse your collection on your phone.

<img src="src/steam_notion_sync/web_assets/static/tour-library.png" width="580" alt="A Notion gaming calendar and the same games on a phone">

### See what changed.

Check for new achievements and playtime, review the changes, then update Notion in one click.

<img src="src/steam_notion_sync/web_assets/static/tour-updates.png" width="580" alt="Syncade review showing Cairn playtime increasing from 13.7 to 14.9 hours">

### Make it yours.

Build your own Notion dashboard with game covers, ratings and personal notes.

<img src="src/steam_notion_sync/web_assets/static/tour-dashboard.png" width="580" alt="The author's Notion gallery with game covers, tags and reviews">

[Explore the author's Notion library ↗](https://hissing-airship-78d.notion.site/Gaming-c20072b8461b42f1a5a2eb858a86ded3)

Open **Intro** in the app to revisit these examples, or go straight to [Quick start](#quick-start).

> **Project status:** functional early release. Test with a separate Notion page before pointing it at a personal database.

## Features

- Imports every game returned by Steam's `GetOwnedGames` API.
- Uses the Steam AppID as the unique key, so reruns update instead of duplicate.
- Synchronizes game name, playtime, last-played date, store URL, icon, and artwork.
- Stores the Steam header image in both the Notion page cover and a `Files` property suitable for Gallery card previews.
- Imports up to six popular tags from the Simplified Chinese Steam store page.
- Preserves user-managed Notion properties.
- Supports rerunning after network interruptions.
- Caches store tags, image health, CN retail prices and achievement counts locally to reduce repeated requests.
- Checks six categories in one read-only preview, then applies only changed fields.
- Shows live task progress, updated/remaining/failed counts, and retries failed items without repeating successful writes.
- Includes a guided local web interface with connection tests, a read-only
  change preview, progress reporting, and incremental updates.
- Accepts Steam profile and Notion links; users do not need to extract internal
  IDs by hand.

## What the sync does not know

Steam's owned-games API does **not** expose the historical purchase or activation date. The `首次同步` (`First synced`) property records when this project first discovered a game; it must not be interpreted as a purchase date.

Popular store tags are read from public Steam store pages because they are not included in `GetOwnedGames`. Store page markup is less stable than the official Web API, so unavailable or age/region-restricted games may have no imported tags.

## Requirements

- Python 3.11 or newer
- A non-limited Steam account with a Steam Web API key
- A public Steam profile with **Game details** visible
- A Notion workspace
- A Notion internal integration with read, insert, and update content capabilities

## Quick start

### Double-click launch after cloning

Install Python 3.11 or newer, then keep the cloned project folder on your computer.
Double-click **Open Sync.command** on macOS or **Open Sync.bat** on Windows.
The first launch creates `.venv` and installs dependencies (internet required);
later launches reuse the environment. A terminal window opens, followed by the
local setup/sync page at `http://127.0.0.1:8765/`.

Complete the guided setup, select the types to check, choose **Check updates**,
then review and **Apply updates**. The six types are games and details,
playtime and last played, artwork and icons, missing tags, retail prices, and achievements. Only selected
types are checked and written. The overview table counts unique game records;
each category shows its own count, the first three items, and an expandable list.
The preview lists new game names and each updated field with its previous and
next value. Ratings, reviews and other personal fields are preserved.

**Quick check** is the default preset: check games/activity, use incremental
achievement caching, and fill missing prices, tags and artwork. Existing prices
(including verified zero prices) and existing image links are not rechecked.
**Full check** refreshes prices and achievements from Steam and verifies existing
external image links, bypassing those caches; existing tags remain protected.
Both presets keep all six checkboxes available. Unchecking a type shows a custom
selection and retains the chosen quick/full scan depth. Query progress names the
current stage and its position among the selected stages, with item counts shown
separately. The bar counts completed stages and stays stable across substeps.
Each confirmed preview can run only once. Use **Retry failed items** to retry only
failed operations. Apply reuses the reviewed Steam data, queries current Notion records
once, and skips fields already applied or edited since checking. Refreshing the browser
restores the running job; keep the local server open. Restarting the server clears
in-memory previews and retry queues, so run a new check after a restart.

Independent numeric updates use up to three workers with a shared request pacer.
Request starts are spaced by at least 0.36 seconds; network waits overlap instead
of adding a fixed delay after every response. Rate-limit responses pause new requests
across those workers. Creates and artwork changes remain ordered.

While a check is running, **Pause query** stops new API requests at the next query
boundary, including retries and image workers. Requests already in flight may finish.
**Resume query** continues the same check with its existing results and caches.
The pause state survives a browser refresh while the local server stays open.
This control applies to checking data; it is hidden while applying updates.

Retail prices use the China Steam Store original list price in CNY, not the sale price
or the amount paid. The check previews any necessary database properties; applying
updates prepares them in the existing database before writing game values.

| Property | Type | Source |
| --- | --- | --- |
| Retail Price | Number (CNY) | Steam Store original price |
| Achievements Unlocked | Number | Steam player achievements |
| Total Achievements | Number | Steam player achievements |
| Achievement Progress | Formula | Unlocked / total, blank when total is zero or unavailable |
| Value Score | Formula | Playtime / retail price × 100, rounded to one decimal; higher is better. Blank for free, unplayed, or unavailable-price games |

Existing compatible columns from earlier releases are reused under their current names,
including `Retail price (CNY)`, `Achievements unlocked`, and `Achievements total`.
The old generated numeric `Achievement completion` column is converted to a formula
after appearing in the check preview. Existing formula expressions are preserved;
formula results are never sent as page-property updates. No properties are deleted.
Both formula defaults use `toNumber("")` for an empty numeric result. The retired `Retail Price per Hour` column is not recreated. Existing formulas are kept as edited in Notion.
Achievement Progress returns a numeric fraction (0–1); Notion's view can display it as a percentage.
Private/unavailable data is flagged for attention and never replaced with zero.
Free games can have a verified zero retail price. Metrics checks include existing
Notion games with AppIDs, including shared games; Steam may not expose their achievements.
Prices are cached for 24 hours. Achievement caches are scoped to the player: new
playtime or last-played activity triggers a fresh check; unchanged owned games reuse
verified results for up to 24 hours. Shared games without a trusted activity signal
and private/unavailable responses use a 5-minute cache.
The first complete price check is paced and may take several minutes.
The Store appdetails endpoint is unofficial and region availability can vary.
Local caches overwrite fixed JSON files; images are linked rather than downloaded,
and no per-sync log or image directories are created. Healthy image checks are cached
for 6 hours, definitive broken links for 5 minutes, and timeouts are never cached as broken.

For missing or broken images, select **Artwork & icons** and choose **Check updates**,
review the proposed repairs, then choose **Apply updates**. This writes only the affected
page covers, Files properties or square page icons. Real Steam icons are used
when available; healthy custom icons and emoji are preserved. Timeouts are reported as unverified, not treated
as broken images. Verified Steam store artwork URLs are cached locally so normal
sync does not revert repairs to guessed legacy image paths. A manually added row
without an AppID can have its artwork repaired only when its name matches exactly
one game in the Steam library. Records are never merged or assigned IDs by this
operation; regular playtime/last-played sync still requires the correct AppID.

Select **Missing tags** and choose **Check updates** to preview tags for games
whose `游戏标签` property is empty, then **Apply updates** to fill them. Existing tags are never replaced;
the app rechecks them just before writing. Empty cached tag results are retried.
Steam may not return tags for every game, so unavailable items remain unchanged.
Extra columns, including the user-owned `简评预览` formula, are preserved. The tool
does not delete database properties or write to personal formula definitions/results.

### Steam Family library import (experimental)

Open **Family library** in the local web app. Drag **Export Steam family** onto
your browser's bookmarks/favorites bar (once). Sign in on the official Steam
Store page, then click that saved bookmark while you are on Steam. The helper
shows a result panel with **Save family-library.json**. Save it, return to the
local app, select the file, then choose **Preview import**.
**Confirm family import** is a separate step
that writes the reviewed changes. The app does not collect Steam passwords,
cookies or access tokens, and does not save the uploaded file.

The helper makes read-only requests from the signed-in Steam Store origin.
Opening the raw API URL in a new tab is not a reliable download flow: Steam can
return HTTP 200 with an empty body/authentication error and no download header.
The helper checks these responses and displays an error. It also tries the
personal playtime summary, retaining only the requesting account's entries and
converting seconds to minutes. Other members' IDs and times are excluded from
the saved JSON. It does not read cookies, login tokens or browser storage, and
does not send data to third-party or localhost endpoints. The source is linked
in the UI for review. Browser policy/CSP can block script bookmarks; compatibility
still requires real-browser verification.

Supported inputs are Steam's binary `GetSharedLibraryApps` download and JSON
with the response's `owner_steamid`/`apps`, or a normalized `steamid`/`games`
export. The file's account must match the connected Steam account. This is an
account-field check, not a guarantee of the file's authenticity. Other family
members' ownership metadata is discarded. Files are limited to 10 MB.

Import defaults to games with personal time data or an existing Notion AppID.
Games never played and not already in Notion are excluded. Existing names,
reviews, ratings, formulas and artwork are kept. Only positive playtime and
newer last-played dates are applied to existing rows. Missing/zero fields and
older snapshots do not clear or reduce history. Duplicate Notion AppIDs are
reported and skipped. No automatic record merges are performed.

This is a **snapshot import**, not automatic Family API access: download and
import again to refresh family data. Steam's browser download is undocumented
and may change or omit personal time fields. The export helper can optionally
merge the personal Family playtime summary; importing a raw summary file or
local Steam cache is not supported. If a game's time fields
are absent, the tool reports that limitation instead of inventing values. Normal
owned-game sync remains available independently. Parser and write-safety tests
use synthetic exports; a real logged-in export still needs user verification.
Keep the terminal open while using the page. To stop the server, press **Ctrl+C**
in that terminal. Closing the browser tab alone does not stop it. Nothing is
configured to run at login. Launching the script does not itself synchronize.
On first launch, a short introduction leads to three connection steps: API key,
Steam profile, then Notion. Choose **Skip for now** to view Sync without connecting.
Choose **Save setup** after verifying your connections; later launches open Sync
directly. Choose **Manage** under **Connections** to finish setup or edit saved connections. Sync controls become available once both connections are saved.

If macOS blocks the script, review its contents before following your system's
open/security prompt. If the file lost its executable permission, run
`chmod +x "Open Sync.command"` once from the project folder.
If port 8765 is already occupied, stop the previous Sync terminal first, or
use the manual command below with `--port 8766`.

The manual installation steps below remain available for development.

### 1. Install

For most users, install directly from GitHub with
[pipx](https://pipx.pypa.io/stable/):

```bash
pipx install git+https://github.com/NAMUkosha/steam-notion-game-sync.git
```

For development, clone and install an editable copy:

```bash
git clone https://github.com/NAMUkosha/steam-notion-game-sync.git
cd steam-notion-game-sync

python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
```

### 2. Start the local web app

```bash
steam-notion-sync web
```

The app opens `http://127.0.0.1:8765/` and guides you through Steam validation,
Notion setup, a read-only preview, and confirmed synchronization. Use
`steam-notion-sync web --no-browser` if you do not want it to open a browser.

Saving Setup writes credentials and connection links to `.sync-settings.json`
inside the project folder. This file is ignored by Git and is **not encrypted**.
On macOS/Linux it is created with owner-only permissions. Do not share it or
upload it with a copy of the folder. Delete it while the app is stopped to clear
saved connections. Credentials are not stored in browser storage or returned
by the settings API; a blank key input reuses the saved key.

### 3. Complete the guided setup

You will need:

- A Steam Web API key and a public profile URL (`/profiles/...` or `/id/...`).
- A Notion internal integration token.
- Either a Notion page link where the app may create a database, or an existing
  compatible database link.

Share the target page or database with the Notion integration before connecting.
The app will report missing or incorrectly typed properties for existing databases.

## Legacy scripts and automation

The `.env` workflow remains supported for command-line scripts and GitHub Actions.
When `.sync-settings.json` does not exist, the web app reuses the local `.env`
credentials, Steam ID and Notion data source ID. It does not overwrite `.env`.
Saving Setup writes `.sync-settings.json`, which then takes precedence.

### 1. Create the local configuration file

```bash
cp .env.example .env
```

Open `.env` in a text editor. Never commit or share this file.

```dotenv
STEAM_API_KEY=your_private_steam_web_api_key
STEAM_ID=your_17_digit_steamid64

NOTION_TOKEN=your_private_notion_internal_integration_secret
NOTION_PARENT_PAGE_ID=the_page_where_a_new_database_should_be_created
NOTION_DATA_SOURCE_ID=the_data_source_to_synchronize
```

See [Configuration](docs/CONFIGURATION.md) for instructions on obtaining every value.

### 2. Verify Steam access without writing to Notion

```bash
steam-notion-sync steam-check --limit 20
```

To print every returned game:

```bash
steam-notion-sync steam-check --limit 0
```

This command is read-only and does not require Notion configuration.

### 3. Prepare Notion

Create an empty Notion page, share it with the internal integration, and put its page ID in `NOTION_PARENT_PAGE_ID`. Then create the project database:

```bash
python scripts/bootstrap_database.py
```

The command prints a `NOTION_DATA_SOURCE_ID`. Copy that complete line into `.env`.

If you already have a compatible database, share the database with the integration and set `NOTION_DATA_SOURCE_ID` directly. Property names and types must match the schema below.

### 4. Inspect access and schema

```bash
python scripts/inspect_notion.py
```

The command lists accessible data sources and their property types. It never prints the Notion token.

### 5. Synchronize the library

```bash
python scripts/sync_all.py
```

The initial run may take several minutes because Notion pages are written individually and API rate limits are respected. Reruns are idempotent: existing rows are matched by `Steam AppID` and updated.

### 6. Add Simplified Chinese tags

```bash
python scripts/sync_tags.py
```

This reads the public Simplified Chinese Steam store page for each game and writes up to six popular tags to `游戏标签`. Results are cached in `.tag-cache.json`, which is ignored by Git.

### 7. Verify the result

```bash
python scripts/verify_sync.py
```

The expected healthy result has the same value for rows, rows with AppID, and unique AppIDs, with zero duplicates.

## Notion schema

The bootstrap script creates the following properties:

| Property | Type | Managed by sync | Purpose |
|---|---|---:|---|
| `游戏别名` | Rich text | No | Personal or localized game name |
| `封面` | Files | Yes | Steam horizontal artwork for Gallery cards |
| `游戏平台` | Select | Yes | Set to `Steam` |
| `游玩状态` | Select | No | Personal progress |
| `简评` | Rich text | No | Personal review |
| `游戏时长(h)` | Number | Yes | Lifetime playtime in hours |
| `首次同步` | Date | Create only | First discovery date, not purchase date |
| `游戏标签` | Multi-select | Optional | Up to six Simplified Chinese store tags |
| `最近游玩` | Date | Yes | Last-played timestamp returned by Steam |
| `Steam 链接` | URL | Yes | Store page URL |
| `购买价格` | Number | No | Personal purchase record |
| `评分` | Number | No | Personal rating |
| `Steam AppID` | Number | Yes | Stable identity and deduplication key |
| `游戏名称` | Title | Yes | Steam game name |

The table above follows the data source property order returned by the current
Notion database. The regular sync updates only machine-managed properties. It
does not clear or replace `游戏别名`, `游玩状态`, `简评`, `购买价格`, or `评分`.
The visible column order of a particular Notion view is view-specific and must
be rearranged in the Notion UI when needed.

## Gallery artwork

After changing a Notion view to Gallery, configure the view once:

1. Open the view menu.
2. Select **Layout**.
3. Set **Card preview** to `封面`.
4. Turn **Fit image** off to crop and fill the card, or on to show the complete horizontal image with possible empty space.

The Notion API can populate the image property but cannot reliably configure an existing Gallery view's card-preview setting.

## Commands and scripts

| Command | Network access | Writes to Notion | Description |
|---|---:|---:|---|
| `steam-notion-sync steam-check` | Steam | No | Validate Steam credentials and preview games |
| `python scripts/bootstrap_database.py` | Notion | Yes | Create a compatible database |
| `python scripts/inspect_notion.py` | Notion | No | Inspect accessible schemas |
| `python scripts/sync_all.py` | Steam + Notion | Yes | Create/update the complete library |
| `python scripts/add_gallery_covers.py` | Steam + Notion | Yes | Backfill the `封面` property |
| `python scripts/sync_tags.py` | Steam Store + Notion | Yes | Import Simplified Chinese popular tags |
| `python scripts/verify_sync.py` | Notion | No | Check row count and AppID uniqueness |

## Automated synchronization with GitHub Actions

The included workflow can be run manually or on a schedule. Add these encrypted repository secrets under **Settings → Secrets and variables → Actions**:

- `STEAM_API_KEY`
- `STEAM_ID`
- `NOTION_TOKEN`
- `NOTION_DATA_SOURCE_ID`

Do not add `NOTION_PARENT_PAGE_ID` to scheduled sync jobs; it is needed only when creating a database.

Forked pull requests do not receive repository secrets, so the test workflow can run safely without access to personal accounts.

## Development

Run tests with no third-party test dependency:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Compile-check the package:

```bash
python -m compileall -q src tests scripts
```

See [Contributing](CONTRIBUTING.md) before submitting a change.

## Security and privacy

- `.env` is ignored by Git.
- `.env.example` contains placeholders only.
- API keys are read from environment variables and are never intentionally logged.
- Web credentials can be saved locally to the Git-ignored `.sync-settings.json`;
  it is not encrypted. Password inputs are never placed in URLs or browser
  persistence. Keep this file private even when sharing the project folder.
- The web server binds only to `127.0.0.1` and protects API calls with a random
  per-launch session token.
- Steam profiles and game libraries can reveal personal interests and activity. Do not commit exports, caches, screenshots, or debug logs from a real account.
- If a credential is accidentally committed, revoke/rotate it immediately; deleting the latest file is not sufficient because Git history retains it.

Read [SECURITY.md](SECURITY.md) for reporting and credential-response guidance.

## Troubleshooting

- **Steam returns no games:** make the profile and **Game details** public, then retry.
- **Steam custom link cannot be resolved:** verify the API key and use the full
  `steamcommunity.com/id/...` URL.
- **Notion returns 404 or permission denied:** open the page/database in Notion,
  choose **Connections**, and add the integration tied to the supplied token.
- **Database fields are incompatible:** use the exact names and types listed in
  the schema below, or choose the create-new-database flow.
- **Port 8765 is busy:** run `steam-notion-sync web --port 8766`.

## License

Released under the [MIT License](LICENSE).

## Manual AppID additions

Use the “通过 AppID 添加游戏” tab to connect Notion without a Steam API key.
Enter up to 50 AppIDs separated by whitespace, commas, or newlines. Preview
first, then confirm. New games receive store metadata; existing rows only
receive missing cover images, page covers/icons, store links, and tags. Store
header images serve as fallback page icons. Existing content, personal fields,
playtime, and last-played dates are preserved. Store metadata can be unavailable
for removed or region-restricted games; unavailable tags do not block creation.
Re-preview to retry failed items or fill metadata that becomes available later.
Before writing, the app checks the database again to avoid duplicates.
