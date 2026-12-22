import math

from src.episode_mapper import (
    build_entries_from_chain,
    calculate_offsets,
    map_all_sections,
    map_series_entries,
)
from src.models import AniListMedia, PageEpisodeItem, SeasonSection


def _make_seasons():
    s1 = AniListMedia(
        id=16498,
        id_mal=16498,
        syoboi_tid=2980,
        title_native="進撃の巨人",
        title_romaji="Shingeki no Kyojin",
        format="TV",
        episodes=12,
    )
    s2 = AniListMedia(
        id=20958,
        id_mal=25777,
        syoboi_tid=4450,
        title_native="進撃の巨人 Season 2",
        title_romaji="Shingeki no Kyojin Season 2",
        format="TV",
        episodes=12,
    )
    s3 = AniListMedia(
        id=99147,
        id_mal=35760,
        title_native="進撃の巨人 Season 3",
        title_romaji="Shingeki no Kyojin Season 3",
        format="TV",
        episodes=None,
    )
    return s1, s2, s3


def test_calculate_offsets_forward_and_backward():
    s1, s2, s3 = _make_seasons()
    chain = [s1, s2, s3]
    calculate_offsets(chain, 20958, 13)
    assert chain[0].calculated_start == 1
    assert chain[1].calculated_start == 13
    assert chain[2].calculated_start == 25


def test_calculate_offsets_infinity_propagation():
    s1, s2, _ = _make_seasons()
    s1.episodes = None
    chain = [s1, s2]
    calculate_offsets(chain, 16498, 1)
    assert chain[0].calculated_start == 1
    assert math.isinf(chain[1].calculated_start)


def test_build_entries_from_chain_strict_format_and_skips_decimals():
    s1, s2, _ = _make_seasons()
    chain = [s1, s2]
    calculate_offsets(chain, 16498, 1)

    page_episodes = [
        PageEpisodeItem(sn=11590, label="1", numeric_ep=1, is_decimal=False),
        PageEpisodeItem(sn=11591, label="2", numeric_ep=2, is_decimal=False),
        PageEpisodeItem(sn=11602, label="12.5", numeric_ep=12.5, is_decimal=True),
        PageEpisodeItem(sn=12001, label="13", numeric_ep=13, is_decimal=False),
        PageEpisodeItem(sn=12002, label="14", numeric_ep=14, is_decimal=False),
    ]

    entries = build_entries_from_chain(chain=chain, baha_id=953, page_episodes=page_episodes)
    assert len(entries) == 2
    assert entries[0] == {
        "aniListId": 16498,
        "title": {"native": "進撃の巨人", "romaji": "Shingeki no Kyojin"},
        "type": "TV",
        "mappings": {"malId": 16498, "syoboiTid": 2980},
        "sources": {
            "baha": {
                "bahaId": 953,
                "episodes": {"1": 11590, "2": 11591},
            }
        },
    }
    assert entries[1]["sources"]["baha"]["episodes"] == {"1": 12001, "2": 12002}
    assert "bahaStart" not in entries[0]


def test_map_series_entries_movie_fallback():
    movie = AniListMedia(
        id=32397,
        title_native="劇場版",
        title_romaji="Movie",
        format="MOVIE",
        episodes=1,
    )
    entries = map_series_entries(
        target_media=movie,
        chain=[movie],
        baha_id=888,
        page_episodes=[],
        current_sn=99901,
    )
    assert len(entries) == 1
    assert entries[0]["sources"]["baha"]["episodes"] == {"1": 99901}


def test_map_all_sections_ignores_dub_and_maps_extra_special():
    s1, _, _ = _make_seasons()
    sp = AniListMedia(
        id=99900,
        id_mal=99900,
        title_native="進撃の巨人 特別篇",
        title_romaji="Shingeki no Kyojin Special",
        format="SPECIAL",
        episodes=2,
    )
    sections = [
        SeasonSection(
            label="本篇",
            episodes=[
                PageEpisodeItem(sn=11590, label="1", numeric_ep=1, is_decimal=False),
                PageEpisodeItem(sn=11591, label="2", numeric_ep=2, is_decimal=False),
            ],
        ),
        SeasonSection(
            label="特別篇",
            episodes=[
                PageEpisodeItem(sn=33766, label="1", numeric_ep=1, is_decimal=False),
                PageEpisodeItem(sn=33767, label="2", numeric_ep=2, is_decimal=False),
            ],
        ),
        SeasonSection(
            label="中文配音",
            episodes=[
                PageEpisodeItem(sn=44001, label="1", numeric_ep=1, is_decimal=False),
            ],
        ),
    ]

    entries, unmatched = map_all_sections(
        target_media=s1,
        chain=[s1, sp],
        baha_id=953,
        sections=sections,
        current_sn=11590,
    )
    assert unmatched == []
    assert len(entries) == 2

    by_id = {e["aniListId"]: e for e in entries}
    assert by_id[16498]["sources"]["baha"] == {
        "bahaId": 953,
        "episodes": {"1": 11590, "2": 11591},
    }
    assert by_id[99900]["sources"]["baha"] == {
        "bahaId": 953,
        "episodes": {"1": 33766, "2": 33767},
    }


def test_map_all_sections_logs_ambiguous_extra_to_unmatched():
    s1, _, _ = _make_seasons()
    sp1 = AniListMedia(
        id=99901,
        title_native="SP A",
        title_romaji="SP A",
        format="SPECIAL",
        episodes=2,
    )
    sp2 = AniListMedia(
        id=99902,
        title_native="SP B",
        title_romaji="SP B",
        format="SPECIAL",
        episodes=2,
    )
    sections = [
        SeasonSection(
            label="本篇",
            episodes=[
                PageEpisodeItem(sn=11590, label="1", numeric_ep=1, is_decimal=False),
            ],
        ),
        SeasonSection(
            label="特別篇",
            episodes=[
                PageEpisodeItem(sn=33766, label="1", numeric_ep=1, is_decimal=False),
                PageEpisodeItem(sn=33767, label="2", numeric_ep=2, is_decimal=False),
            ],
        ),
    ]

    entries, unmatched = map_all_sections(
        target_media=s1,
        chain=[s1, sp1, sp2],
        baha_id=953,
        sections=sections,
        current_sn=11590,
    )
    assert len(entries) == 1
    assert entries[0]["aniListId"] == 16498
    assert len(unmatched) == 1
    assert unmatched[0]["sectionLabel"] == "特別篇"
    assert unmatched[0]["episodeCount"] == 2
    assert len(unmatched[0]["candidates"]) == 2
