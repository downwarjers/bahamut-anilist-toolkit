from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from src.anilist_client import AniListClient
from src.bahamut_client import BahamutClient, BahamutForbiddenError
from src.episode_mapper import map_all_sections
from src.mal_client import MalClient
from src.matcher import match_baha_to_anilist
from src.models import AnimeListItem
from src.store import (
    build_tracked_sn_index,
    get_ongoing_baha_items,
    load_crawler_state,
    load_json_file,
    merge_entries_into_db,
    record_tracked_baha,
    save_anime_data,
    save_crawler_state,
    save_unmatched,
    should_skip_list_item,
)

logger = logging.getLogger("bahamut_crawler")


def resolve_path(base_dir: Path, raw_path: str) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (base_dir / p).resolve()


def resolve_base_input_path(base_source: str, input_dir: Path, output_file_path: Path) -> Path:
    input_candidate = input_dir / output_file_path.name
    if base_source == "input":
        return input_candidate
    if base_source == "output":
        return output_file_path
    # auto: prefer data/input/<filename> if present, otherwise continue from data/output/<filename>
    return input_candidate if input_candidate.exists() else output_file_path


def is_item_within_cutoff(item: AnimeListItem, cutoff: date) -> bool | None:
    if item.release_year is None:
        return None
    month = item.release_month or 12
    try:
        item_date = date(item.release_year, month, 28)
    except ValueError:
        return None
    return item_date >= cutoff


def enrich_entries_with_syoboi(
    entries: list[dict[str, Any]],
    db: dict[str, Any],
    mal_client: MalClient | None,
) -> None:
    """Populate mappings.syoboiTid from existing DB cache or MyAnimeList."""
    if mal_client is None:
        return

    for entry in entries:
        mappings = entry.setdefault("mappings", {})
        if isinstance(mappings.get("syoboiTid"), int) and mappings["syoboiTid"] > 0:
            continue

        existing = db.get(str(entry["aniListId"]))
        if isinstance(existing, dict):
            existing_tid = (existing.get("mappings") or {}).get("syoboiTid")
            if isinstance(existing_tid, int) and existing_tid > 0:
                mappings["syoboiTid"] = existing_tid
                continue

        mal_id = mappings.get("malId")
        if isinstance(mal_id, int) and mal_id > 0:
            tid = mal_client.fetch_syoboi_tid(mal_id)
            if tid is not None:
                mappings["syoboiTid"] = tid


