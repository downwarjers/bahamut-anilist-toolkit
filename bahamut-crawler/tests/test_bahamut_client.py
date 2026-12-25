from __future__ import annotations

import argparse
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import main as crawler_main
from src.bahamut_client import (
    IMPERSONATE_PROFILES,
    BahamutClient,
    BahamutForbiddenError,
)


def _make_response(
    status_code: int,
    text: str = "<html>ok</html>",
    url: str = "https://ani.gamer.com.tw/",
    headers: dict[str, str] | None = None,
    encoding: str | None = "utf-8",
) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.url = url
    resp.headers = headers or {}
    resp.encoding = encoding
    resp.raise_for_status = MagicMock()
    return resp


def test_client_default_impersonate_and_no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BAHAMUT_PROXY", raising=False)
    created_sessions: list[tuple[str, dict | None]] = []

    def fake_session(*, impersonate: str, proxies: dict | None = None) -> MagicMock:
        created_sessions.append((impersonate, proxies))
        s = MagicMock()
        s.headers = {}
        return s

    with patch("src.bahamut_client.curl_requests.Session", side_effect=fake_session):
        client = BahamutClient(request_delay=0.0)

    assert client.impersonate == IMPERSONATE_PROFILES[0]
    assert client.proxy is None
    assert created_sessions == [(IMPERSONATE_PROFILES[0], None)]


def test_client_reads_proxy_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BAHAMUT_PROXY", "  http://127.0.0.1:8080  ")
    created_sessions: list[tuple[str, dict | None]] = []

    def fake_session(*, impersonate: str, proxies: dict | None = None) -> MagicMock:
        created_sessions.append((impersonate, proxies))
        s = MagicMock()
        s.headers = {}
        return s

    with patch("src.bahamut_client.curl_requests.Session", side_effect=fake_session):
        client = BahamutClient(request_delay=0.0)

    assert client.proxy == "http://127.0.0.1:8080"
    assert created_sessions == [
        (
            IMPERSONATE_PROFILES[0],
            {"http": "http://127.0.0.1:8080", "https": "http://127.0.0.1:8080"},
        )
    ]


def test_403_switches_impersonate_and_succeeds() -> None:
    first_session = MagicMock()
    first_session.headers = {}
    first_session.get.return_value = _make_response(
        403,
        text="<html>Just a moment...</html>",
        headers={"server": "cloudflare", "cf-ray": "abc123-NRT", "cf-mitigated": "challenge"},
    )

    second_session = MagicMock()
    second_session.headers = {}
    second_session.get.return_value = _make_response(200, text="<html>success</html>")

    sessions = [first_session, second_session]
    created_profiles: list[str] = []

    def fake_session(*, impersonate: str, proxies: dict | None = None) -> MagicMock:
        created_profiles.append(impersonate)
        return sessions[len(created_profiles) - 1]

    with (
        patch("src.bahamut_client.curl_requests.Session", side_effect=fake_session),
        patch("src.bahamut_client.time.sleep"),
    ):
        client = BahamutClient(request_delay=0.0, max_retries=5)
        html, final_url = client._get_with_url("https://ani.gamer.com.tw/")

    assert html == "<html>success</html>"
    assert final_url == "https://ani.gamer.com.tw/"
    assert created_profiles == [IMPERSONATE_PROFILES[0], IMPERSONATE_PROFILES[1]]
    first_session.close.assert_called_once()


def test_403_persists_fails_fast_with_diagnostics() -> None:
    def make_403_session(*, impersonate: str, proxies: dict | None = None) -> MagicMock:
        s = MagicMock()
        s.headers = {}
        s.get.return_value = _make_response(
            403,
            text="<html>Attention Required! | Cloudflare</html>",
            headers={"server": "cloudflare", "cf-ray": "deadbeef-SJC", "cf-mitigated": "challenge"},
        )
        return s

    with (
        patch("src.bahamut_client.curl_requests.Session", side_effect=make_403_session),
        patch("src.bahamut_client.time.sleep") as sleep_mock,
    ):
        client = BahamutClient(request_delay=0.0, max_retries=5)
        with pytest.raises(BahamutForbiddenError) as exc_info:
            client._get_with_url("https://ani.gamer.com.tw/")

    msg = str(exc_info.value)
    assert "403" in msg
    assert "cloudflare" in msg
    assert "deadbeef-SJC" in msg
    assert "challenge" in msg
    # Only the single retry sleep between profile 1 and profile 2
    assert sleep_mock.call_count == 1


def test_transient_503_retries_with_backoff() -> None:
    session = MagicMock()
    session.headers = {}
    session.get.side_effect = [
        _make_response(503, text="Service Unavailable"),
        _make_response(200, text="<html>recovered</html>"),
    ]

    with (
        patch("src.bahamut_client.curl_requests.Session", return_value=session),
        patch("src.bahamut_client.time.sleep") as sleep_mock,
    ):
        client = BahamutClient(request_delay=0.0, max_retries=5)
        html, _ = client._get_with_url("https://ani.gamer.com.tw/")

    assert html == "<html>recovered</html>"
    assert session.get.call_count == 2
    sleep_mock.assert_called_once_with(2)


def test_main_latest_mode_falls_back_when_homepage_403(tmp_path: Path) -> None:
    config_file = tmp_path / "config.json"
    config_file.write_text('{"mode": "latest", "latest_pages": 1, "fetch_syoboi": false}', encoding="utf-8")

    fake_bahamut = MagicMock()
    fake_bahamut.fetch_new_arrive_items.side_effect = BahamutForbiddenError(
        "https://ani.gamer.com.tw/",
        server="cloudflare",
        cf_ray="xyz-TPE",
    )
    fake_bahamut.fetch_anime_list_page.return_value = ([], 1)

    args = argparse.Namespace(
        mode="latest",
        months=None,
        pages=1,
        sn=None,
        force=False,
        base_source="output",
        config=str(config_file),
        output=str(tmp_path / "anime-mappings.json"),
        unmatched=str(tmp_path / "unmatched.json"),
        state=str(tmp_path / "crawler_state.json"),
        limit=None,
        skip_syoboi=True,
        dry_run=True,
        verbose=False,
    )

    with (
        patch("main.BahamutClient", return_value=fake_bahamut),
        patch("main.AniListClient"),
    ):
        crawler_main.run_crawler(args)

    fake_bahamut.fetch_new_arrive_items.assert_called_once()
    fake_bahamut.fetch_anime_list_page.assert_called_once_with(page=1, sort=1)
