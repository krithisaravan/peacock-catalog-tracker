-- Titles that left one tracked service and showed up on another within
-- move_window_days.
with removed as (
    select * from {{ ref('fct_catalog_events') }} where event_type = 'removed'
),
added as (
    select * from {{ ref('fct_catalog_events') }} where event_type = 'added'
)

select
    r.title_key,
    r.media_type,
    r.tmdb_id,
    t.title,
    t.content_origin,
    r.provider_group           as from_service,
    a.provider_group           as to_service,
    r.event_date               as left_on,
    a.event_date               as arrived_on,
    a.event_date - r.event_date as gap_days
from removed r
join added a
    on  a.title_key = r.title_key
    and a.provider_group <> r.provider_group
    and a.event_date between r.event_date - {{ var('move_window_days') }}
                         and r.event_date + {{ var('move_window_days') }}
join {{ ref('dim_title') }} t on t.title_key = r.title_key