def process_sn_item(
    sn: int,
    title_hint: str,
    bahamut: BahamutClient,
    anilist: AniListClient,
    mal_client: MalClient | None,
    db: dict[str, Any],
    state: dict[str, Any],
    seen_baha_ids: set[int],
    unmatched: list[dict[str, Any]],
    tolerance_days: int,
    search_range_days: int,
    cutoff_date: date | None = None,
    is_ref: bool = True,
    ref_sn: int | None = None,
    episode_text: str | None = None,
) -> tuple[int, int, bool]:
    """Process a single animeRef/animeVideo sn. Returns (added, updated, processed)."""
    sections, baha_id, _, resolved_sn = bahamut.fetch_video_page(sn, is_ref=is_ref)
    if baha_id is None:
        logger.warning("Could not find bahaId for sn=%s (%s), skipping.", sn, title_hint)
        return 0, 0, False

    if baha_id in seen_baha_ids:
        logger.debug("bahaId=%s already processed in this run, skipping sn=%s.", baha_id, sn)
        return 0, 0, False
    seen_baha_ids.add(baha_id)

    baha_data = bahamut.fetch_acg_detail(baha_id)

    if cutoff_date is not None:
        anchor = baha_data.date_tw or baha_data.date_jp
        if anchor and anchor.year:
            check_date = date(anchor.year, anchor.month or 12, anchor.day or 28)
            if check_date < cutoff_date:
                logger.debug(
                    "Skipping bahaId=%s (%s): broadcast date %s < cutoff %s",
                    baha_id,
                    title_hint,
                    check_date,
                    cutoff_date,
                )
                return 0, 0, False

    match_res = match_baha_to_anilist(
        baha_data=baha_data,
        anilist=anilist,
        tolerance_days=tolerance_days,
        search_range_days=search_range_days,
    )

    if not match_res.media:
        logger.info("Unmatched: bahaId=%s sn=%s (%s)", baha_id, sn, title_hint)
        unmatched.append(
            {
                "bahaId": baha_id,
                "sn": sn,
                "bahaTitle": title_hint,
                "nameJp": baha_data.name_jp,
                "nameEn": baha_data.name_en,
                "site": baha_data.site,
                "dateJP": baha_data.date_jp.to_dict() if baha_data.date_jp else None,
                "dateTW": baha_data.date_tw.to_dict() if baha_data.date_tw else None,
                "candidates": [
                    {
                        "aniListId": c.id,
                        "native": c.title_native,
                        "romaji": c.title_romaji,
                        "startDate": c.start_date.to_dict() if c.start_date else None,
                        "format": c.format,
                    }
                    for c in match_res.candidates[:5]
                ],
            }
        )
        return 0, 0, True

    chain = anilist.get_sequel_chain(match_res.media.id)
    entries, unmatched_sections = map_all_sections(
        target_media=match_res.media,
        chain=chain,
        baha_id=baha_id,
        sections=sections,
        current_sn=resolved_sn,
        existing_db=db,
    )
    for sec in unmatched_sections:
        unmatched.append(
            {
                "bahaId": baha_id,
                "sn": resolved_sn,
                "bahaTitle": title_hint,
                **sec,
            }
        )
    enrich_entries_with_syoboi(entries, db, mal_client)

    _, added, updated = merge_entries_into_db(db, entries)

    chain_by_id = {m.id: m for m in chain}
    statuses = [
        chain_by_id[e["aniListId"]].status
        for e in entries
        if e["aniListId"] in chain_by_id and chain_by_id[e["aniListId"]].status
    ]
    if not statuses and match_res.media.status:
        statuses = [match_res.media.status]

    record_tracked_baha(
        state=state,
        baha_id=baha_id,
        sn=resolved_sn,
        statuses=statuses,
        ani_list_ids=[e["aniListId"] for e in entries],
        ref_sn=ref_sn,
        episode_text=episode_text,
    )
    return added, updated, True


