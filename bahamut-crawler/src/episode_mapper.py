from __future__ import annotations

import math
from typing import Any

from .models import AniListMedia, PageEpisodeItem, SeasonSection


def calculate_offsets(
    chain: list[AniListMedia],
    target_id: int,
    anchor_start: int,
    ui_state: dict[int, int | None] | None = None,
) -> list[AniListMedia]:
    """Port of SeriesLogic.calculateOffsets()."""
    ui_state = ui_state or {}
    anchor_index = next((idx for idx, m in enumerate(chain) if m.id == target_id), -1)
    if anchor_index == -1:
        return chain

    base_start = anchor_start
    if ui_state.get(target_id) is not None:
        base_start = int(ui_state[target_id])  # type: ignore[arg-type]
    chain[anchor_index].calculated_start = base_start

    # Backward propagation
    next_valid_start = chain[anchor_index].calculated_start
    if next_valid_start is None:
        next_valid_start = base_start

    for i in range(anchor_index - 1, -1, -1):
        current = chain[i]
        ep_count = current.episodes if current.episodes is not None else 12

        if ui_state.get(current.id) is not None:
            current.calculated_start = int(ui_state[current.id])  # type: ignore[arg-type]
        else:
            current.calculated_start = next_valid_start - ep_count

        is_rule_active = (
            len(ui_state) == 0 or current.id in ui_state or current.id == target_id
        )
        if is_rule_active:
            next_valid_start = current.calculated_start

    # Forward propagation
    prev_valid_start = chain[anchor_index].calculated_start
    if prev_valid_start is None:
        prev_valid_start = base_start
    prev_valid_episodes: int | float = chain[anchor_index].episodes or math.inf

    for i in range(anchor_index + 1, len(chain)):
        current = chain[i]

        if ui_state.get(current.id) is not None:
            current.calculated_start = int(ui_state[current.id])  # type: ignore[arg-type]
        elif prev_valid_episodes == math.inf or prev_valid_start == math.inf:
            current.calculated_start = math.inf
        else:
            current.calculated_start = prev_valid_start + prev_valid_episodes

        is_rule_active = (
            len(ui_state) == 0 or current.id in ui_state or current.id == target_id
        )
        if is_rule_active:
            prev_valid_start = current.calculated_start
            prev_valid_episodes = current.episodes or math.inf

    return chain


def build_entry_from_media(
    media: AniListMedia,
    baha_id: int,
    episodes: dict[str, int],
    existing_entry: dict[str, Any] | None = None,
    replace_episodes: bool = False,
) -> dict[str, Any]:
    """Build a MappingEntry dict matching anime-mappings.json schema."""
    existing_mappings = dict((existing_entry or {}).get("mappings") or {})
    if media.id_mal is not None:
        existing_mappings["malId"] = media.id_mal
    if media.syoboi_tid is not None:
        existing_mappings["syoboiTid"] = media.syoboi_tid

    existing_baha = ((existing_entry or {}).get("sources") or {}).get("baha") or {}
    existing_skips = existing_baha.get("skips")

    if replace_episodes:
        merged_episodes = dict(episodes)
    else:
        base_eps = (
            dict(existing_baha.get("episodes") or {})
            if existing_baha.get("bahaId") == baha_id
            else {}
        )
        base_eps.update(episodes)
        merged_episodes = base_eps

    existing_title = (existing_entry or {}).get("title") or {}
    native_title = media.title_native or media.title_romaji or existing_title.get("native") or ""
    romaji_title = media.title_romaji or media.title_native or existing_title.get("romaji") or ""

    baha_source: dict[str, Any] = {
        "bahaId": baha_id,
        "episodes": merged_episodes,
    }
    if existing_skips:
        baha_source["skips"] = dict(existing_skips)

    return {
        "aniListId": media.id,
        "title": {
            "native": native_title,
            "romaji": romaji_title,
        },
        "type": media.format or (existing_entry or {}).get("type") or "TV",
        "mappings": existing_mappings,
        "sources": {
            "baha": baha_source,
        },
    }


