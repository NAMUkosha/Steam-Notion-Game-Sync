# Configuration

The local web app uses its three-step **Setup** dialog. Choose **Save setup** to
save verified connections to `.sync-settings.json` in the project folder. Later
launches reuse this file. Saved keys are not sent back to the browser; leave a
key input blank to keep its saved value.

If this settings file does not exist, the web app reuses credentials, Steam ID
and Notion data source ID from the project's existing `.env` file. Saving Setup
does not overwrite `.env`. To clear saved web settings, stop the app and remove
`.sync-settings.json`; remove or clear `.env` too if you do not want it reused.

Both files contain **unencrypted credentials**, are ignored by Git, and must
remain private. Do not include them when sharing or uploading the project folder.
On macOS/Linux, new web settings files are created with owner-only permissions.

The command-line scripts and GitHub Actions continue to use environment variables.
For the scripts, copy `.env.example` to `.env` and fill in the values described
below. Existing environment variables take precedence for those scripts.

## Shared games and missing playtime

The normal sync imports games returned by Steam's owned-games API. Family-shared
games may not appear in that response, even when you have played them. Adding a
game by AppID can fill metadata but does not retrieve its playtime or last-played
date. Use the experimental **Family library** tab to import a fresh Steam family
export and review any personal time fields present in it. Use the export-helper
bookmark on the signed-in official Steam Store, then save the JSON it offers.
Opening the raw API URL in a new tab can return an empty response. Re-export and
import when you want to refresh this snapshot. The file's account ID must match
the connected account; raw files and other members' ownership data are not saved.
The helper also attempts to merge your personal playtime summary. Direct import
of a raw summary response and local Steam cache import are not implemented. Keep unavailable time data
unchanged rather than assuming zero. Records are matched by AppID, not their
English or localized names; duplicate records are not automatically merged.

## Steam Web API key

1. Sign in to Steam.
2. Open <https://steamcommunity.com/dev/apikey>.
3. Register a key and complete any Steam Guard confirmation.
4. Put the generated value in `STEAM_API_KEY`.

For local development, Steam may ask for a domain. Use a domain you control when deploying a hosted service. For a local personal tool, Steam commonly accepts `localhost`.

Treat the key as a password. Do not paste it into issues, screenshots, command-line arguments, or committed configuration files.

## SteamID64

`STEAM_ID` is the 17-digit numeric identifier from a profile URL such as:

```text
https://steamcommunity.com/profiles/7656119XXXXXXXXXX/
```

Use only the numeric portion. If the profile uses a custom `/id/name/` URL, open the profile while signed in and copy its numeric SteamID64 from an account-information tool you trust.

In Steam privacy settings, set **My profile → Game details** to **Public**. A public profile with private game details is not sufficient.

## Notion integration token

1. Open <https://www.notion.so/profile/integrations>.
2. Create an internal integration.
3. Enable read, insert, and update content capabilities.
4. Copy the internal integration secret into `NOTION_TOKEN`.
5. In Notion, open the target page or database, choose **Connections / Add connections**, and select the integration.

Sharing a link publicly does not grant API access. The page/database must be explicitly connected to the integration.

## Notion parent page ID

`NOTION_PARENT_PAGE_ID` is required only by `scripts/bootstrap_database.py`.

Copy the URL of the empty page under which the database should be created. The page ID is the 32-character hexadecimal/UUID-like value near the end of the URL. Hyphenated and unhyphenated forms are accepted by Notion.

The page must be shared with the integration before database creation.

## Notion data source ID

Notion databases can contain one or more data sources. Synchronization uses the data source ID, not merely the outer database/page ID.

The easiest setup is:

```bash
python scripts/bootstrap_database.py
```

Copy the printed `NOTION_DATA_SOURCE_ID=...` line into `.env`.

For an existing database, run:

```bash
python scripts/inspect_notion.py
```

The script prints each accessible data source ID and its property schema.

## Complete local example

```dotenv
STEAM_API_KEY=XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
STEAM_ID=7656119XXXXXXXXXX
NOTION_TOKEN=ntn_XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX
NOTION_PARENT_PAGE_ID=aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee
NOTION_DATA_SOURCE_ID=ffffffff-1111-2222-3333-444444444444
```

The values above are illustrative placeholders, not working credentials.

## GitHub Actions secrets

For scheduled synchronization, configure repository or environment secrets:

| Secret | Required | Notes |
|---|---:|---|
| `STEAM_API_KEY` | Yes | Private Steam Web API key |
| `STEAM_ID` | Yes | SteamID64; not a secret, but stored uniformly |
| `NOTION_TOKEN` | Yes | Private Notion integration secret |
| `NOTION_DATA_SOURCE_ID` | Yes | Destination data source |

Do not upload `.env` as an Actions artifact.

