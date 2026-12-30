# Connect your first library

[Download and launch Syncade](../README.md#quick-start) first. If you skipped setup, choose **Connections → Manage**.

## 1. Steam API key

Open the [Steam Web API key page](https://steamcommunity.com/dev/apikey) and sign in to the account you play on. Copy the existing key if one is shown. Otherwise register a key using `localhost` as the domain for this local app and complete Steam’s confirmation. Steam requires an eligible, non-limited account.

Paste the key into **API key** in Syncade and choose **Continue**.

## 2. Steam profile

Open [your Steam profile](https://steamcommunity.com/my/) and copy the address after the page loads. In your profile privacy settings, make your profile and **Game details** public so Steam can return your library.

| Profile type | Example link |
| --- | --- |
| Custom name | `https://steamcommunity.com/id/your-name/` |
| Numeric ID | `https://steamcommunity.com/profiles/76561198000000000/` |

Paste the full address in **Profile URL** and choose **Continue**. Syncade checks your library and shows how many games Steam returned. Shared titles can be missing from this count.

## 3. Notion connection

1. Open [Notion integrations](https://www.notion.so/my-integrations). Create an internal integration called **Syncade** in the workspace where you want your games.
2. Enable **Read content**, **Insert content** and **Update content**. Copy the internal integration token from its configuration and paste it into **Integration token** in Syncade.
3. Choose a destination below. In Notion, open that destination and use **••• → Connections → Add connections** to grant Syncade access. Copy its link.

| In Syncade | Link to paste | What happens on save |
| --- | --- | --- |
| **Create a new library** | An empty Notion page | **Create & save** creates an empty database under the page. |
| **Use an existing database** | The original full-page database, not a dashboard with a linked view | **Save setup** checks the [required fields](REFERENCE.md#notion-schema) and saves the connection. |

Syncade saves your keys in an unencrypted file in the project folder. Keep the folder private.

## 4. Preview, then apply

Choose **Your Steam Library → Quick → Start check**. This step reads your library and shows proposed changes. Review the game names and fields before choosing **Apply updates**. The first check can take several minutes for a large library.

![A preview of a playtime change before applying updates](../src/steam_notion_sync/web_assets/static/tour-updates.png)

Choose **Connections → Open in Notion** to see your games. For a layout like the one below, [set up a gallery](REFERENCE.md#gallery-artwork) and choose which fields appear on each card.

![Example of a customized Notion gallery](../src/steam_notion_sync/web_assets/static/tour-dashboard.png)
