from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.store import load_json_file  # noqa: E402

MAX_SECTION_ITEMS = 40


def _entry_title(entry: dict[str, Any]) -> str:
    title = entry.get("title") or {}
    return str(title.get("native") or title.get("romaji") or f"AniList #{entry.get('aniListId')}")


def _baha_episodes(entry: dict[str, Any]) -> dict[str, Any]:
    return (((entry.get("sources") or {}).get("baha")) or {}).get("episodes") or {}


def _baha_id(entry: dict[str, Any]) -> Any:
    return (((entry.get("sources") or {}).get("baha")) or {}).get("bahaId")


def generate_pr_summary(
    before_db: dict[str, Any],
    after_db: dict[str, Any],
    unmatched: list[dict[str, Any]],
) -> str:
    """Generate a concise Markdown summary of DB changes and unmatched items."""
    added: list[dict[str, Any]] = []
    updated: list[tuple[dict[str, Any], list[str]]] = []

    for key, after_entry in after_db.items():
        if key == "$schema" or not isinstance(after_entry, dict):
            continue
        before_entry = before_db.get(key)
        if not isinstance(before_entry, dict):
            added.append(after_entry)
            continue
        if before_entry != after_entry:
            before_eps = set(_baha_episodes(before_entry).keys())
            after_eps = _baha_episodes(after_entry)
            new_eps = [ep for ep in after_eps.keys() if ep not in before_eps]
            updated.append((after_entry, new_eps))

    lines: list[str] = [
        "## 📺 每週動畫資料庫自動更新摘要",
        "",
        f"- **新增作品**: {len(added)} 筆",
        f"- **更新作品**: {len(updated)} 筆",
        f"- **未匹配待確認 (`unmatched`)**: {len(unmatched)} 筆",
        "",
    ]

    if added:
        lines.append("### ✨ 新增作品")
        lines.append("")
        lines.append("| AniList | 作品名稱 | Baha ID | 集數 |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for entry in added[:MAX_SECTION_ITEMS]:
            aid = entry.get("aniListId")
            title = _entry_title(entry).replace("|", "\\|")
            bid = _baha_id(entry) or "-"
            ep_count = len(_baha_episodes(entry))
            lines.append(f"| [{aid}](https://anilist.co/anime/{aid}) | {title} | `{bid}` | {ep_count} |")
        if len(added) > MAX_SECTION_ITEMS:
            lines.append(f"\n*...其餘 {len(added) - MAX_SECTION_ITEMS} 筆已省略*")
        lines.append("")

    if updated:
        lines.append("### 🔄 更新作品")
        lines.append("")
        for entry, new_eps in updated[:MAX_SECTION_ITEMS]:
            aid = entry.get("aniListId")
            title = _entry_title(entry)
            ep_desc = f"新增集數: `{', '.join(new_eps)}`" if new_eps else "對應資訊 / 屬性更新"
            lines.append(f"- [{title}](https://anilist.co/anime/{aid}) (`{aid}`) — {ep_desc}")
        if len(updated) > MAX_SECTION_ITEMS:
            lines.append(f"- *...其餘 {len(updated) - MAX_SECTION_ITEMS} 筆已省略*")
        lines.append("")

    if unmatched:
        lines.append("### ⚠️ 未匹配項目 (Unmatched)")
        lines.append("")
        lines.append("> 可於觀看動畫時透過腳本「維護者模式」手動綁定並一鍵回傳覆寫。")
        lines.append("")
        for item in unmatched[:MAX_SECTION_ITEMS]:
            title = item.get("bahaTitle") or item.get("nameJp") or "Unknown"
            sn = item.get("sn", "-")
            bid = item.get("bahaId", "-")
            candidates = item.get("candidates") or []
            cand_str = ", ".join(
                f"[{c.get('native') or c.get('romaji') or c.get('aniListId')}](https://anilist.co/anime/{c.get('aniListId')})"
                for c in candidates[:3]
                if c.get("aniListId")
            )
            line = f"- **{title}** (`sn={sn}`, `bahaId={bid}`)"
            if cand_str:
                line += f" — 候選: {cand_str}"
            lines.append(line)
        if len(unmatched) > MAX_SECTION_ITEMS:
            lines.append(f"- *...其餘 {len(unmatched) - MAX_SECTION_ITEMS} 筆已省略*")
        lines.append("")

    if not added and not updated and not unmatched:
        lines.append("本次增量掃描無任何資料變動。")
        lines.append("")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate Markdown PR summary for crawler updates")
    parser.add_argument("--before", required=True, help="Path to previous anime-info.json / anime-data.json")
    parser.add_argument("--after", required=True, help="Path to updated anime-info.json / anime-data.json")
    parser.add_argument("--unmatched", default="data/output/unmatched.json", help="Path to unmatched.json")
    parser.add_argument("--output", help="Optional output Markdown file path")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    before_db = load_json_file(Path(args.before), {})
    after_db = load_json_file(Path(args.after), {})
    unmatched = load_json_file(Path(args.unmatched), [])

    if not isinstance(before_db, dict):
        before_db = {}
    if not isinstance(after_db, dict):
        after_db = {}
    if not isinstance(unmatched, list):
        unmatched = []

    markdown = generate_pr_summary(before_db, after_db, unmatched)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown, encoding="utf-8")
    else:
        print(markdown)


if __name__ == "__main__":
    main()
