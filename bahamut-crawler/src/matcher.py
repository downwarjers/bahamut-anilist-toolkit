from __future__ import annotations

import logging
from dataclasses import dataclass, field

from .anilist_client import AniListClient
from .models import AniListMedia, BahaData
from .utils import extract_domain, get_fuzzy_date_range, is_date_close_enough

logger = logging.getLogger(__name__)


@dataclass
class MatchResult:
    media: AniListMedia | None
    strategy: str | None = None
    candidates: list[AniListMedia] = field(default_factory=list)


def match_baha_to_anilist(
    baha_data: BahaData,
    anilist: AniListClient,
    tolerance_days: int = 2,
    search_range_days: int = 10,
) -> MatchResult:
    """Port of App.tryAutoBind() strategies: NameSearch and DateRangeDomainSearch."""
    candidates_by_id: dict[int, AniListMedia] = {}

    # Strategy 1: NameSearch
    terms = [t for t in (baha_data.name_en, baha_data.name_jp) if t]
    for term in terms:
        try:
            results = anilist.search(term)
            for media in results:
                candidates_by_id.setdefault(media.id, media)

            for media in results:
                if is_date_close_enough(baha_data.date_jp, media.start_date, tolerance_days) or (
                    is_date_close_enough(baha_data.date_tw, media.start_date, tolerance_days)
                ):
                    logger.info("[NameSearch] Matched bahaId=%s -> aniListId=%s (%s)",
                                baha_data.baha_id, media.id, media.title_native or media.title_romaji)
                    return MatchResult(
                        media=media,
                        strategy="NameSearch",
                        candidates=list(candidates_by_id.values()),
                    )
        except Exception as exc:
            logger.warning("[NameSearch] Error searching '%s': %s", term, exc)

    # Strategy 2: DateRangeDomainSearch
    anchor_date = baha_data.date_jp or baha_data.date_tw
    if baha_data.site and anchor_date:
        date_range = get_fuzzy_date_range(anchor_date, search_range_days)
        if date_range:
            start_int, end_int = date_range
            try:
                results = anilist.search_by_date_range(start_int, end_int)
                for media in results:
                    domain_match = any(
                        baha_data.site in extract_domain(link.get("url"))
                        for link in media.external_links
                    )
                    date_match = is_date_close_enough(
                        baha_data.date_jp, media.start_date, tolerance_days
                    ) or is_date_close_enough(
                        baha_data.date_tw, media.start_date, tolerance_days
                    )
                    if domain_match and date_match:
                        logger.info(
                            "[DateRangeDomainSearch] Matched bahaId=%s -> aniListId=%s (%s)",
                            baha_data.baha_id,
                            media.id,
                            media.title_native or media.title_romaji,
                        )
                        return MatchResult(
                            media=media,
                            strategy="DateRangeDomainSearch",
                            candidates=list(candidates_by_id.values()),
                        )
            except Exception as exc:
                logger.warning("[DateRangeDomainSearch] Error for bahaId=%s: %s", baha_data.baha_id, exc)

    return MatchResult(
        media=None,
        strategy=None,
        candidates=list(candidates_by_id.values()),
    )
