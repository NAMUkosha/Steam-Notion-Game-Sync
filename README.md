# Steam–Notion Game Data Sync

Synchronize a public Steam library into a structured Notion game database from
a private local web app.

The project imports stable Steam metadata, keeps playtime current, adds Steam artwork, and optionally collects localized popular store tags. It is designed around a strict ownership rule: the sync updates machine-owned fields while leaving ratings, reviews, prices, and personal progress untouched.

> **Project status:** functional early release. Test with a separate Notion page before pointing it at a personal database.

## Features

- Imports every game returned by Steam's `GetOwnedGames` API.
- Uses the Steam AppID as the unique key, so reruns update instead of duplicate.
- Synchronizes game name, playtime, last-played date, store URL, icon, and artwork.
- Stores the Steam header image in both the Notion page cover and a `Files` property suitable for Gallery card previews.
- Imports up to six popular tags from the Simplified Chinese Steam store page.
- Preserves user-managed Notion properties.
- Supports rerunning after network interruptions.
- Caches store tags locally to reduce repeated requests.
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

Credentials are held only in process memory. They are not written to `.env`,
cookies, browser storage, or application logs, and disappear when the process
stops.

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
The web app deliberately does not read or overwrite `.env`.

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
- Web credentials exist only in memory for the current process and password
  inputs are never placed in URLs or browser persistence.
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
