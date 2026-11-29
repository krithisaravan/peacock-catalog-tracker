"""Take today's catalog snapshot for every provider group and media type.

    python -m ingest.snapshot                 # snapshot for today (UTC)
    python -m ingest.snapshot --date 2026-12-01
    python -m ingest.snapshot --dry-run       # fetch + count, write nothing

Re-running for the same date is safe: that date's rows for each
(group, media_type) are replaced inside one transaction.
"""
from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from typing import Iterator

from .config import load_config, resolve_provider_ids
from .tmdb_client import TMDBClient

log = logging.getLogger("snapshot")

# TMDB discover stops returning results past page 500 (20 per page).
MAX_PAGES = 500
MAX_RESULTS = MAX_PAGES * 20

# Per media type: which date field to split on and a *stable* sort order.
# Sorting by popularity would let titles shift between pages mid-pagination,
# causing duplicates and misses within a single run.
MEDIA = {
    "movie": {"date_field": "primary_release_date", "sort_by": "original_title.asc",
              "title_key": "title", "orig_key": "original_title", "date_key": "release_date"},
    "tv": {"date_field": "first_air_date", "sort_by": "original_name.asc",
           "title_key": "name", "orig_key": "original_name", "date_key": "first_air_date"},
}
EARLIEST = dt.date(1870, 1, 1)


def _discover(client, media: str, base: dict, page: int, start=None, end=None) -> dict:
    params = dict(base, page=page, sort_by=MEDIA[media]["sort_by"])
    if start:
        params[f"{MEDIA[media]['date_field']}.gte"] = start.isoformat()
    if end:
        params[f"{MEDIA[media]['date_field']}.lte"] = end.isoformat()
    return client.get(f"/discover/{media}", **params)


def discover_all(client, media: str, base: dict, start=None, end=None,
                 stats: dict | None = None) -> Iterator[dict]:
    """Yield every discover result, splitting by date range when a query has
    more results than TMDB will page through.

    Caveat: once we split by date, titles with no release/air date can't be
    reached. stats['reported_total'] vs the final unique count shows how many
    were missed, and the run log records both.
    """
    stats = stats if stats is not None else {}
    first = _discover(client, media, base, 1, start, end)
    total = first.get("total_results", 0)
    stats.setdefault("reported_total", total)  # only the top-level query sets this

    if total > MAX_RESULTS:
        lo = start or EARLIEST
        hi = end or (dt.date.today() + dt.timedelta(days=3 * 365))
        if lo >= hi:
            log.warning("%s: %s results on a single day (%s); only first %s reachable",
                        media, total, lo, MAX_RESULTS)
        else:
            mid = lo + (hi - lo) / 2
            log.info("%s: %s results in %s..%s, splitting at %s", media, total, lo, hi, mid)
            stats["split"] = True
            yield from discover_all(client, media, base, lo, mid, stats)
            yield from discover_all(client, media, base, mid + dt.timedelta(days=1), hi, stats)
            return

    yield from first.get("results", [])
    pages = min(first.get("total_pages", 1), MAX_PAGES)
    for page in range(2, pages + 1):
        yield from _discover(client, media, base, page, start, end).get("results", [])


def _to_date(s):
    try:
        return dt.date.fromisoformat(s) if s else None
    except ValueError:
        return None


def to_row(media: str, r: dict) -> dict:
    m = MEDIA[media]
    return {
        "tmdb_id": r["id"],
        "title": r.get(m["title_key"]),
        "original_title": r.get(m["orig_key"]),
        "original_language": r.get("original_language"),
        "release_date": _to_date(r.get(m["date_key"])),
        "genre_ids": r.get("genre_ids") or [],
        "popularity": r.get("popularity"),
        "vote_count": r.get("vote_count"),
        "vote_average": r.get("vote_average"),
    }


def fetch_group(client, cfg: dict, media: str, provider_ids: list[int]) -> tuple[list[dict], dict]:
    base = {
        "watch_region": cfg["region"],
        "with_watch_providers": "|".join(str(p) for p in provider_ids),  # '|' = OR
        "with_watch_monetization_types": cfg.get("monetization_types", "flatrate"),
        "include_adult": "false",
    }
    stats: dict = {}
    rows: dict[int, dict] = {}
    for r in discover_all(client, media, base, stats=stats):
        rows[r["id"]] = to_row(media, r)  # dedupe across pages / split ranges
    return list(rows.values()), stats


