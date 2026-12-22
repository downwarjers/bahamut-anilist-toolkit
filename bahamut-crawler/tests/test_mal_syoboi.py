from main import enrich_entries_with_syoboi
from src.mal_client import parse_syoboi_tid_from_mal_html


def test_parse_syoboi_tid_from_mal_html():
    html = """
    <div class="external_links">
      <a href="https://cal.syoboi.jp/tid/2980">Syoboi Calendar</a>
    </div>
    """
    assert parse_syoboi_tid_from_mal_html(html) == 2980


def test_parse_syoboi_tid_missing_or_invalid():
    assert parse_syoboi_tid_from_mal_html("<div class='external_links'></div>") is None
    assert (
        parse_syoboi_tid_from_mal_html('<a href="https://cal.syoboi.jp/tid/abc">Bad</a>')
        is None
    )


class FakeMalClient:
    def __init__(self, mapping: dict[int, int | None]):
        self.mapping = mapping
        self.called_ids: list[int] = []

    def fetch_syoboi_tid(self, mal_id: int) -> int | None:
        self.called_ids.append(mal_id)
        return self.mapping.get(mal_id)


def test_enrich_entries_with_syoboi_uses_cache_and_fetches_missing():
    db = {
        "98": {
            "aniListId": 98,
            "mappings": {"malId": 98, "syoboiTid": 1111},
        }
    }
    entries = [
        {"aniListId": 98, "mappings": {"malId": 98}},
        {"aniListId": 99, "mappings": {"malId": 99}},
    ]
    fake_mal = FakeMalClient({98: 9999, 99: 2222})

    enrich_entries_with_syoboi(entries, db, fake_mal)

    # Cached entry 98 should NOT call MAL and should keep cached 1111
    assert entries[0]["mappings"]["syoboiTid"] == 1111
    # Uncached entry 99 should call MAL and populate 2222
    assert entries[1]["mappings"]["syoboiTid"] == 2222
    assert fake_mal.called_ids == [99]
