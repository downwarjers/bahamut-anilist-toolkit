from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class FuzzyDate:
    year: int | None = None
    month: int | None = None
    day: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> FuzzyDate | None:
        if not data:
            return None
        year = data.get("year")
        month = data.get("month")
        day = data.get("day")
        if year is None and month is None and day is None:
            return None
        return cls(
            year=int(year) if year is not None else None,
            month=int(month) if month is not None else None,
            day=int(day) if day is not None else None,
        )

    def to_dict(self) -> dict[str, int | None]:
        return {"year": self.year, "month": self.month, "day": self.day}


@dataclass
class PageEpisodeItem:
    sn: int
    label: str
    numeric_ep: float | None
    is_decimal: bool


@dataclass
class SeasonSection:
    label: str
    episodes: list[PageEpisodeItem] = field(default_factory=list)


@dataclass
class AnimeListItem:
    sn: int
    title: str
    baha_id: int | None = None
    release_year: int | None = None
    release_month: int | None = None
    episode_text: str = ""


@dataclass
class BahaData:
    baha_id: int
    name_jp: str = ""
    name_en: str = ""
    site: str = ""
    date_jp: FuzzyDate | None = None
    date_tw: FuzzyDate | None = None


@dataclass
class AniListMedia:
    id: int
    title_native: str = ""
    title_romaji: str = ""
    title_english: str = ""
    format: str = "TV"
    status: str = ""
    episodes: int | None = None
    season_year: int | None = None
    start_date: FuzzyDate | None = None
    id_mal: int | None = None
    syoboi_tid: int | None = None
    external_links: list[dict[str, str]] = field(default_factory=list)
    relations: list[tuple[str, AniListMedia]] = field(default_factory=list)
    calculated_start: int | float | None = None

    @classmethod
    def from_graphql(cls, data: dict[str, Any]) -> AniListMedia:
        title = data.get("title") or {}
        relations_raw = (data.get("relations") or {}).get("edges") or []
        relations: list[tuple[str, AniListMedia]] = []
        for edge in relations_raw:
            rel_type = edge.get("relationType")
            node = edge.get("node")
            if rel_type and isinstance(node, dict):
                relations.append((rel_type, cls.from_graphql(node)))

        return cls(
            id=int(data["id"]),
            title_native=title.get("native") or "",
            title_romaji=title.get("romaji") or "",
            title_english=title.get("english") or "",
            format=data.get("format") or "TV",
            status=data.get("status") or "",
            episodes=data.get("episodes"),
            season_year=data.get("seasonYear"),
            start_date=FuzzyDate.from_dict(data.get("startDate")),
            id_mal=data.get("idMal"),
            external_links=data.get("externalLinks") or [],
            relations=relations,
        )
