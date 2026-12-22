from __future__ import annotations

import logging
import math
import time
from typing import Any

import requests

from .models import AniListMedia
from .utils import to_date

logger = logging.getLogger(__name__)

ANILIST_API_URL = "https://graphql.anilist.co"

MEDIA_FIELDS = (
    "id idMal title { romaji english native } status "
    "format episodes seasonYear startDate { year month day }"
)

GQL_SEARCH = """
query ($s: String) {
  Page(page: 1, perPage: 10) {
    media(search: $s, type: ANIME, sort: SEARCH_MATCH) {
      id idMal
      title { romaji english native }
      status episodes seasonYear
      startDate { year month day }
      format
      externalLinks { url site }
    }
  }
}
"""

GQL_SEARCH_RANGE = """
query ($start: FuzzyDateInt, $end: FuzzyDateInt) {
  Page(page: 1, perPage: 100) {
    media(
      startDate_greater: $start,
      startDate_lesser: $end,
      type: ANIME,
      format_in: [TV, TV_SHORT, ONA, OVA, SPECIAL, MOVIE]
    ) {
      id idMal
      title { romaji english native }
      status episodes seasonYear format
      startDate { year month day }
      externalLinks { url site }
    }
  }
}
"""

GQL_SEQUEL_CHAIN = f"""
query ($id: Int) {{
  Media(id: $id) {{
    {MEDIA_FIELDS}
    relations {{
      edges {{
        relationType(version: 2)
        node {{
          {MEDIA_FIELDS}
          relations {{
            edges {{
              relationType(version: 2)
              node {{
                {MEDIA_FIELDS}
                relations {{
                  edges {{
                    relationType(version: 2)
                    node {{
                      {MEDIA_FIELDS}
                    }}
                  }}
                }}
              }}
            }}
          }}
        }}
      }}
    }}
  }}
}}
"""

TARGET_FORMATS = {"TV", "TV_SHORT", "ONA", "OVA", "SPECIAL", "MOVIE"}
TARGET_RELATIONS = {"SEQUEL", "PREQUEL", "PARENT", "SIDE_STORY", "SPIN_OFF"}


class AniListClient:
    def __init__(self, request_delay: float = 0.75, max_retries: int = 5) -> None:
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
        )
        self._last_request_at = 0.0

    def request(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        variables = variables or {}
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                self._last_request_at = time.monotonic()
                resp = self.session.post(
                    ANILIST_API_URL,
                    json={"query": query, "variables": variables},
                    timeout=20,
                )

                if resp.status_code == 429:
                    retry_after = int(resp.headers.get("Retry-After", "60"))
                    logger.warning("AniList rate limited (429). Sleeping %ss...", retry_after)
                    time.sleep(retry_after + 1)
                    continue

                if resp.status_code >= 500:
                    delay = (2**attempt) * 3
                    logger.warning("AniList HTTP %s, retrying in %ss...", resp.status_code, delay)
                    time.sleep(delay)
                    continue

                resp.raise_for_status()
                payload = resp.json()
                if payload.get("errors"):
                    raise RuntimeError(f"AniList GraphQL error: {payload['errors']}")

                remaining = resp.headers.get("X-RateLimit-Remaining")
                if remaining is not None and remaining.isdigit() and int(remaining) <= 3:
                    time.sleep(2.0)

                return payload.get("data") or {}
            except requests.RequestException as exc:
                last_err = exc
                delay = (2**attempt) * 3
                logger.warning("AniList request error (%s), retrying in %ss...", exc, delay)
                time.sleep(delay)

        raise RuntimeError(f"AniList API failed after retries: {last_err}")

    def search(self, term: str) -> list[AniListMedia]:
        data = self.request(GQL_SEARCH, {"s": term})
        raw_list = (data.get("Page") or {}).get("media") or []
        return [AniListMedia.from_graphql(item) for item in raw_list]

    def search_by_date_range(self, start_int: int, end_int: int) -> list[AniListMedia]:
        data = self.request(GQL_SEARCH_RANGE, {"start": start_int, "end": end_int})
        raw_list = (data.get("Page") or {}).get("media") or []
        return [AniListMedia.from_graphql(item) for item in raw_list]

    def get_sequel_chain(self, media_id: int) -> list[AniListMedia]:
        data = self.request(GQL_SEQUEL_CHAIN, {"id": media_id})
        root_raw = data.get("Media")
        if not root_raw:
            return []

        root = AniListMedia.from_graphql(root_raw)
        visited: dict[int, AniListMedia] = {}

        def traverse(node: AniListMedia | None) -> None:
            if not node or node.id in visited:
                return
            visited[node.id] = node
            for rel_type, rel_node in node.relations:
                if rel_type in TARGET_RELATIONS:
                    traverse(rel_node)

        traverse(root)

        result = [m for m in visited.values() if m.format in TARGET_FORMATS]
        result.sort(
            key=lambda m: (
                to_date(m.start_date, maximize=True).toordinal()
                if to_date(m.start_date, maximize=True)
                else math.inf
            )
        )
        return result
