import json
from pathlib import Path

from main import resolve_base_input_path
from src.matcher import match_baha_to_anilist
from src.models import AniListMedia, BahaData, FuzzyDate
from src.store import (
    build_tracked_sn_index,
    merge_entries_into_db,
    record_tracked_baha,
    save_anime_data,
    save_crawler_state,
    save_unmatched,
    should_skip_list_item,
)


class FakeAniListClient:
    def __init__(self, search_results=None, range_results=None):
        self._search_results = search_results or []
        self._range_results = range_results or []

    def search(self, term: str):
        return self._search_results

    def search_by_date_range(self, start_int: int, end_int: int):
        return self._range_results


def test_matcher_name_search_matches_close_date():
    media = AniListMedia(
        id=98,
        title_native="舞-HiME",
        title_romaji="Mai-HiME",
        start_date=FuzzyDate(2004, 10, 1),
    )
    baha = BahaData(
        baha_id=331,
        name_jp="舞-HiME",
        name_en="Mai-HiME",
        date_jp=FuzzyDate(2004, 9, 30),
    )
    res = match_baha_to_anilist(baha, FakeAniListClient(search_results=[media]))
    assert res.media is not None
    assert res.media.id == 98
    assert res.strategy == "NameSearch"


def test_matcher_date_range_domain_fallback():
    media = AniListMedia(
        id=555,
        title_native="Another Title",
        title_romaji="Another Title",
        start_date=FuzzyDate(2024, 4, 5),
        external_links=[{"url": "https://example-anime.jp/news", "site": "Official Site"}],
    )
    baha = BahaData(
        baha_id=777,
        name_jp="完全不同的譯名",
        site="example-anime.jp",
        date_jp=FuzzyDate(2024, 4, 5),
    )
    res = match_baha_to_anilist(
        baha,
        FakeAniListClient(search_results=[], range_results=[media]),
    )
    assert res.media is not None
    assert res.media.id == 555
    assert res.strategy == "DateRangeDomainSearch"


def test_matcher_returns_candidates_when_unmatched():
    candidate = AniListMedia(
        id=111,
        title_native="Candidate",
        title_romaji="Candidate",
        start_date=FuzzyDate(2020, 1, 1),
    )
    baha = BahaData(
        baha_id=999,
        name_jp="Candidate",
        date_jp=FuzzyDate(2025, 1, 1),
    )
    res = match_baha_to_anilist(baha, FakeAniListClient(search_results=[candidate]))
    assert res.media is None
    assert len(res.candidates) == 1
    assert res.candidates[0].id == 111


def test_merge_entries_preserves_skips_and_mappings(tmp_path: Path):
    db = {
        "98": {
            "aniListId": 98,
            "title": {"native": "舞-HiME", "romaji": "Mai-HiME"},
            "type": "TV",
            "mappings": {"malId": 98, "bangumiId": 1234},
            "sources": {
                "baha": {
                    "bahaId": 331,
                    "episodes": {"1": 52045},
                    "skips": {"52099": {"bahaEp": "12.5", "type": "RECAP"}},
                }
            },
        }
    }
    new_entry = {
        "aniListId": 98,
        "title": {"native": "舞-HiME", "romaji": "Mai-HiME"},
        "type": "TV",
        "mappings": {"malId": 98},
        "sources": {
            "baha": {
                "bahaId": 331,
                "episodes": {"1": 52045, "2": 52046},
            }
        },
    }
    updated_db, added, updated = merge_entries_into_db(db, [new_entry])
    assert added == 0
    assert updated == 1
    assert updated_db["98"]["mappings"] == {"malId": 98, "bangumiId": 1234}
    assert updated_db["98"]["sources"]["baha"]["episodes"] == {"1": 52045, "2": 52046}
    assert updated_db["98"]["sources"]["baha"]["skips"] == {
        "52099": {"bahaEp": "12.5", "type": "RECAP"}
    }

    out_file = tmp_path / "anime-mappings.json"
    save_anime_data(out_file, updated_db)
    loaded = json.loads(out_file.read_text(encoding="utf-8"))
    assert list(loaded.keys()) == ["98"]


