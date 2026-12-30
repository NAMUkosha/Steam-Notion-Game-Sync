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
  <a href="#how-it-works">How it works</a> ·
  <a href="https://hissing-airship-78d.notion.site/Gaming-c20072b8461b42f1a5a2eb858a86ded3">Explore a sample library ↗</a>
</p>
<p align="center">
  <img src="docs/images/syncade-hero.png" width="100%" alt="A game card travels from a Steam arcade cabinet to a Notion gallery">
</p>

## Quick start

1. **Download and unzip.** Install [Python 3.11 or newer](https://www.python.org/downloads/), then [download Syncade](https://github.com/NAMUkosha/Steam-Notion-Game-Sync/archive/refs/heads/main.zip) and extract the entire folder.
2. **Double-click the launcher.** Open **Open Sync.command** on macOS or **Open Sync.bat** on Windows. The first launch installs dependencies over the internet. Keep the terminal open while you use the [local app](http://127.0.0.1:8765/).
3. **Connect Steam.** Enter your [Steam Web API key](https://steamcommunity.com/dev/apikey) and profile link. Make your profile and **Game details** public so Syncade can read your games.
4. **Connect Notion.** Create an [internal integration](https://www.notion.so/my-integrations) with read, insert and update access. On an empty Notion page, add it under **••• → Connections**. In Syncade, paste the token, select **Create a new library**, paste the page link and choose **Create & save**.
5. **Sync your library.** Leave **Quick** selected and choose **Start check**. Review the proposed changes, then choose **Apply updates**. Open **Connections → Open in Notion ↗** to see your games.

[Step-by-step connection help](docs/SETUP.md) · [Launcher troubleshooting](docs/REFERENCE.md#troubleshooting)

## How it works

Syncade compares Steam and Notion on your computer using each game's Steam AppID. When you choose **Apply updates**, it reads Notion again to avoid overwriting edits you made during review.

<p align="center">
  <img src="docs/images/syncade-workflow.png" width="100%" alt="Steam and Notion feed a local check. You review and confirm changes before Syncade writes to Notion. The next manual sync reuses your saved connections.">
</p>

### Review changes after you play

Open Syncade again and choose **Start check**. Even when there are no new games, you can still update playtime and achievements. In this example, *Cairn* goes from **13.7 to 14.9 hours**.

<p align="center">
  <img src="src/steam_notion_sync/web_assets/static/tour-updates.png" width="600" alt="Review example with no new games and 32 games to update, including Cairn">
</p>

## Make it yours

Choose **Open in Notion ↗** to build different views of the same database. Your ratings, reviews and play status stay in place across syncs.

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="src/steam_notion_sync/web_assets/static/tour-dashboard.png" alt="Notion gallery with game covers, tags, play status and short reviews">
      <p><strong>Build a gallery of favorites</strong></p>
      Add a <strong>Gallery</strong> view and set <strong>Card preview</strong> to <code>封面</code> (cover). Show tags and reviews on each card, then sort by <code>评分</code> (rating). <a href="docs/REFERENCE.md#gallery-artwork">Gallery setup ↗</a>
    </td>
    <td width="50%" valign="top">
      <img src="src/steam_notion_sync/web_assets/static/tour-library.png" alt="A Recently played calendar on desktop and the same games in Notion on a phone">
      <p><strong>See what you played recently</strong></p>
      Add a <strong>Calendar</strong> view using <code>最近游玩</code> (last played). Each game appears on its most recent play date. Open the same library in Notion on your phone.
    </td>
  </tr>
</table>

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
