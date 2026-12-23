from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ONGOING_STATUSES = ("RELEASING", "NOT_YET_RELEASED", "HIATUS")


def _episode_sort_key(ep_key: str) -> tuple[int, float, str]:
    try:
        return (0, float(ep_key), "")
    except ValueError:
        return (1, 0.0, ep_key)


def _numeric_key(key: str) -> tuple[int, int, str]:
    if key.isdigit():
        return (0, int(key), "")
    return (1, 0, key)


def _sort_entry(entry: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(entry, dict):
        return entry
    sorted_entry = dict(entry)

    mappings = sorted_entry.get("mappings")
    if isinstance(mappings, dict):
        sorted_entry["mappings"] = {k: mappings[k] for k in sorted(mappings.keys())}

    sources = sorted_entry.get("sources")
    if isinstance(sources, dict):
        sorted_sources = dict(sources)
        baha = sorted_sources.get("baha")
        if isinstance(baha, dict):
            sorted_baha = dict(baha)
            episodes = sorted_baha.get("episodes")
            if isinstance(episodes, dict):
                sorted_baha["episodes"] = {
                    k: episodes[k] for k in sorted(episodes.keys(), key=_episode_sort_key)
                }
            skips = sorted_baha.get("skips")
            if isinstance(skips, dict):
                sorted_baha["skips"] = {
                    k: skips[k] for k in sorted(skips.keys(), key=_numeric_key)
                }
            sorted_sources["baha"] = sorted_baha
        sorted_entry["sources"] = sorted_sources

    return sorted_entry


def load_json_file(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_anime_data(path: Path, db: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered: dict[str, Any] = {}

    if "$schema" in db:
        ordered["$schema"] = db["$schema"]

    numeric_keys = sorted(
        (k for k in db if k != "$schema" and k.isdigit()),
        key=lambda x: int(x),
    )
    other_keys = sorted(k for k in db if k != "$schema" and not k.isdigit())

    for k in numeric_keys + other_keys:
        ordered[k] = _sort_entry(db[k])

    with path.open("w", encoding="utf-8") as f:
        json.dump(ordered, f, ensure_ascii=False, indent=2)
        f.write("\n")


def merge_entries_into_db(
    db: dict[str, Any],
    new_entries: list[dict[str, Any]],
) -> tuple[dict[str, Any], int, int]:
    """Incrementally merge new/updated entries into existing anime-mappings.json.

    Preserves existing mappings (e.g., bangumiId, syoboiTid) and manual skips.
    Returns (updated_db, added_count, updated_count).
    """
    added = 0
    updated = 0

    for entry in new_entries:
        key = str(entry["aniListId"])
        existing = db.get(key)

        if not isinstance(existing, dict):
            db[key] = entry
            added += 1
            continue

        merged_mappings = {
            **(existing.get("mappings") or {}),
            **(entry.get("mappings") or {}),
        }

        existing_baha = ((existing.get("sources") or {}).get("baha")) or {}
        new_baha = ((entry.get("sources") or {}).get("baha")) or {}

        if existing_baha.get("bahaId") == new_baha.get("bahaId"):
            merged_episodes = {
                **(existing_baha.get("episodes") or {}),
                **(new_baha.get("episodes") or {}),
            }
            merged_skips = {
                **(existing_baha.get("skips") or {}),
                **(new_baha.get("skips") or {}),
            }
        else:
            merged_episodes = dict(new_baha.get("episodes") or {})
            merged_skips = dict(new_baha.get("skips") or {})

        merged_baha: dict[str, Any] = {
            "bahaId": new_baha.get("bahaId"),
            "episodes": merged_episodes,
        }
        if merged_skips:
            merged_baha["skips"] = merged_skips

        merged_entry = {
            "aniListId": entry["aniListId"],
            "title": entry.get("title") or existing.get("title") or {"native": "", "romaji": ""},
            "type": entry.get("type") or existing.get("type") or "TV",
            "mappings": merged_mappings,
            "sources": {
                **(existing.get("sources") or {}),
                "baha": merged_baha,
            },
        }

        if merged_entry != existing:
            updated += 1
        db[key] = merged_entry

    return db, added, updated


def load_crawler_state(path: Path) -> dict[str, Any]:
    return load_json_file(path, {"tracked_baha": {}})


def save_crawler_state(path: Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tracked = state.get("tracked_baha") or {}
    sorted_tracked: dict[str, Any] = {}
    for k in sorted(tracked.keys(), key=_numeric_key):
        item = dict(tracked[k])
        if isinstance(item.get("aniListIds"), list):
            item["aniListIds"] = sorted(item["aniListIds"])
        sorted_tracked[k] = item

    ordered_state = {**state, "tracked_baha": sorted_tracked}
    with path.open("w", encoding="utf-8") as f:
        json.dump(ordered_state, f, ensure_ascii=False, indent=2)
        f.write("\n")


def record_tracked_baha(
    state: dict[str, Any],
    baha_id: int,
    sn: int,
    statuses: list[str],
    ani_list_ids: list[int],
    ref_sn: int | None = None,
    episode_text: str | None = None,
) -> None:
    tracked = state.setdefault("tracked_baha", {})
    existing = tracked.get(str(baha_id)) or {}

    resolved_ref_sn = ref_sn if ref_sn is not None else existing.get("refSn")
    resolved_ep_text = episode_text if episode_text else existing.get("episodeText")

    entry: dict[str, Any] = {
        "bahaId": baha_id,
        "sn": sn,
        "aniListIds": sorted(ani_list_ids),
        "statuses": statuses,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
    }
    if isinstance(resolved_ref_sn, int) and resolved_ref_sn > 0:
        entry["refSn"] = resolved_ref_sn
    if isinstance(resolved_ep_text, str) and resolved_ep_text:
        entry["episodeText"] = resolved_ep_text

    tracked[str(baha_id)] = entry


def build_tracked_sn_index(state: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """Map both refSn and resolved sn to their tracked_baha entry for fast lookup."""
    index: dict[int, dict[str, Any]] = {}
    tracked = state.get("tracked_baha") or {}
    for item in tracked.values():
        if not isinstance(item, dict):
            continue
        for key in ("sn", "refSn"):
            val = item.get(key)
            if isinstance(val, int) and val > 0:
                index[val] = item
    return index


def should_skip_list_item(
    sn_index: dict[int, dict[str, Any]],
    sn: int,
    episode_text: str,
    force: bool = False,
) -> bool:
    """Return True if sn is already tracked, finished, and has identical episode_text."""
    if force or not episode_text:
        return False
    item = sn_index.get(sn)
    if not item:
        return False
    statuses = item.get("statuses") or []
    if any(s in ONGOING_STATUSES for s in statuses):
        return False
    return item.get("episodeText") == episode_text


def get_ongoing_baha_items(state: dict[str, Any]) -> list[tuple[int, int]]:
    """Return (bahaId, sn) pairs whose AniList status is still RELEASING or NOT_YET_RELEASED."""
    tracked = state.get("tracked_baha") or {}
    ongoing: list[tuple[int, int]] = []
    for item in tracked.values():
        statuses = item.get("statuses") or []
        if any(s in ONGOING_STATUSES for s in statuses):
            baha_id = item.get("bahaId")
            sn = item.get("sn")
            if isinstance(baha_id, int) and isinstance(sn, int):
                ongoing.append((baha_id, sn))
    return ongoing


def _unmatched_sort_key(item: dict[str, Any]) -> tuple[int, int]:
    baha_id = item.get("bahaId")
    sn = item.get("sn")
    return (
        int(baha_id) if isinstance(baha_id, int) else 0,
        int(sn) if isinstance(sn, int) else 0,
    )


def save_unmatched(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sorted_items = sorted(items, key=_unmatched_sort_key)
    with path.open("w", encoding="utf-8") as f:
        json.dump(sorted_items, f, ensure_ascii=False, indent=2)
        f.write("\n")
