# peacock-catalog-tracker

Daily snapshots of what's streaming on Peacock (and competitors), modeled
into a Type 2 slowly changing dimension so you can answer:

- What was added to or removed from Peacock this week or month?
- How long do titles stay, NBCU-owned vs. licensed?
- How does Peacock's catalog churn compare to Max and Paramount+?
- Which titles move between services?

Data: [TMDB](https://www.themoviedb.org). Streaming availability provided by
[JustWatch](https://www.justwatch.com). *This product uses the TMDB API but
is not endorsed or certified by TMDB.*

## How it works

```
GitHub Actions (daily)
  └─ ingest/snapshot.py  → raw.catalog_snapshots + raw.snapshot_runs
  └─ ingest/enrich.py    → raw.title_details (new titles only)
  └─ dbt build           → staging → intermediate → marts (+ tests)
```

| Model | What it is |
|---|---|
| `marts.availability_scd2` | One row per continuous stretch of availability (`valid_from`, `valid_to`, `is_current`) |
| `marts.fct_catalog_events` | One row per add or removal |
| `marts.dim_title` | Title metadata + `content_origin` (`nbcu` / `licensed` / `unknown`) |
| `marts.mart_monthly_churn` | Adds, removals, churn rate per service per month |
| `marts.mart_title_stays` | Completed vs. still-running stays and their lengths |
| `marts.mart_title_moves` | Titles that left one service and showed up on another |

## Setup

1. **TMDB:** make a free account → Settings → API → copy the *API Read Access Token*.
2. **Postgres:** create a free Neon or Supabase database.
3. Copy `.env.example` to `.env` and fill it in.
4. Locally:
   ```bash
   pip install -r requirements.txt
   set -a; source .env; set +a
   python -m ingest.list_providers --grep peacock   # check provider matching
   python -m ingest.snapshot --dry-run              # fetch + count only
   python -m ingest.snapshot                        # first real snapshot
   python -m ingest.enrich                          # first run is slow, then only new titles
   cd dbt && DBT_PROFILES_DIR=. dbt build
   ```
5. **GitHub:** push the repo, then add the secrets `TMDB_TOKEN`, `PGHOST`,
   `PGUSER`, `PGPASSWORD`, `PGDATABASE` under Settings → Secrets and variables → Actions.
   The workflow runs daily, or you can trigger it from the Actions tab.

Change which services are tracked in `config.yml`.

## Design decisions

**Raw snapshots are append-only, and the SCD2 table is derived from them.**
dbt's built-in `snapshot` only records state at the moment it runs, so a
missed day is lost and a bug in the logic can't be fixed after the fact.
Building the history from raw daily snapshots (gaps-and-islands in
`int_availability_spans`) means the whole history can be rebuilt from scratch
at any time.

**Flicker threshold.** Availability data is noisy, and titles sometimes vanish
for a day and come back. A title only counts as removed after it's missing
from `removal_threshold_runs` (default 2) consecutive successful runs. Shorter
gaps are bridged. *TODO: once there's a few weeks of data, check how often
1-day gaps happen vs. 2+ day gaps and justify the threshold with that.*

**Missed days are "unknown", not "removed."** Absence is counted in successful
runs (`run_seq`), not calendar days. A day the job didn't run, or failed,
counts neither as present nor as absent.

**Suspect-run guard.** If a run returns less than 80% of the previous
successful run's titles, it's marked `suspect` and ignored downstream. One bad
API response would otherwise show up as a mass removal in the history.

**Stable pagination.** Discover results are sorted by title, not popularity.
Popularity changes during a run, which would shift titles between pages and
cause duplicates and misses.

**TMDB's 500-page cap.** Discover won't page past 10,000 results, so large
queries are split recursively by release date range.

**Owned vs. licensed.** TMDB has no ownership field. `dim_title` uses
production companies and networks matched against `seeds/nbcu_entities.csv`
as a proxy. It misses co-productions credited under other names, and it can't
tell exclusive licensing deals from ownership. NBCU's cable networks (USA,
Syfy, E!, CNBC, etc.) are left out of the seed because they're being spun off
into Versant. Check their current status before counting them.

## Known limitations

- Titles with no release or air date can't be reached once a query is
  date-split. `raw.snapshot_runs.reported_total` vs. `title_count` shows how
  many are missed.
- Titles present on day one are `is_initial_load`: we don't know when they
  actually arrived, so they never get an "added" event and are excluded from
  stay-length stats (left-censored).
- Still-running stays are right-censored. `mart_title_stays` reports completed
  stays separately. A Kaplan-Meier survival curve is the right next step for
  "how long do titles last."
- TMDB/JustWatch availability can lag the real catalog by a day or so.

## Tests

```bash
pytest tests/test_discover.py   # pagination/splitting logic, no DB needed

# full pipeline against a throwaway Postgres (drops and recreates schemas!)
PGHOST=localhost PGUSER=postgres PGDATABASE=peacock_test PGSSLMODE=disable \
  RUN_INTEGRATION=1 pytest tests/test_pipeline.py
```

The integration test simulates 10 days with a one-day flicker, a removal, an
addition, a remove-then-return, a day the job didn't run, two broken API
pulls, a same-day rerun, and a title moving from Peacock to Max, then checks
the marts after a full `dbt build`.
