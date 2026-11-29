-- Raw layer: append-only, written only by the ingest scripts.
-- dbt reads from here and never writes back.

create schema if not exists raw;

-- One row per attempt to snapshot a (provider_group, media_type) for a day.
-- Downstream models only trust rows with status = 'success'. Missed days
-- simply have no successful run, so they count as "not observed" rather
-- than "everything was removed".
create table if not exists raw.snapshot_runs (
    run_id          bigserial primary key,
    snapshot_date   date        not null,
    provider_group  text        not null,
    media_type      text        not null check (media_type in ('movie', 'tv')),
    provider_ids    int[]       not null,
    status          text        not null check (status in ('running', 'success', 'suspect', 'failed')),
    title_count     int,
    reported_total  int,        -- what TMDB said total_results was; compare to title_count
    api_calls       int,
    error           text,
    started_at      timestamptz not null default now(),
    finished_at     timestamptz
);
create index if not exists snapshot_runs_lookup
    on raw.snapshot_runs (provider_group, media_type, snapshot_date);

-- One row per title seen on a provider group on a snapshot date.
create table if not exists raw.catalog_snapshots (
    snapshot_date     date        not null,
    provider_group    text        not null,
    media_type        text        not null,
    tmdb_id           int         not null,
    title             text,
    original_title    text,
    original_language text,
    release_date      date,
    genre_ids         int[],
    popularity        numeric,
    vote_count        int,
    vote_average      numeric,
    run_id            bigint      not null references raw.snapshot_runs (run_id),
    loaded_at         timestamptz not null default now(),
    primary key (snapshot_date, provider_group, media_type, tmdb_id)
);

-- Title details (production companies etc.), fetched once per new title and
-- refreshed occasionally. Discover results don't include companies, so this
-- is what powers the owned-vs-licensed split.
create table if not exists raw.title_details (
    media_type           text        not null,
    tmdb_id              int         not null,
    title                text,
    release_date         date,
    runtime_minutes      int,
    genres               jsonb,
    production_companies jsonb,
    networks             jsonb,      -- tv only
    origin_country       jsonb,
    status               text,
    payload              jsonb       not null,
    fetched_at           timestamptz not null default now(),
    primary key (media_type, tmdb_id)
);
