from __future__ import annotations

import logging
import os
import re
import time
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup
from curl_cffi import requests as curl_requests
from curl_cffi.requests.exceptions import RequestException

from .models import AnimeListItem, BahaData, PageEpisodeItem, SeasonSection
from .utils import extract_domain, parse_date_str

logger = logging.getLogger(__name__)

BASE_ANI_URL = "https://ani.gamer.com.tw/"
BASE_ACG_URL = "https://acg.gamer.com.tw/"

IMPERSONATE_PROFILES: tuple[str, ...] = ("chrome", "safari")

DEFAULT_HEADERS = {
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,image/apng,*/*;q=0.8,"
        "application/signed-exchange;v=b3;q=0.7"
    ),
    "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.8",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
}


class BahamutForbiddenError(RuntimeError):
    """Raised when Bahamut returns HTTP 403 even after switching TLS fingerprint."""

    def __init__(
        self,
        url: str,
        *,
        server: str = "",
        cf_ray: str = "",
        cf_mitigated: str = "",
        body_snippet: str = "",
    ) -> None:
        self.url = url
        self.status_code = 403
        self.server = server
        self.cf_ray = cf_ray
        self.cf_mitigated = cf_mitigated
        self.body_snippet = body_snippet

        details = [f"status=403"]
        if server:
            details.append(f"server={server}")
        if cf_ray:
            details.append(f"cf-ray={cf_ray}")
        if cf_mitigated:
            details.append(f"cf-mitigated={cf_mitigated}")
        if body_snippet:
            details.append(f"body={body_snippet!r}")
        super().__init__(f"Forbidden fetching {url} ({', '.join(details)})")


def _extract_body_snippet(text: str, max_len: int = 200) -> str:
    compact = re.sub(r"\s+", " ", (text or "")).strip()
    if len(compact) > max_len:
        return compact[:max_len] + "..."
    return compact


def extract_sn_from_href(href: str) -> int | None:
    match = re.search(r"(?:[?&]|^)sn=(\d+)", href)
    if not match:
        return None
    sn = int(match.group(1))
    return sn if sn > 0 else None


def extract_baha_id_from_href(href: str) -> int | None:
    match = re.search(r"(?:[?&]|^)s=(\d+)", href)
    if not match:
        return None
    baha_id = int(match.group(1))
    return baha_id if baha_id > 0 else None


def _parse_ul_episodes(ul_tag) -> list[PageEpisodeItem]:
    items: list[PageEpisodeItem] = []
    for anchor in ul_tag.select('li a[href*="sn="]'):
        href = str(anchor.get("href") or "")
        sn = extract_sn_from_href(href)
        if sn is None:
            continue

        label = anchor.get_text(strip=True)
        numeric_ep: float | None = None
        is_decimal = False

        if re.fullmatch(r"\d+", label):
            numeric_ep = int(label)
            is_decimal = False
        elif re.fullmatch(r"\d+\.\d+", label):
            numeric_ep = float(label)
            is_decimal = True

        items.append(
            PageEpisodeItem(
                sn=sn,
                label=label,
                numeric_ep=numeric_ep,
                is_decimal=is_decimal,
            )
        )
    return items


def parse_season_sections_from_html(
    html: str,
) -> tuple[list[SeasonSection], int | None, float | None]:
    """Parse all <p>+<ul> sections inside <section class='season'>, bahaId, and title fallback."""
    soup = BeautifulSoup(html, "lxml")

    # 1. Extract bahaId from acgDetail.php link
    baha_id: int | None = None
    acg_anchor = soup.select_one('a[href*="acgDetail.php"]')
    if not acg_anchor:
        for a in soup.find_all("a"):
            if "作品資料" in (a.get_text() or ""):
                acg_anchor = a
                break
    if acg_anchor and acg_anchor.get("href"):
        baha_id = extract_baha_id_from_href(str(acg_anchor["href"]))

    # 2. Extract all <p> + <ul> sections inside .season
    sections: list[SeasonSection] = []
    season_el = soup.select_one("section.season") or soup.select_one(".season")
    if season_el:
        current_label = ""
        for child in season_el.children:
            name = getattr(child, "name", None)
            if name == "p":
                current_label = child.get_text(strip=True)
            elif name == "ul":
                ep_items = _parse_ul_episodes(child)
                if ep_items:
                    sections.append(SeasonSection(label=current_label, episodes=ep_items))
                current_label = ""

        # Fallback if <ul> is nested deeper inside .season
        if not sections:
            for ul in season_el.select("ul"):
                ep_items = _parse_ul_episodes(ul)
                if ep_items:
                    sections.append(SeasonSection(label="", episodes=ep_items))

    # 3. Title fallback
    title_ep: float | None = None
    title_tag = soup.find("title")
    if title_tag:
        m = re.search(r"\[(\d+(?:\.\d+)?)\]", title_tag.get_text())
        if m:
            title_ep = float(m.group(1))

    return sections, baha_id, title_ep


def parse_episode_items_from_html(html: str) -> tuple[list[PageEpisodeItem], int | None, float | None]:
    """Parse episode list, bahaId, and title episode fallback from animeVideo.php HTML.

    Mirrors bahaPageAdapter.ts and episodeParser.ts in bahamut-anime-to-anilist-sync/bahamut-sync/src/.
    """
    soup = BeautifulSoup(html, "lxml")

    # 1. Extract bahaId from acgDetail.php link
    baha_id: int | None = None
    acg_anchor = soup.select_one('a[href*="acgDetail.php"]')
    if not acg_anchor:
        for a in soup.find_all("a"):
            if "作品資料" in (a.get_text() or ""):
                acg_anchor = a
                break
    if acg_anchor and acg_anchor.get("href"):
        baha_id = extract_baha_id_from_href(str(acg_anchor["href"]))

    # 2. Extract episode list from .season ul
    playing_el = soup.select_one(".season ul li.playing")
    target_ul = playing_el.find_parent("ul") if playing_el else soup.select_one(".season ul")

    if target_ul:
        items = _parse_ul_episodes(target_ul)
    else:
        items = []
        for ul in soup.select(".season ul"):
            items.extend(_parse_ul_episodes(ul))

    # 3. Title fallback
    title_ep: float | None = None
    title_tag = soup.find("title")
    if title_tag:
        m = re.search(r"\[(\d+(?:\.\d+)?)\]", title_tag.get_text())
        if m:
            title_ep = float(m.group(1))

    return items, baha_id, title_ep


def parse_acg_detail_html(html: str, baha_id: int) -> BahaData:
    """Parse acgDetail.php HTML into BahaData, mirroring fetchBahaData()."""
    soup = BeautifulSoup(html, "lxml")

    titles = soup.select(".ACG-info-container > h2")
    name_jp = titles[0].get_text(strip=True) if len(titles) > 0 else ""
    name_en = titles[1].get_text(strip=True) if len(titles) > 1 else ""

    def get_text_from_list(items: list, keyword: str) -> str | None:
        for el in items:
            text = el.get_text()
            if keyword in text:
                parts = text.split("：", 1)
                if len(parts) > 1:
                    return parts[1].strip()
        return None

    list_items = soup.select(".ACG-box1listA > li")
    date_jp_str = get_text_from_list(list_items, "當地")
    date_tw_str = get_text_from_list(list_items, "台灣")

    site_domain = ""
    for li in soup.select(".ACG-box1listB > li"):
        if "官方網站" in li.get_text():
            off_link = li.find("a")
            if off_link and off_link.get("href"):
                raw_href = str(off_link["href"])
                full_url = urljoin(BASE_ACG_URL, raw_href)
                qs = parse_qs(urlparse(full_url).query)
                target_url = qs.get("url", [raw_href])[0]
                site_domain = extract_domain(target_url)
            break

    return BahaData(
        baha_id=baha_id,
        name_jp=name_jp,
        name_en=name_en,
        site=site_domain,
        date_jp=parse_date_str(date_jp_str),
        date_tw=parse_date_str(date_tw_str),
    )


def _parse_theme_card(card) -> AnimeListItem | None:
    href = str(card.get("href") or "")
    sn = extract_sn_from_href(href)
    if sn is None:
        return None

    name_el = card.select_one("p.theme-name")
    title = name_el.get_text(strip=True) if name_el else card.get_text(strip=True)

    time_el = card.select_one("p.theme-time")
    time_text = time_el.get_text(strip=True) if time_el else ""

    release_year: int | None = None
    release_month: int | None = None
    ym = re.search(r"(\d{4})/(\d{1,2})", time_text)
    if ym:
        release_year = int(ym.group(1))
        release_month = int(ym.group(2))

    ep_el = card.select_one("span.theme-number")
    ep_text = ep_el.get_text(strip=True) if ep_el else ""

    return AnimeListItem(
        sn=sn,
        title=title,
        release_year=release_year,
        release_month=release_month,
        episode_text=ep_text,
    )


def parse_new_arrive_from_html(html: str) -> list[AnimeListItem]:
    """Parse #blockAnimeNewArrive section on ani.gamer.com.tw homepage."""
    soup = BeautifulSoup(html, "lxml")
    block = soup.select_one("#blockAnimeNewArrive")
    if not block:
        return []

    items: list[AnimeListItem] = []
    for card in block.select("a.theme-list-main"):
        item = _parse_theme_card(card)
        if item is not None:
            items.append(item)
    return items


def parse_anime_list_html(html: str) -> tuple[list[AnimeListItem], int]:
    """Parse ani.gamer.com.tw/animeList.php HTML.

    Returns (items, max_page).
    """
    soup = BeautifulSoup(html, "lxml")
    items: list[AnimeListItem] = []

    for card in soup.select("a.theme-list-main"):
        item = _parse_theme_card(card)
        if item is not None:
            items.append(item)

    max_page = 1
    for a in soup.select(".page_number a"):
        txt = a.get_text(strip=True)
        if txt.isdigit():
            max_page = max(max_page, int(txt))

    return items, max_page


class BahamutClient:
    def __init__(
        self,
        request_delay: float = 1.0,
        max_retries: int = 5,
        proxy: str | None = None,
        impersonate_profiles: tuple[str, ...] = IMPERSONATE_PROFILES,
    ) -> None:
        self.request_delay = request_delay
        self.max_retries = max_retries
        raw_proxy = proxy if proxy is not None else os.getenv("BAHAMUT_PROXY", "")
        self.proxy = raw_proxy.strip() or None
        self.impersonate_profiles = impersonate_profiles or IMPERSONATE_PROFILES
        self._profile_idx = 0
        self.impersonate = self.impersonate_profiles[self._profile_idx]
        self.session = self._build_session(self.impersonate)
        self._last_request_at = 0.0
        if self.proxy:
            logger.info("BahamutClient initialized with proxy enabled (impersonate=%s)", self.impersonate)

    def _build_session(self, impersonate: str):
        proxies = {"http": self.proxy, "https": self.proxy} if self.proxy else None
        session = curl_requests.Session(impersonate=impersonate, proxies=proxies)
        session.headers.update(DEFAULT_HEADERS)
        return session

    def _reset_session(self, impersonate: str) -> None:
        close_fn = getattr(self.session, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass
        self.impersonate = impersonate
        self.session = self._build_session(impersonate)

    def _get_with_url(self, url: str) -> tuple[str, str]:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)

        last_err: Exception | None = None
        forbidden_retries = 0
        max_forbidden_retries = 1 if len(self.impersonate_profiles) > 1 else 0

        for attempt in range(self.max_retries):
            try:
                self._last_request_at = time.monotonic()
                resp = self.session.get(url, timeout=20, allow_redirects=True)
                status = resp.status_code

                if status == 403:
                    headers = resp.headers or {}
                    server = headers.get("server") or headers.get("Server") or ""
                    cf_ray = headers.get("cf-ray") or headers.get("CF-Ray") or ""
                    cf_mitigated = headers.get("cf-mitigated") or headers.get("CF-Mitigated") or ""
                    snippet = _extract_body_snippet(getattr(resp, "text", ""))
                    err = BahamutForbiddenError(
                        url,
                        server=server,
                        cf_ray=cf_ray,
                        cf_mitigated=cf_mitigated,
                        body_snippet=snippet,
                    )
                    if forbidden_retries < max_forbidden_retries:
                        forbidden_retries += 1
                        self._profile_idx = (self._profile_idx + 1) % len(self.impersonate_profiles)
                        next_profile = self.impersonate_profiles[self._profile_idx]
                        logger.warning(
                            "Bahamut HTTP 403 for %s (%s). Switching impersonate to %r and retrying once.",
                            url,
                            err,
                            next_profile,
                        )
                        self._reset_session(next_profile)
                        time.sleep(1.0)
                        continue
                    logger.error("Bahamut HTTP 403 persists for %s: %s", url, err)
                    raise err

                if status in (429, 500, 502, 503, 504):
                    delay = (2**attempt) * 2
                    logger.warning("Bahamut HTTP %s for %s, retrying in %ss", status, url, delay)
                    time.sleep(delay)
                    continue

                resp.raise_for_status()
                if not getattr(resp, "encoding", None):
                    resp.encoding = "utf-8"
                return resp.text, str(resp.url)
            except BahamutForbiddenError:
                raise
            except RequestException as exc:
                last_err = exc
                delay = (2**attempt) * 2
                logger.warning("Bahamut request error (%s) for %s, retrying in %ss", exc, url, delay)
                time.sleep(delay)

        raise RuntimeError(f"Failed to fetch {url}: {last_err}")

    def _get(self, url: str) -> str:
        html, _ = self._get_with_url(url)
        return html

    def fetch_new_arrive_items(self) -> list[AnimeListItem]:
        html = self._get(BASE_ANI_URL)
        return parse_new_arrive_from_html(html)

    def fetch_anime_list_page(self, page: int = 1, sort: int = 1) -> tuple[list[AnimeListItem], int]:
        url = f"{BASE_ANI_URL}animeList.php?page={page}&c=All&sort={sort}"
        html = self._get(url)
        return parse_anime_list_html(html)

    def fetch_video_page(
        self, sn: int, is_ref: bool = False
    ) -> tuple[list[SeasonSection], int | None, float | None, int]:
        endpoint = "animeRef.php" if is_ref else "animeVideo.php"
        url = f"{BASE_ANI_URL}{endpoint}?sn={sn}"
        html, final_url = self._get_with_url(url)
        resolved_sn = extract_sn_from_href(final_url) or sn
        sections, baha_id, title_ep = parse_season_sections_from_html(html)
        return sections, baha_id, title_ep, resolved_sn

    def fetch_acg_detail(self, baha_id: int) -> BahaData:
        url = f"{BASE_ACG_URL}acgDetail.php?s={baha_id}"
        html = self._get(url)
        return parse_acg_detail_html(html, baha_id)