def build_entries_from_chain(
    chain: list[AniListMedia],
    baha_id: int,
    page_episodes: list[PageEpisodeItem],
    current_sn: int | None = None,
    existing_db: dict[str, Any] | None = None,
    ui_state: dict[int, int | None] | None = None,
    replace_episodes: bool = False,
) -> list[dict[str, Any]]:
    """Port of buildEntriesFromChain()."""
    has_ui_state = bool(ui_state)
    entries: list[dict[str, Any]] = []

    for item in chain:
        if has_ui_state and ui_state is not None and item.id not in ui_state:
            continue

        m_start = item.calculated_start
        if m_start is None or math.isinf(m_start):
            continue

        m_end = (m_start + item.episodes - 1) if item.episodes else math.inf
        episodes: dict[str, int] = {}

        for ep in page_episodes:
            if ep.is_decimal or ep.numeric_ep is None:
                continue
            if m_start <= ep.numeric_ep <= m_end:
                ani_ep = int(ep.numeric_ep) - int(m_start) + 1
                episodes[str(ani_ep)] = ep.sn

        if (
            not episodes
            and current_sn is not None
            and (len(page_episodes) == 0 or item.episodes == 1 or item.format == "MOVIE")
        ):
            episodes["1"] = current_sn

        raw_existing = (existing_db or {}).get(str(item.id))
        existing_entry = raw_existing if isinstance(raw_existing, dict) else None

        entries.append(
            build_entry_from_media(item, baha_id, episodes, existing_entry, replace_episodes)
        )

    return entries