def previous_success_count(conn, group: str, media: str, day: dt.date) -> int | None:
    row = conn.execute(
        """select title_count from raw.snapshot_runs
           where provider_group = %s and media_type = %s and status = 'success'
             and snapshot_date < %s
           order by snapshot_date desc, run_id desc limit 1""",
        (group, media, day),
    ).fetchone()
    return row[0] if row else None


def write_snapshot(conn, day, group, media, provider_ids, rows, stats, api_calls, drop_ratio) -> str:
    with conn.transaction():
        run_id = conn.execute(
            """insert into raw.snapshot_runs
                 (snapshot_date, provider_group, media_type, provider_ids, status)
               values (%s, %s, %s, %s, 'running') returning run_id""",
            (day, group, media, provider_ids),
        ).fetchone()[0]

        prev = previous_success_count(conn, group, media, day)
        status = "success"
        if prev and len(rows) < drop_ratio * prev:
            status = "suspect"
            log.warning("%s/%s: %s titles vs %s last time -> marking run suspect",
                        group, media, len(rows), prev)

        conn.execute(
            "delete from raw.catalog_snapshots where snapshot_date = %s and provider_group = %s and media_type = %s",
            (day, group, media),
        )
        with conn.cursor().copy(
            """copy raw.catalog_snapshots
                 (snapshot_date, provider_group, media_type, tmdb_id, title, original_title,
                  original_language, release_date, genre_ids, popularity, vote_count,
                  vote_average, run_id) from stdin"""
        ) as cp:
            for r in rows:
                cp.write_row((day, group, media, r["tmdb_id"], r["title"], r["original_title"],
                              r["original_language"], r["release_date"], r["genre_ids"],
                              r["popularity"], r["vote_count"], r["vote_average"], run_id))

        conn.execute(
            """update raw.snapshot_runs
               set status = %s, title_count = %s, reported_total = %s, api_calls = %s,
                   finished_at = now()
               where run_id = %s""",
            (status, len(rows), stats.get("reported_total"), api_calls, run_id),
        )
    return status


def log_failure(conn, day, group, media, provider_ids, err: str) -> None:
    conn.rollback()
    conn.execute(
        """insert into raw.snapshot_runs
             (snapshot_date, provider_group, media_type, provider_ids, status, error, finished_at)
           values (%s, %s, %s, %s, 'failed', %s, now())""",
        (day, group, media, provider_ids, err[:2000]),
    )
    conn.commit()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", type=dt.date.fromisoformat, default=dt.datetime.now(dt.timezone.utc).date())
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    cfg = load_config()
    client = TMDBClient()
    groups = resolve_provider_ids(client, cfg)
    for g, m in groups.items():
        log.info("%s -> %s", g, ", ".join(f"{x['provider_name']} ({x['provider_id']})" for x in m))

    conn = None
    if not args.dry_run:
        from .db import connect, init_schema
        conn = connect()
        init_schema(conn)

    failures = 0
    for group, matches in groups.items():
        ids = [m["provider_id"] for m in matches]
        for media in cfg["media_types"]:
            calls_before = client.calls
            try:
                rows, stats = fetch_group(client, cfg, media, ids)
                calls = client.calls - calls_before
                log.info("%s/%s: %s unique titles (TMDB reported %s, %s API calls%s)",
                         group, media, len(rows), stats.get("reported_total"), calls,
                         ", date-split" if stats.get("split") else "")
                if conn:
                    status = write_snapshot(conn, args.date, group, media, ids, rows, stats,
                                            calls, cfg.get("suspect_drop_ratio", 0.8))
                    log.info("%s/%s: run %s", group, media, status)
            except Exception as e:  # keep going so one bad group doesn't sink the day
                failures += 1
                log.exception("%s/%s failed", group, media)
                if conn:
                    log_failure(conn, args.date, group, media, ids, repr(e))

    if conn:
        conn.close()
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
