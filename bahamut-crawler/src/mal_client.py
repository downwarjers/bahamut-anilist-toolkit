from __future__ import annotations

import logging
import re
import time

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

MAL_ANIME_URL = "https://myanimelist.net/anime/"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
}


def parse_syoboi_tid_from_mal_html(html: str) -> int | None:
    """Extract Syoboi TID from MyAnimeList anime page HTML.

    Mirrors MalClient.fetchSyoboiTid() in bahamut-anime-to-anilist-sync/bahamut-sync/src/infra/api/malClient.ts.
    """
    soup = BeautifulSoup(html, "lxml")
    syoboi_el = soup.select_one('a[href*="cal.syoboi.jp/tid/"]')
    if not syoboi_el:
        return None

    href = str(syoboi_el.get("href") or "")
    match = re.search(r"cal\.syoboi\.jp/tid/(\d+)", href)
    if not match:
        return None

    tid = int(match.group(1))
    return tid if tid > 0 else None


class MalClient:
    def __init__(self, request_delay: float = 1.5, max_retries: int = 5) -> None:
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self._last_request_at = 0.0
        self._cache: dict[int, int | None] = {}

    def fetch_syoboi_tid(self, mal_id: int) -> int | None:
        if mal_id <= 0:
            return None
        if mal_id in self._cache:
            return self._cache[mal_id]

        url = f"{MAL_ANIME_URL}{mal_id}"
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)

        for attempt in range(self.max_retries):
            try:
                self._last_request_at = time.monotonic()
                resp = self.session.get(url, timeout=20)
                if resp.status_code == 404:
                    self._cache[mal_id] = None
                    return None
                if resp.status_code in (429, 500, 502, 503, 504):
                    delay = (2**attempt) * 3
                    logger.warning("MAL HTTP %s for malId=%s, retrying in %ss", resp.status_code, mal_id, delay)
                    time.sleep(delay)
                    continue
                resp.raise_for_status()
                tid = parse_syoboi_tid_from_mal_html(resp.text)
                if tid is None:
                    logger.debug("No Syoboi link found on MAL page (malId=%s)", mal_id)
                else:
                    logger.info("[MAL->Syoboi] malId=%s -> syoboiTid=%s", mal_id, tid)
                self._cache[mal_id] = tid
                return tid
            except requests.RequestException as exc:
                delay = (2**attempt) * 3
                logger.warning("MAL request error (%s) for malId=%s, retrying in %ss", exc, mal_id, delay)
                time.sleep(delay)

        logger.warning("Failed to fetch Syoboi TID from MAL after retries (malId=%s)", mal_id)
        return None