def run_crawler(args: argparse.Namespace) -> None:
    config_path = Path(args.config).resolve()
    config_dir = config_path.parent
    config = load_json_file(config_path, {})

    mode = args.mode or config.get("mode", "latest")
    recent_months = args.months if args.months is not None else int(config.get("recent_months", 3))
    latest_pages = args.pages if args.pages is not None else int(config.get("latest_pages", 10))
    base_source = args.base_source or "auto"

    input_dir = resolve_path(config_dir, config.get("input_dir", "data/input"))
    output_path = resolve_path(config_dir, args.output or config.get("output_path", "data/output/anime-mappings.json"))
    unmatched_path = resolve_path(config_dir, args.unmatched or config.get("unmatched_path", "data/output/unmatched.json"))
    state_path = resolve_path(config_dir, args.state or config.get("state_path", "data/output/crawler_state.json"))

    base_db_path = resolve_base_input_path(base_source, input_dir, output_path)
    base_state_path = resolve_base_input_path(base_source, input_dir, state_path)

    tolerance_days = int(config.get("match_tolerance_days", 2))
    search_range_days = int(config.get("search_range_days", 10))
    baha_delay = float(config.get("baha_request_delay_sec", 1.0))
    anilist_delay = float(config.get("anilist_request_delay_sec", 0.75))
    mal_delay = float(config.get("mal_request_delay_sec", 1.5))
    fetch_syoboi = bool(config.get("fetch_syoboi", True)) and not args.skip_syoboi
    max_retries = int(config.get("max_retries", 5))

    cutoff_date: date | None = None
    if args.sn:
        logger.info("Running in TARGETED SN mode (count=%s)", len(args.sn))
    elif mode == "recent":
        cutoff_date = date.today() - timedelta(days=30 * recent_months)
        logger.info("Running in RECENT mode (last %s months, cutoff >= %s)", recent_months, cutoff_date)
    elif mode == "latest":
        logger.info("Running in LATEST mode (top %s pages by release/update order, force=%s)", latest_pages, args.force)
    else:
        logger.info("Running in FULL mode (scanning all Bahamut anime pages)")

    logger.info("Base DB source: %s (exists=%s)", base_db_path, base_db_path.exists())
    logger.info("Base state source: %s (exists=%s)", base_state_path, base_state_path.exists())

    bahamut = BahamutClient(request_delay=baha_delay, max_retries=max_retries)
    anilist = AniListClient(request_delay=anilist_delay, max_retries=max_retries)
    mal_client = MalClient(request_delay=mal_delay, max_retries=max_retries) if fetch_syoboi else None

    db: dict[str, Any] = load_json_file(base_db_path, {})
    state: dict[str, Any] = load_crawler_state(base_state_path)
    sn_index = build_tracked_sn_index(state)
    unmatched: list[dict[str, Any]] = []
    seen_baha_ids: set[int] = set()

    total_added = 0
    total_updated = 0
    processed_count = 0
    skipped_known = 0
    limit = args.limit

    if args.sn:
        for target_sn in args.sn:
            if limit is not None and processed_count >= limit:
                break
            added, updated, did_process = process_sn_item(
                sn=target_sn,
                title_hint=f"sn_{target_sn}",
                bahamut=bahamut,
                anilist=anilist,
                mal_client=mal_client,
                db=db,
                state=state,
                seen_baha_ids=seen_baha_ids,
                unmatched=unmatched,
                tolerance_days=tolerance_days,
                search_range_days=search_range_days,
                cutoff_date=None,
                ref_sn=target_sn,
            )
            total_added += added
            total_updated += updated
            if did_process:
                processed_count += 1
    else:
        def _handle_list_item(item: AnimeListItem) -> None:
            nonlocal total_added, total_updated, processed_count, skipped_known
            if mode == "latest" and should_skip_list_item(
                sn_index, item.sn, item.episode_text, force=args.force
            ):
                skipped_known += 1
                logger.debug(
                    "Skipping known unchanged sn=%s (%s, ep=%s)",
                    item.sn,
                    item.title,
                    item.episode_text,
                )
                return

            added, updated, did_process = process_sn_item(
                sn=item.sn,
                title_hint=item.title,
                bahamut=bahamut,
                anilist=anilist,
                mal_client=mal_client,
                db=db,
                state=state,
                seen_baha_ids=seen_baha_ids,
                unmatched=unmatched,
                tolerance_days=tolerance_days,
                search_range_days=search_range_days,
                cutoff_date=cutoff_date if mode == "recent" else None,
                ref_sn=item.sn,
                episode_text=item.episode_text,
            )
            total_added += added
            total_updated += updated
            if did_process:
                processed_count += 1

        if mode == "latest":
            logger.info("Fetching homepage #blockAnimeNewArrive (new & re-released anime)...")
            try:
                new_arrive_items = bahamut.fetch_new_arrive_items()
                logger.info("Found %s items in homepage #blockAnimeNewArrive.", len(new_arrive_items))
            except BahamutForbiddenError as exc:
                logger.warning(
                    "Homepage #blockAnimeNewArrive blocked (%s); continuing with animeList.php scan.",
                    exc,
                )
                new_arrive_items = []
            for item in new_arrive_items:
                if limit is not None and processed_count >= limit:
                    logger.info("Reached --limit %s during #blockAnimeNewArrive scan.", limit)
                    break
                _handle_list_item(item)

        page = 1
        max_page = 1
        consecutive_old_pages = 0

        while page <= max_page and (limit is None or processed_count < limit):
            if mode == "latest" and page > latest_pages:
                logger.info("Reached --pages %s limit, stopping list scan.", latest_pages)
                break

            logger.info("Fetching animeList page %s / %s...", page, max_page if page > 1 else "?")
            items, discovered_max_page = bahamut.fetch_anime_list_page(page=page, sort=1)
            max_page = max(max_page, discovered_max_page)
            if mode == "latest":
                max_page = min(max_page, latest_pages)

            if not items:
                break

            page_has_recent = False
            for item in items:
                if limit is not None and processed_count >= limit:
                    break

                if mode == "recent" and cutoff_date is not None:
                    within = is_item_within_cutoff(item, cutoff_date)
                    if within is False:
                        continue
                    page_has_recent = True
                else:
                    page_has_recent = True

                _handle_list_item(item)

            if limit is not None and processed_count >= limit:
                logger.info("Reached --limit %s, stopping list scan.", limit)
                break

            if mode == "recent" and cutoff_date is not None:
                if not page_has_recent:
                    consecutive_old_pages += 1
                    if consecutive_old_pages >= 2:
                        logger.info("Reached 2 consecutive pages older than %s, stopping pagination.", cutoff_date)
                        break
                else:
                    consecutive_old_pages = 0

            page += 1

    # In recent or latest mode, also refresh ongoing (RELEASING / NOT_YET_RELEASED) tracked items
    if not args.sn and mode in ("recent", "latest") and (limit is None or processed_count < limit):
        ongoing_items = get_ongoing_baha_items(state)
        if ongoing_items:
            logger.info("Checking %s ongoing tracked series for new episodes...", len(ongoing_items))
        for baha_id, sn in ongoing_items:
            if limit is not None and processed_count >= limit:
                break
            if baha_id in seen_baha_ids:
                continue
            added, updated, did_process = process_sn_item(
                sn=sn,
                title_hint=f"ongoing_baha_{baha_id}",
                bahamut=bahamut,
                anilist=anilist,
                mal_client=mal_client,
                db=db,
                state=state,
                seen_baha_ids=seen_baha_ids,
                unmatched=unmatched,
                tolerance_days=tolerance_days,
                search_range_days=search_range_days,
                cutoff_date=None,  # Already tracked ongoing series bypasses start-date cutoff
                is_ref=False,
            )
            total_added += added
            total_updated += updated
            if did_process:
                processed_count += 1

    logger.info(
        "Done. Processed=%s, SkippedKnown=%s, Added=%s, Updated=%s, Unmatched=%s",
        processed_count,
        skipped_known,
        total_added,
        total_updated,
        len(unmatched),
    )

    if args.dry_run:
        logger.info("Dry run enabled; skipping file writes.")
        return

    save_anime_data(output_path, db)
    save_crawler_state(state_path, state)
    save_unmatched(unmatched_path, unmatched)
    logger.info("Saved %s, %s, and %s", output_path, state_path, unmatched_path)