def map_series_entries(
    target_media: AniListMedia,
    chain: list[AniListMedia],
    baha_id: int,
    page_episodes: list[PageEpisodeItem],
    current_sn: int | None = None,
    existing_db: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Port of App.bindSeries() offset + overlap + fallback logic."""
    working_chain = list(chain) if chain else []
    if not any(m.id == target_media.id for m in working_chain):
        working_chain.append(target_media)

    int_eps = [
        int(ep.numeric_ep)
        for ep in page_episodes
        if not ep.is_decimal and ep.numeric_ep is not None
    ]
    page_min = min(int_eps) if int_eps else None
    page_max = max(int_eps) if int_eps else None
    anchor_start = page_min if page_min is not None else 1

    calculate_offsets(working_chain, target_media.id, anchor_start)

    target_in_chain = next((m for m in working_chain if m.id == target_media.id), None)
    target_start = target_in_chain.calculated_start if target_in_chain else None

    matched_chain: list[AniListMedia] = []
    for m in working_chain:
        if m.calculated_start is None or math.isinf(m.calculated_start):
            continue
        m_start = m.calculated_start
        m_end = (m_start + m.episodes) if m.episodes else 999999

        if page_max is not None and page_max > 0 and page_min is not None:
            is_overlapping = m_start <= page_max and m_end >= page_min
        else:
            is_overlapping = False

        if (
            target_start is not None
            and page_min is not None
            and target_start == page_min
            and m_start < target_start
        ):
            is_overlapping = False

        if m.id == target_media.id or is_overlapping:
            matched_chain.append(m)

    entries = build_entries_from_chain(
        chain=matched_chain,
        baha_id=baha_id,
        page_episodes=page_episodes,
        current_sn=current_sn,
        existing_db=existing_db,
        replace_episodes=False,
    )

    if not entries:
        target_media.calculated_start = anchor_start
        entries = build_entries_from_chain(
            chain=[target_media],
            baha_id=baha_id,
            page_episodes=page_episodes,
            current_sn=current_sn,
            existing_db=existing_db,
            replace_episodes=False,
        )

    return entries


DUB_KEYWORDS = (
    "中文配音",
    "國語配音",
    "台語配音",
    "粵語配音",
    "英語配音",
    "中配",
    "國配",
    "粵配",
)


def is_dub_section(label: str) -> bool:
    normalized = label.strip()
    return any(kw in normalized for kw in DUB_KEYWORDS)


def classify_extra_formats(label: str) -> set[str] | None:
    """Return target AniList formats for extra sections, or None if main section."""
    normalized = label.strip().upper()
    if not normalized or normalized == "本篇":
        return None
    if "劇場版" in label or "電影" in label:
        return {"MOVIE"}
    if "OVA" in normalized or "OAD" in normalized:
        return {"OVA", "SPECIAL"}
    if any(kw in label for kw in ("特別篇", "番外篇", "總集篇")) or normalized in ("SP", "SPECIAL"):
        return {"SPECIAL", "OVA", "ONA"}
    return None


def map_all_sections(
    target_media: AniListMedia,
    chain: list[AniListMedia],
    baha_id: int,
    sections: list[SeasonSection],
    current_sn: int | None = None,
    existing_db: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Map all non-dub <section class='season'> blocks to AniList entries.

    Returns (entries, unmatched_sections).
    """
    if not sections:
        entries = map_series_entries(
            target_media=target_media,
            chain=chain,
            baha_id=baha_id,
            page_episodes=[],
            current_sn=current_sn,
            existing_db=existing_db,
        )
        return entries, []

    non_dub = [s for s in sections if not is_dub_section(s.label)]
    active_sections = non_dub if non_dub else sections

    main_sections: list[SeasonSection] = []
    extra_sections: list[SeasonSection] = []
    for sec in active_sections:
        if classify_extra_formats(sec.label) is None:
            main_sections.append(sec)
        else:
            extra_sections.append(sec)

    if not main_sections and extra_sections:
        main_sections.append(extra_sections.pop(0))

    entries: list[dict[str, Any]] = []
    used_ani_ids: set[int] = set()
    unmatched_sections: list[dict[str, Any]] = []

    # 1. Map main section(s)
    if main_sections:
        first_main = main_sections[0]
        main_entries = map_series_entries(
            target_media=target_media,
            chain=chain,
            baha_id=baha_id,
            page_episodes=first_main.episodes,
            current_sn=current_sn,
            existing_db=existing_db,
        )
        entries.extend(main_entries)
        used_ani_ids.update(e["aniListId"] for e in main_entries)

        # Handle additional main season blocks (e.g. 第二季 restarting at 1)
        for sec in main_sections[1:]:
            unused_tv = [
                m
                for m in chain
                if m.id not in used_ani_ids and m.format in ("TV", "TV_SHORT", "ONA")
            ]
            if not unused_tv:
                unmatched_sections.append(
                    {
                        "sectionLabel": sec.label,
                        "episodeCount": len(sec.episodes),
                        "reason": "no_unused_main_season_in_chain",
                    }
                )
                continue
            next_media = unused_tv[0]
            sub_entries = map_series_entries(
                target_media=next_media,
                chain=chain,
                baha_id=baha_id,
                page_episodes=sec.episodes,
                current_sn=sec.episodes[0].sn if sec.episodes else None,
                existing_db=existing_db,
            )
            for se in sub_entries:
                if se["aniListId"] not in used_ani_ids:
                    entries.append(se)
                    used_ani_ids.add(se["aniListId"])

    # 2. Map extra sections (特別篇 / OVA / 劇場版)
    for sec in extra_sections:
        target_formats = classify_extra_formats(sec.label) or {"SPECIAL", "OVA", "MOVIE"}
        candidates = [
            m for m in chain if m.id not in used_ani_ids and m.format in target_formats
        ]
        int_eps = [
            int(ep.numeric_ep)
            for ep in sec.episodes
            if not ep.is_decimal and ep.numeric_ep is not None
        ]
        ep_count = len(int_eps)

        matched_extra: AniListMedia | None = None
        exact_ep_matches = [c for c in candidates if ep_count > 0 and c.episodes == ep_count]
        if len(exact_ep_matches) == 1:
            matched_extra = exact_ep_matches[0]
        elif len(candidates) == 1 and (
            candidates[0].episodes is None or ep_count == 0 or candidates[0].episodes >= ep_count
        ):
            matched_extra = candidates[0]

        if not matched_extra:
            unmatched_sections.append(
                {
                    "sectionLabel": sec.label,
                    "episodeCount": len(sec.episodes),
                    "candidates": [
                        {
                            "aniListId": c.id,
                            "native": c.title_native,
                            "romaji": c.title_romaji,
                            "format": c.format,
                            "episodes": c.episodes,
                        }
                        for c in candidates[:5]
                    ],
                }
            )
            continue

        used_ani_ids.add(matched_extra.id)
        matched_extra.calculated_start = min(int_eps) if int_eps else 1
        extra_entries = build_entries_from_chain(
            chain=[matched_extra],
            baha_id=baha_id,
            page_episodes=sec.episodes,
            current_sn=sec.episodes[0].sn if sec.episodes else None,
            existing_db=existing_db,
            replace_episodes=False,
        )
        entries.extend(extra_entries)

    return entries, unmatched_sections