def test_save_anime_data_sorts_all_keys(tmp_path: Path):
    db = {
        "200": {
            "aniListId": 200,
            "title": {"native": "B", "romaji": "B"},
            "type": "TV",
            "mappings": {"syoboiTid": 2, "malId": 200, "bangumiId": 10},
            "sources": {
                "baha": {
                    "bahaId": 20,
                    "episodes": {"10": 110, "2": 102, "12.5": 1125, "1": 101, "OVA": 999},
                    "skips": {"900": {}, "100": {}},
                }
            },
        },
        "18": {
            "aniListId": 18,
            "title": {"native": "A", "romaji": "A"},
            "type": "TV",
            "mappings": {"malId": 18},
            "sources": {"baha": {"bahaId": 10, "episodes": {"2": 2, "1": 1}}},
        },
    }
    out_file = tmp_path / "anime-mappings.json"
    save_anime_data(out_file, db)
    loaded = json.loads(out_file.read_text(encoding="utf-8"))

    assert list(loaded.keys()) == ["18", "200"]
    assert list(loaded["200"]["mappings"].keys()) == ["bangumiId", "malId", "syoboiTid"]
    assert list(loaded["200"]["sources"]["baha"]["episodes"].keys()) == ["1", "2", "10", "12.5", "OVA"]
    assert list(loaded["200"]["sources"]["baha"]["skips"].keys()) == ["100", "900"]


def test_save_crawler_state_sorts_by_baha_id(tmp_path: Path):
    state: dict = {"tracked_baha": {}}
    record_tracked_baha(state, baha_id=1000, sn=500, statuses=["FINISHED"], ani_list_ids=[30, 10], ref_sn=500, episode_text="共12集")
    record_tracked_baha(state, baha_id=200, sn=100, statuses=["RELEASING"], ani_list_ids=[5], ref_sn=100, episode_text="第03集")

    state_file = tmp_path / "crawler_state.json"
    save_crawler_state(state_file, state)
    loaded = json.loads(state_file.read_text(encoding="utf-8"))

    assert list(loaded["tracked_baha"].keys()) == ["200", "1000"]
    assert loaded["tracked_baha"]["1000"]["aniListIds"] == [10, 30]
    assert loaded["tracked_baha"]["1000"]["refSn"] == 500
    assert loaded["tracked_baha"]["1000"]["episodeText"] == "共12集"


def test_save_unmatched_sorts_by_baha_id_and_sn(tmp_path: Path):
    items = [
        {"bahaId": 500, "sn": 20},
        {"bahaId": 100, "sn": 30},
        {"bahaId": 100, "sn": 10},
    ]
    unmatched_file = tmp_path / "unmatched.json"
    save_unmatched(unmatched_file, items)
    loaded = json.loads(unmatched_file.read_text(encoding="utf-8"))
    assert [(x["bahaId"], x["sn"]) for x in loaded] == [(100, 10), (100, 30), (500, 20)]


def test_should_skip_list_item():
    state: dict = {"tracked_baha": {}}
    record_tracked_baha(state, baha_id=10, sn=1001, statuses=["FINISHED"], ani_list_ids=[1], ref_sn=1000, episode_text="共12集")
    record_tracked_baha(state, baha_id=20, sn=2001, statuses=["RELEASING"], ani_list_ids=[2], ref_sn=2000, episode_text="第05集")
    idx = build_tracked_sn_index(state)

    assert should_skip_list_item(idx, sn=1000, episode_text="共12集") is True
    assert should_skip_list_item(idx, sn=1000, episode_text="共13集") is False
    assert should_skip_list_item(idx, sn=1000, episode_text="共12集", force=True) is False
    assert should_skip_list_item(idx, sn=2000, episode_text="第05集") is False
    assert should_skip_list_item(idx, sn=9999, episode_text="共12集") is False


def test_resolve_base_input_path(tmp_path: Path):
    input_dir = tmp_path / "data" / "input"
    output_dir = tmp_path / "data" / "output"
    input_dir.mkdir(parents=True)
    output_dir.mkdir(parents=True)

    output_file = output_dir / "anime-mappings.json"
    input_file = input_dir / "anime-mappings.json"

    assert resolve_base_input_path("auto", input_dir, output_file) == output_file

    input_file.write_text("{}", encoding="utf-8")
    assert resolve_base_input_path("auto", input_dir, output_file) == input_file
    assert resolve_base_input_path("output", input_dir, output_file) == output_file
    assert resolve_base_input_path("input", input_dir, output_file) == input_file
