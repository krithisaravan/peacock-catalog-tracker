import pytest

from ingest import snapshot
from tests.fake_tmdb import FakeTMDB, make_titles

CFG = {"region": "US", "monetization_types": "flatrate"}


@pytest.fixture
def small_page_cap(monkeypatch):
    # Pretend TMDB only pages to 5 pages (100 results) so splitting kicks in
    # with small test catalogs.
    monkeypatch.setattr(snapshot, "MAX_PAGES", 5)
    monkeypatch.setattr(snapshot, "MAX_RESULTS", 100)


def test_small_catalog_no_split(small_page_cap):
    client = FakeTMDB({1: make_titles(80)})
    rows, stats = snapshot.fetch_group(client, CFG, "movie", [1])
    assert len(rows) == 80
    assert not stats.get("split")


def test_large_catalog_splits_and_gets_everything(small_page_cap):
    client = FakeTMDB({1: make_titles(1000)})
    rows, stats = snapshot.fetch_group(client, CFG, "movie", [1])
    assert stats["split"]
    assert stats["reported_total"] == 1000
    assert sorted(r["tmdb_id"] for r in rows) == list(range(1, 1001))


def test_tv_uses_air_date(small_page_cap):
    client = FakeTMDB({1: make_titles(500, media="tv")})
    rows, _ = snapshot.fetch_group(client, CFG, "tv", [1])
    assert len(rows) == 500
    assert rows[0]["title"].startswith("Show")


def test_multiple_provider_ids_are_deduped(small_page_cap):
    shared = make_titles(50)
    client = FakeTMDB({1: shared, 2: shared + make_titles(30, start_id=1000)})
    rows, _ = snapshot.fetch_group(client, CFG, "movie", [1, 2])
    assert len(rows) == 80


def test_undated_titles_are_missed_only_when_splitting(small_page_cap):
    # Known limitation: date-split queries can't reach titles with no date.
    # The gap shows up as reported_total > collected, which the run log keeps.
    client = FakeTMDB({1: make_titles(1000, undated_every=50)})
    rows, stats = snapshot.fetch_group(client, CFG, "movie", [1])
    assert stats["reported_total"] == 1000
    assert len(rows) == 980