def build_parser() -> argparse.ArgumentParser:
    default_config = str((Path(__file__).resolve().parent / "config.json"))
    parser = argparse.ArgumentParser(
        description="Crawl Bahamut Anime Crazy and generate/update AniList mapping anime-mappings.json"
    )
    parser.add_argument("--mode", choices=["full", "recent", "latest"], help="Crawl mode (full, recent, or latest)")
    parser.add_argument("--months", type=int, help="Number of recent months to crawl in recent mode")
    parser.add_argument("--pages", type=int, help="Number of pages to scan in latest mode")
    parser.add_argument("--sn", type=int, nargs="+", help="Target specific animeRef/animeVideo SN(s) directly")
    parser.add_argument("--force", action="store_true", help="Do not skip known unchanged items in latest mode")
    parser.add_argument(
        "--base-source",
        choices=["auto", "input", "output"],
        default="auto",
        help="Where to read initial anime-mappings/crawler_state (default: auto)",
    )
    parser.add_argument("--config", default=default_config, help="Path to config.json")
    parser.add_argument("--output", help="Override output anime-mappings.json path")
    parser.add_argument("--unmatched", help="Override unmatched.json path")
    parser.add_argument("--state", help="Override crawler_state.json path")
    parser.add_argument("--limit", type=int, help="Max number of works to process (for testing)")
    parser.add_argument("--skip-syoboi", action="store_true", help="Skip fetching Syoboi TID from MyAnimeList")
    parser.add_argument("--dry-run", action="store_true", help="Do not write output files")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    run_crawler(args)


if __name__ == "__main__":
    main()
