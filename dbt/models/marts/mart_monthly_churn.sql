-- Monthly adds, removals, and churn rate per service, split by content origin.
-- churn_rate = removals during the month / titles available at month start.
with bounds as (
    select provider_group, media_type,
           date_trunc('month', min(snapshot_date))::date as first_month,
           date_trunc('month', max(snapshot_date))::date as last_month
    from {{ ref('stg_snapshot_runs') }}
    group by 1, 2
),

months as (
    select b.provider_group, b.media_type, gs::date as month_start
    from bounds b
    cross join lateral generate_series(b.first_month, b.last_month, interval '1 month') gs
),

spans as (
    select a.*, t.content_origin
    from {{ ref('availability_scd2') }} a
    join {{ ref('dim_title') }} t using (media_type, tmdb_id)
),

origins as (
    select distinct content_origin from spans
),

grid as (
    select m.*, o.content_origin from months m cross join origins o
)

select
    g.provider_group,
    g.media_type,
    g.content_origin,
    g.month_start,
    count(distinct s.availability_id) filter (
        where s.valid_from <= g.month_start
          and (s.valid_to is null or s.valid_to > g.month_start)
    ) as titles_at_start,
    count(distinct s.availability_id) filter (
        where not s.is_initial_load
          and s.valid_from >= g.month_start
          and s.valid_from < g.month_start + interval '1 month'
    ) as adds,
    count(distinct s.availability_id) filter (
        where s.valid_to >= g.month_start
          and s.valid_to < g.month_start + interval '1 month'
    ) as removals,
    round(
        count(distinct s.availability_id) filter (
            where s.valid_to >= g.month_start and s.valid_to < g.month_start + interval '1 month'
        )::numeric
        / nullif(count(distinct s.availability_id) filter (
            where s.valid_from <= g.month_start and (s.valid_to is null or s.valid_to > g.month_start)
        ), 0),
        4
    ) as churn_rate
from grid g
left join spans s
    on  s.provider_group = g.provider_group
    and s.media_type     = g.media_type
    and s.content_origin = g.content_origin
group by 1, 2, 3, 4
