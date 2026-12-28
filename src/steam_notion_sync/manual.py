"""Read-only previews and conservative writes for manually supplied Steam AppIDs."""
import json
import re
from datetime import date
from urllib.request import urlopen
from .notion import NotionClient
from .store import SteamStoreClient


def parse_ids(text):
    parts = list(dict.fromkeys(re.split(r"[\s,，;；]+", text.strip())))
    if not text.strip() or len(parts) > 50:
        raise ValueError("Enter 1–50 AppIDs, separated by spaces, commas or new lines.")
    return parts


def metadata(app_id):
    with urlopen(f"https://store.steampowered.com/api/appdetails?appids={app_id}&l=schinese", timeout=20) as response:
        entry = json.load(response).get(str(app_id), {})
    if not entry.get("success"):
        raise ValueError("Game not found. It may be unavailable in your region or removed from Steam.")
    data = entry["data"]
    if data.get("type") != "game":
        raise ValueError("This AppID is not a game. It may be DLC or a tool.")
    warnings = []
    try:
        tags = SteamStoreClient(timeout_seconds=10).get_popular_tags(app_id)
    except Exception:
        tags = []
    if not tags:
        warnings.append("Tags are unavailable. Preview again later to fill them in.")
    image = data.get("header_image", "")
    return {"name": data["name"], "image": image, "tags": tags,
            "url": f"https://store.steampowered.com/app/{app_id}/", "warnings": warnings}


def missing_body(page, info):
    props = page.get("properties", {})
    result = {}
    if not props.get("Steam 链接", {}).get("url"):
        result["Steam 链接"] = {"url": info["url"]}
    if not props.get("封面", {}).get("files") and info["image"]:
        result["封面"] = {"files": [{"name": "Steam cover", "type": "external", "external": {"url": info["image"]}}]}
    if not props.get("游戏标签", {}).get("multi_select") and info["tags"]:
        result["游戏标签"] = {"multi_select": [{"name": t} for t in info["tags"]]}
    body = {"properties": result} if result else {}
    # Steam store header is used as a fallback page icon; no guessed asset URL.
    for field in ("cover", "icon"):
        if not page.get(field) and info["image"]:
            body[field] = {"type": "external", "external": {"url": info["image"]}}
    return body


def index_pages(pages):
    result = {}
    for page in pages:
        value = page.get("properties", {}).get("Steam AppID", {}).get("number")
        if value is not None:
            result.setdefault(int(value), []).append(page)
    return result


def preview_manual(text, token, target):
    parts = parse_ids(text)
    existing = index_pages(NotionClient(token).query_pages(target.data_source_id))
    rows = []
    for raw in parts:
        row = {"app_id": raw, "name": "", "kind": "failed", "message": ""}
        try:
            if not re.fullmatch(r"[1-9][0-9]{0,9}", raw) or int(raw) > 4294967295:
                raise ValueError("AppID must be a valid positive integer.")
            app_id = int(raw)
            pages = existing.get(app_id, [])
            if len(pages) > 1:
                raise ValueError("Duplicate AppIDs exist in the database. Resolve them before continuing.")
            info = metadata(app_id)
            body = missing_body(pages[0] if pages else {}, info)
            row.update(name=info["name"], info=info, kind="create" if not pages else ("update" if body else "unchanged"),
                       message="；".join(info["warnings"]))
            row["fields"] = list(body.get("properties", {})) + [k for k in ("cover", "icon") if k in body]
        except Exception as error:
            row["message"] = str(error)
        rows.append(row)
    return rows


def execute_manual(rows, token, target):
    client = NotionClient(token)
    # Re-read before writing so later additions and filled fields are preserved.
    existing = index_pages(client.query_pages(target.data_source_id))
    results = []
    for row in rows:
        if row["kind"] not in ("create", "update"):
            continue
        result = {"app_id": row["app_id"], "name": row["name"]}
        try:
            app_id = int(row["app_id"])
            pages = existing.get(app_id, [])
            if len(pages) > 1:
                raise ValueError("Duplicate AppIDs exist in the database.")
            page = client.retrieve_page(pages[0]["id"]) if pages else {}
            body = missing_body(page, row["info"])
            if pages:
                if body:
                    client._request("PATCH", f"/pages/{page['id']}", body)
                result["kind"] = "updated" if body else "unchanged"
            else:
                body.setdefault("properties", {}).update({
                    "游戏名称": {"title": [{"text": {"content": row["name"]}}]},
                    "Steam AppID": {"number": app_id},
                    "游戏平台": {"select": {"name": "Steam"}},
                    "首次同步": {"date": {"start": date.today().isoformat()}}})
                body["parent"] = {"type": "data_source_id", "data_source_id": target.data_source_id}
                created = client._request("POST", "/pages", body)
                existing[app_id] = [created]
                result["kind"] = "created"
        except Exception as error:
            result.update(kind="failed", message=str(error))
        results.append(result)
    return results
