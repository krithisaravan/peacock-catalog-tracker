"""Fetch title details (production companies, networks, genres, runtime) for
titles we've seen in snapshots but haven't enriched yet.

    python -m ingest.enrich                  # new titles only
    python -m ingest.enrich --refresh-days 90 --limit 2000

The first run on a fresh database touches every title, so expect it to take a
while (a few thousand calls at ~20/s). After that it's only new arrivals.
"""
from __future__ import annotations

import argparse
import logging
import sys

import psycopg
import requests
from psycopg.types.json import Jsonb

from .db import connect, init_schema
from .snapshot import _to_date
from .tmdb_client import TMDBClient

log = logging.getLogger("enrich")


def pending(conn, refresh_days: int | None, limit: int) -> list[tuple[str, int]]:
    refresh_clause = ""
    params: list = []
    if refresh_days:
        refresh_clause = "or d.fetched_at < now() - make_interval(days => %s)"
        params.append(refresh_days)
    params.append(limit)
    return conn.execute(
        f"""select s.media_type, s.tmdb_id
            from (select distinct media_type, tmdb_id from raw.catalog_snapshots) s
            left join raw.title_details d using (media_type, tmdb_id)
            where d.tmdb_id is null {refresh_clause}
            order by d.fetched_at nulls first
            limit %s""",
        params,
    ).fetchall()


def upsert(conn, media: str, p: dict) -> None:
    conn.execute(
        """insert into raw.title_details
             (media_type, tmdb_id, title, release_date, runtime_minutes, genres,
              production_companies, networks, origin_country, status, payload, fetched_at)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())
           on conflict (media_type, tmdb_id) do update set
             title = excluded.title, release_date = excluded.release_date,
             runtime_minutes = excluded.runtime_minutes, genres = excluded.genres,
             production_companies = excluded.production_companies,
             networks = excluded.networks, origin_country = excluded.origin_country,
             status = excluded.status, payload = excluded.payload, fetched_at = now()""",
        (
            media,
            p["id"],
            p.get("title") or p.get("name"),
            _to_date(p.get("release_date") or p.get("first_air_date")),
            p.get("runtime") or (p.get("episode_run_time") or [None])[0],
            Jsonb(p.get("genres", [])),
            Jsonb(p.get("production_companies", [])),
            Jsonb(p.get("networks", [])),
            Jsonb(p.get("origin_country") or [c["iso_3166_1"] for c in p.get("production_countries", [])]),
            p.get("status"),
            Jsonb(p),
        ),
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh-days", type=int, default=None)
    ap.add_argument("--limit", type=int, default=20000)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    client = TMDBClient()
    conn = connect()
    init_schema(conn)
    todo = pending(conn, args.refresh_days, args.limit)
    log.info("%s titles to enrich", len(todo))

    errors = 0
    for i, (media, tmdb_id) in enumerate(todo, 1):
        try:
            payload = client.get(f"/{media}/{tmdb_id}")
            try:
                upsert(conn, media, payload)
            except psycopg.OperationalError:
                # Connection dropped (laptop slept, Neon suspended, network blip).
                # Rows since the last commit are lost but stay pending, so the
                # next run picks them up.
                log.warning("database connection lost, reconnecting")
                conn = connect()
                upsert(conn, media, payload)
        except requests.HTTPError as e:
            if e.response is not None and e.response.status_code == 404:
                log.warning("%s %s no longer exists on TMDB, skipping", media, tmdb_id)
                continue
            errors += 1
            log.exception("failed on %s %s", media, tmdb_id)
        except requests.RequestException:
            # Timeouts/connection errors that outlasted the retries: skip this
            # title for now; it stays pending for tomorrow's run.
            errors += 1
            log.exception("network error on %s %s", media, tmdb_id)
        if i % 200 == 0:
            conn.commit()
            log.info("%s/%s", i, len(todo))
    conn.commit()
    conn.close()
    # Don't fail the workflow for a handful of flaky titles; they'll be retried tomorrow.
    return 1 if errors > max(10, len(todo) * 0.05) else 0


if __name__ == "__main__":
    sys.exit(main())
