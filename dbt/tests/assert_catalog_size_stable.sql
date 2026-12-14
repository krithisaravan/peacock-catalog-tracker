-- Warn when a service's catalog changes by more than 15% between consecutive
-- trusted runs. Big real changes happen (e.g. a licensing deal), but this is
-- where a broken pull usually shows up first.
{{ config(severity='warn') }}
with runs as (
    select provider_group, media_type, snapshot_date, title_count,
           lag(title_count) over (partition by provider_group, media_type order by run_seq) as prev_count
    from {{ ref('stg_snapshot_runs') }}
)
select *
from runs
where prev_count > 0
  and abs(title_count - prev_count)::numeric / prev_count > 0.15
  -- Only recent runs: this is an early warning, not a history audit.
  -- Old, already-investigated jumps (e.g. Paramount+ on 2026-12-11)
  -- would otherwise warn forever.
  and snapshot_date >= current_date - 3
