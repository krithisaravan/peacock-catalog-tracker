-- Gaps-and-islands: collapse daily presence rows into continuous spans of
-- availability per (provider_group, media_type, tmdb_id).
--
-- A new span starts when a title reappears after being missing for at least
-- `removal_threshold_runs` consecutive successful runs. Shorter absences are
-- treated as flicker and bridged into the same span.
{% set threshold = var('removal_threshold_runs') %}

with obs as (
    select
        provider_group,
        media_type,
        tmdb_id,
        snapshot_date,
        run_seq,
        lag(run_seq) over (
            partition by provider_group, media_type, tmdb_id
            order by run_seq
        ) as prev_seq
    from {{ ref('stg_catalog_snapshots') }}
),

numbered as (
    select
        *,
        -- runs missed between this sighting and the previous one = run_seq - prev_seq - 1
        sum(case when prev_seq is null or run_seq - prev_seq - 1 >= {{ threshold }} then 1 else 0 end)
            over (
                partition by provider_group, media_type, tmdb_id
                order by run_seq
                rows between unbounded preceding and current row
            ) as span_num
    from obs
),

spans as (
    select
        provider_group,
        media_type,
        tmdb_id,
        span_num,
        min(snapshot_date) as first_seen,
        max(snapshot_date) as last_seen,
        min(run_seq)       as first_seq,
        max(run_seq)       as last_seq,
        count(*)           as runs_present
    from numbered
    group by 1, 2, 3, 4
),

latest as (
    select provider_group, media_type, max(run_seq) as max_seq
    from {{ ref('stg_snapshot_runs') }}
    group by 1, 2
)

select
    s.*,
    l.max_seq - s.last_seq >= {{ threshold }} as is_removed,
    -- Removal date = the first successful run where the title was missing.
    case when l.max_seq - s.last_seq >= {{ threshold }} then r.snapshot_date end as removed_on,
    -- Titles present in the very first run were already on the service when
    -- tracking began, so their real start date is unknown (left-censored).
    s.first_seq = 1 as is_initial_load,
    -- Missing from the most recent run(s) but not long enough to call it.
    l.max_seq > s.last_seq and l.max_seq - s.last_seq < {{ threshold }} as is_pending_removal
from spans s
join latest l using (provider_group, media_type)
left join {{ ref('stg_snapshot_runs') }} r
    on  r.provider_group = s.provider_group
    and r.media_type     = s.media_type
    and r.run_seq        = s.last_seq + 1
