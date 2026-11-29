"""End-to-end test: fake snapshots -> raw tables -> dbt build -> check marts.

Needs a throwaway Postgres (it drops and recreates schemas). Run with:

    PGHOST=localhost PGUSER=postgres PGDATABASE=peacock_test PGSSLMODE=disable \
        RUN_INTEGRATION=1 pytest tests/test_pipeline.py
"""
import datetime as dt
import os
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("RUN_INTEGRATION"), reason="set RUN_INTEGRATION=1")

ROOT = Path(__file__).resolve().parent.parent
D = [dt.date(2026, 12, 1) + dt.timedelta(days=i) for i in range(10)]  # D[0]..D[9]


def present(day_idx):
    """Which Peacock movie ids are on the service on day D[day_idx]."""
    # 50 stable filler titles so normal churn doesn't trip the suspect-run
    # guard (real catalogs are thousands of titles).
    ids = {1} | set(range(1000, 1050))         # 1 is always there
    if day_idx != 4: ids.add(2)                # one-day flicker on D[4]
    if day_idx <= 2: ids.add(3)                # removed from D[3]
    if day_idx >= 4: ids.add(4)                # added on D[4]
    if day_idx <= 2 or day_idx >= 5: ids.add(5)  # gone D[3], D[4]; back D[5]
    if day_idx != 7: ids.add(6)                # missing only on D[7]
    return ids


def rows(ids):
    return [{"tmdb_id": i, "title": f"Movie {i}", "original_title": f"Movie {i}",
             "original_language": "en", "release_date": dt.date(2020, 1, 1), "genre_ids": [18],
             "popularity": 1, "vote_count": 1, "vote_average": 7} for i in sorted(ids)]


@pytest.fixture(scope="module")
def built():
    from ingest.db import connect, init_schema
    from ingest.snapshot import write_snapshot

    conn = connect()
    conn.autocommit = True
    for s in ("raw", "staging", "intermediate", "marts", "reference"):
        conn.execute(f"drop schema if exists {s} cascade")
    conn.autocommit = False
    init_schema(conn)

    max_catalog = set(range(100, 120))
    for i, day in enumerate(D):
        if i == 6:
            continue  # job didn't run at all on D[6]
        write_snapshot(conn, day, "peacock", "movie", [386], rows(present(i)), {}, 1, 0.8)
        max_ids = set(max_catalog)
        if i >= 4:
            max_ids.add(3)  # title 3 moves Peacock -> Max
        if i in (8, 9):
            max_ids = {100}  # broken pulls: should be marked suspect and ignored
        write_snapshot(conn, day, "max", "movie", [1899], rows(max_ids), {}, 1, 0.8)

    # Re-running a day must not duplicate anything.
    write_snapshot(conn, D[9], "peacock", "movie", [386], rows(present(9)), {}, 1, 0.8)

    conn.execute(
        """insert into raw.title_details (media_type, tmdb_id, title, production_companies, networks, payload)
           values ('movie', 1, 'Movie 1', '[{"name": "Universal Pictures"}]', '[]', '{}'),
                  ('movie', 2, 'Movie 2', '[{"name": "Lionsgate"}]', '[]', '{}')"""
    )
    conn.commit()

    env = dict(os.environ, DBT_PROFILES_DIR=".")
    res = subprocess.run(["dbt", "build"], cwd=ROOT / "dbt", env=env, capture_output=True, text=True)
    print(res.stdout[-4000:])
    assert res.returncode == 0, res.stdout[-4000:]
    yield conn
    conn.close()


def spans(conn, group, tmdb_id):
    return conn.execute(
        """select valid_from, valid_to, is_current, is_initial_load
           from marts.availability_scd2 where provider_group = %s and tmdb_id = %s
           order by valid_from""", (group, tmdb_id)).fetchall()


def test_always_present(built):
    assert spans(built, "peacock", 1) == [(D[0], None, True, True)]


def test_one_day_flicker_is_bridged(built):
    assert spans(built, "peacock", 2) == [(D[0], None, True, True)]


def test_removal(built):
    assert spans(built, "peacock", 3) == [(D[0], D[3], False, True)]


def test_addition(built):
    assert spans(built, "peacock", 4) == [(D[4], None, True, False)]


def test_two_day_gap_is_removal_then_readd(built):
    assert spans(built, "peacock", 5) == [(D[0], D[3], False, True), (D[5], None, True, False)]


def test_missed_day_is_not_absence(built):
    # Absent on D[7] only, and D[6] had no run: still a single run of absence.
    assert spans(built, "peacock", 6) == [(D[0], None, True, True)]


def test_suspect_runs_ignored(built):
    n = built.execute("select count(*) from marts.availability_scd2 where provider_group='max' and not is_current").fetchone()[0]
    assert n == 0
    statuses = built.execute(
        "select status from raw.snapshot_runs where provider_group='max' and snapshot_date >= %s order by snapshot_date",
        (D[8],)).fetchall()
    assert [s[0] for s in statuses] == ["suspect", "suspect"]


def test_rerun_is_idempotent(built):
    n = built.execute("select count(*) from raw.catalog_snapshots where provider_group='peacock' and snapshot_date=%s",
                      (D[9],)).fetchone()[0]
    assert n == len(present(9))


def test_events(built):
    ev = built.execute(
        "select tmdb_id, event_type, event_date from marts.fct_catalog_events where provider_group='peacock' order by 1,3,2"
    ).fetchall()
    assert ev == [(3, "removed", D[3]), (4, "added", D[4]), (5, "removed", D[3]), (5, "added", D[5])]


def test_move_detected(built):
    mv = built.execute("select tmdb_id, from_service, to_service, gap_days from marts.mart_title_moves").fetchall()
    assert mv == [(3, "peacock", "max", 1)]


def test_ownership(built):
    o = dict(built.execute("select tmdb_id, content_origin from marts.dim_title where media_type='movie' and tmdb_id in (1,2,3)").fetchall())
    assert o == {1: "nbcu", 2: "licensed", 3: "unknown"}


def test_monthly_churn(built):
    r = built.execute(
        """select sum(titles_at_start), sum(adds), sum(removals)
           from marts.mart_monthly_churn where provider_group='peacock' and month_start=%s""", (D[0],)).fetchone()
    # 55 titles present on Dec 1 (ids 1,2,3,5,6 + 50 filler); adds: 4 and 5's return; removals: 3 and 5
    assert tuple(int(x) for x in r) == (55, 2, 2)
