from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

# Allow running directly via `python scripts/build_db.py`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.store import load_json_file, merge_entries_into_db, save_anime_data  # noqa: E402


def extract_entries(raw: Any) -> tuple[str | None, list[dict[str, Any]]]:
    """Extract optional $schema and valid entry dicts from a DB object or entry list."""
    schema: str | None = None
    entries: list[dict[str, Any]] = []

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and isinstance(item.get("aniListId"), int):
                entries.append(item)
        return schema, entries

    if isinstance(raw, dict):
        if isinstance(raw.get("$schema"), str):
            schema = raw["$schema"]
        for key, value in raw.items():
            if key == "$schema" or not isinstance(value, dict):
                continue
            if isinstance(value.get("aniListId"), int):
                entries.append(value)
    return schema, entries


def merge_override_payload(
    overrides_db: dict[str, Any],
    payload: Any,
) -> tuple[dict[str, Any], int, int]:
    """Merge incoming override payload into overrides_db."""
    schema, entries = extract_entries(payload)
    if schema and "$schema" not in overrides_db:
        overrides_db["$schema"] = schema
    return merge_entries_into_db(overrides_db, entries)


def build_combined_db(
    crawler_db: dict[str, Any],
    overrides_db: dict[str, Any],
) -> dict[str, Any]:
    """Build final anime-mappings.json by layering manual overrides on top of crawler DB."""
    combined: dict[str, Any] = copy.deepcopy(crawler_db)
    override_schema, override_entries = extract_entries(overrides_db)
    if override_schema:
        combined["$schema"] = override_schema
    merge_entries_into_db(combined, override_entries)
    return combined


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Merge crawler DB and manual overrides into sorted anime-mappings.json",
    )
    parser.add_argument(
        "--crawler-db",
        default="data/output/anime-mappings.json",
        help="Path to crawler base JSON (default: data/output/anime-mappings.json)",
    )
    parser.add_argument(
        "--overrides",
        default="data/output/manual-overrides.json",
        help="Path to manual overrides JSON (default: data/output/manual-overrides.json)",
    )
    parser.add_argument(
        "--output",
        default="data/output/anime-mappings.json",
        help="Path to compiled output JSON (default: data/output/anime-mappings.json)",
    )
    parser.add_argument(
        "--merge-override-json",
        help="Raw JSON string to merge into --overrides before building",
    )
    parser.add_argument(
        "--merge-override-file",
        help="Path to JSON file to merge into --overrides before building",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    crawler_path = Path(args.crawler_db)
    overrides_path = Path(args.overrides)
    output_path = Path(args.output)

    overrides_db: dict[str, Any] = load_json_file(overrides_path, {})
    if not isinstance(overrides_db, dict):
        overrides_db = {}

    if args.merge_override_json:
        payload = json.loads(args.merge_override_json)
        _, added, updated = merge_override_payload(overrides_db, payload)
        save_anime_data(overrides_path, overrides_db)
        print(f"Merged override JSON into {overrides_path} (added={added}, updated={updated})")
    elif args.merge_override_file:
        payload = load_json_file(Path(args.merge_override_file), {})
        _, added, updated = merge_override_payload(overrides_db, payload)
        save_anime_data(overrides_path, overrides_db)
        print(f"Merged override file into {overrides_path} (added={added}, updated={updated})")

    crawler_db: dict[str, Any] = load_json_file(crawler_path, {})
    if not isinstance(crawler_db, dict):
        crawler_db = {}

    combined = build_combined_db(crawler_db, overrides_db)
    save_anime_data(output_path, combined)
    entry_count = sum(1 for k, v in combined.items() if k != "$schema" and isinstance(v, dict))
    print(f"Built {output_path} ({entry_count} entries)")


if __name__ == "__main__":
    main()
