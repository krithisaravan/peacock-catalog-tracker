-- Titles available per service on each tracked day, by content origin.
-- Built from the SCD2 history, so one-day flicker is smoothed out the same
-- way as everywhere else in the project.
with days as (
    select distinct snapshot_date as day
    from {{ ref('stg_snapshot_runs') }}
)

select
    d.day as snapshot_date,
    a.provider_group,
    a.media_type,
    t.content_origin,
    count(*) as titles
from days d
join {{ ref('availability_scd2') }} a
    on  a.valid_from <= d.day
    and (a.valid_to is null or a.valid_to > d.day)
join {{ ref('dim_title') }} t using (media_type, tmdb_id)
group by 1, 2, 3, 4
