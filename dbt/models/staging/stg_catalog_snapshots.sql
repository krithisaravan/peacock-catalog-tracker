-- Snapshot rows from trusted runs only, tagged with their run_seq.
select
    s.snapshot_date,
    s.provider_group,
    s.media_type,
    s.tmdb_id,
    s.title,
    s.original_language,
    s.release_date,
    s.genre_ids,
    s.popularity,
    r.run_seq
from {{ source('raw', 'catalog_snapshots') }} s
join {{ ref('stg_snapshot_runs') }} r on r.run_id = s.run_id
