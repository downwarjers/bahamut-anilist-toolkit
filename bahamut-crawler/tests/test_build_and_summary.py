from __future__ import annotations

from scripts.build_db import build_combined_db, merge_override_payload
from scripts.pr_summary import generate_pr_summary


def _sample_entry(
    ani_id: int,
    title: str,
    baha_id: int,
    episodes: dict[str, int],
    skips: dict[str, dict[str, str]] | None = None,
) -> dict:
    baha: dict = {"bahaId": baha_id, "episodes": episodes}
    if skips:
        baha["skips"] = skips
    return {
        "aniListId": ani_id,
        "title": {"native": title, "romaji": title},
        "type": "TV",
        "mappings": {"malId": ani_id * 10},
        "sources": {"baha": baha},
    }


def test_build_combined_db_overrides_win_over_crawler() -> None:
    crawler = {
        "$schema": "./schema.json",
        "100": _sample_entry(100, "Show A", 1000, {"1": 10001, "2": 10002}),
        "200": _sample_entry(200, "Show B", 2000, {"1": 20001}),
    }
    overrides = {
        "100": _sample_entry(
            100,
            "Show A Fixed",
            1000,
            {"2": 99999, "3": 10003},
            skips={"10001": {"bahaEp": "1", "type": "RECAP", "note": "skip"}},
        ),
        "300": _sample_entry(300, "Show C Manual", 3000, {"1": 30001}),
    }

    combined = build_combined_db(crawler, overrides)

    assert combined["$schema"] == "./schema.json"
    assert combined["100"]["title"]["native"] == "Show A Fixed"
    assert combined["100"]["sources"]["baha"]["episodes"] == {
        "1": 10001,
        "2": 99999,
        "3": 10003,
    }
    assert combined["100"]["sources"]["baha"]["skips"]["10001"]["type"] == "RECAP"
    assert combined["200"]["sources"]["baha"]["episodes"] == {"1": 20001}
    assert combined["300"]["sources"]["baha"]["bahaId"] == 3000


def test_merge_override_payload_accepts_dict_and_list() -> None:
    overrides_db: dict = {}
    _, added, updated = merge_override_payload(
        overrides_db,
        {
            "$schema": "./schema.json",
            "100": _sample_entry(100, "Show A", 1000, {"1": 10001}),
        },
    )
    assert added == 1
    assert updated == 0
    assert overrides_db["$schema"] == "./schema.json"

    _, added2, updated2 = merge_override_payload(
        overrides_db,
        [_sample_entry(100, "Show A", 1000, {"2": 10002})],
    )
    assert added2 == 0
    assert updated2 == 1
    assert overrides_db["100"]["sources"]["baha"]["episodes"] == {"1": 10001, "2": 10002}


def test_generate_pr_summary_formats_added_updated_and_unmatched() -> None:
    before = {
        "100": _sample_entry(100, "Show A", 1000, {"1": 10001}),
    }
    after = {
        "100": _sample_entry(100, "Show A", 1000, {"1": 10001, "2": 10002}),
        "200": _sample_entry(200, "Show B", 2000, {"1": 20001}),
    }
    unmatched = [
        {
            "bahaTitle": "Mystery Anime",
            "sn": 55555,
            "bahaId": 9999,
            "candidates": [{"aniListId": 777, "native": "Candidate 777"}],
        }
    ]

    md = generate_pr_summary(before, after, unmatched)
    assert "新增作品**: 1 筆" in md
    assert "更新作品**: 1 筆" in md
    assert "未匹配待確認 (`unmatched`)**: 1 筆" in md
    assert "Show B" in md
    assert "新增集數: `2`" in md
    assert "Mystery Anime" in md
    assert "Candidate 777" in md
