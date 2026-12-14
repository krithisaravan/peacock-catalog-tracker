# Peacock Catalog Tracker

Daily snapshots of what's streaming on Peacock, HBO Max and Paramount+

## Found so far

- Paramount+ dropped ~230 licensed movies on Dec 11, 2026

## How it works

```
GitHub Actions (daily) → TMDB API → Postgres (Neon) → dbt → Streamlit
```

- `ingest/` pulls each service's US subscription catalog and stores a daily snapshot
- `dbt/` turns snapshots into a Type 2 SCD of availability, plus add/remove events,
  monthly churn, and cross-service moves
- `dashboard/` reads the marts through a read-only database role

## Run

```bash
pip install -r requirements.txt
cp .env.example .env            # TMDB token + Postgres credentials
python -m ingest.snapshot && python -m ingest.enrich
cd dbt && DBT_PROFILES_DIR=. dbt build
```

---

Personal project
Data from [TMDB](https://www.themoviedb.org); streaming availability by [JustWatch](https://www.justwatch.com).
This product uses the TMDB API but is not endorsed or certified by TMDB.