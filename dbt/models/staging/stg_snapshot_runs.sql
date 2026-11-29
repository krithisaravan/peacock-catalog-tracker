-- The trusted run for each (date, provider_group, media_type), plus a run
-- sequence number. run_seq lets the availability logic count "consecutive
-- successful runs" without caring about calendar gaps: a day the job didn't
-- run (or failed) gets no seq, so it's neither presence nor absence.
with latest_written as (
    -- Rows in catalog_snapshots always belong to the latest attempt that got
    -- far enough to write (success or suspect); failed attempts roll back.
    select
        *,
        row_number() over (
            partition by snapshot_date, provider_group, media_type
            order by run_id desc
        ) as attempt_rank
    from {{ source('raw', 'snapshot_runs') }}
    where status in ('success', 'suspect')
)

select
    run_id,
    snapshot_date,
    provider_group,
    media_type,
    title_count,
    reported_total,
    row_number() over (
        partition by provider_group, media_type
        order by snapshot_date
    ) as run_seq
from latest_written
where attempt_rank = 1
  and status = 'success'
