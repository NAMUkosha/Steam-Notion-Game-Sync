<h1 align="center">Syncade</h1>
<p align="center"><strong>Your Steam library, organized in Notion.</strong><br>
Preview new games, playtime and achievements before you sync. Keep your own ratings and reviews.</p>
<p align="center">
  <img alt="macOS and Windows" src="https://img.shields.io/badge/macOS_%26_Windows-252525?style=flat-square">
  <a href="https://www.python.org/downloads/"><img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-94d5ff?style=flat-square"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-ffabd4?style=flat-square"></a>
</p>
<p align="center">
  <strong><a href="https://github.com/NAMUkosha/Steam-Notion-Game-Sync/archive/refs/heads/main.zip">Download ZIP ↓</a></strong> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="https://hissing-airship-78d.notion.site/Gaming-c20072b8461b42f1a5a2eb858a86ded3">Explore a sample library ↗</a>
</p>
<p align="center"><img src="src/steam_notion_sync/web_assets/static/tour-updates.png" width="640" alt="Syncade preview showing Cairn playtime increasing from 13.7 to 14.9 hours"></p>

## Quick start

1. **Download and unzip.** Install [Python 3.11 or newer](https://www.python.org/downloads/), then [download Syncade](https://github.com/NAMUkosha/Steam-Notion-Game-Sync/archive/refs/heads/main.zip) and extract the entire folder.
2. **Double-click the launcher.** Open **Open Sync.command** on macOS or **Open Sync.bat** on Windows. The first launch installs dependencies over the internet. Keep the terminal open while you use the [local app](http://127.0.0.1:8765/).
3. **Connect Steam.** Enter your [Steam Web API key](https://steamcommunity.com/dev/apikey) and profile link. Make your profile and **Game details** public so Syncade can read your games.
4. **Connect Notion.** Create an [internal integration](https://www.notion.so/my-integrations) with read, insert and update access. On an empty Notion page, add it under **••• → Connections**. In Syncade, paste the token, select **Create a new library**, paste the page link and choose **Create & save**.
5. **Preview your first sync.** Leave **Quick** selected and choose **Start check**. Review the proposed changes, then choose **Apply updates**. Use **Open in Notion ↗** under **Connections** to see your library.

[Step-by-step connection help](docs/SETUP.md) · [Launcher troubleshooting](docs/REFERENCE.md#troubleshooting)

## Make it yours

<p align="center">
  <img src="src/steam_notion_sync/web_assets/static/tour-library.png" width="48%" alt="Calendar view on desktop and games on a phone">
  <img src="src/steam_notion_sync/web_assets/static/tour-dashboard.png" width="48%" alt="A custom Notion gallery with covers, tags and ratings">
</p>

Syncade fills the database. You choose the layout in Notion. Try a [gallery with cover art](docs/REFERENCE.md#gallery-artwork) or a calendar based on the last time you played. Add your own notes, ratings and purchase prices at any time.

## FAQ

<details>
<summary>What happens to my keys?</summary>

Syncade runs on your computer and connects directly to Steam and Notion. It saves your keys in an unencrypted `.sync-settings.json` file. Keep the folder private. [Privacy details](docs/REFERENCE.md#security-and-privacy)

</details>

<details>
<summary>How do I sync again?</summary>

Double-click the same launcher and run **Start check**. Quick checks reuse recent results. Full checks also refresh prices and achievements and verify existing artwork. To stop Syncade, press Ctrl+C in the launcher window.

</details>

<details>
<summary>Can I add shared games or individual titles?</summary>

Use [Steam Family](docs/REFERENCE.md#steam-family-library-import-experimental) to import a snapshot, or [Manual Add](docs/REFERENCE.md#manual-add) to add games by Steam AppID. Shared games can be missing from Steam’s regular library response.

</details>

<details>
<summary>Is Retail Price what I paid?</summary>

Retail Price uses the original China store price in CNY. Your personal purchase price stays separate. [Prices, achievements and Value Score](docs/REFERENCE.md#how-checks-work)

</details>

## Resources

[Database fields](docs/REFERENCE.md#notion-schema) · [Developer setup](docs/REFERENCE.md#1-install) · [Automation](docs/REFERENCE.md#automated-synchronization-with-github-actions) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [MIT License](LICENSE)
