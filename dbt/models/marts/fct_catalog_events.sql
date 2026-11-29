-- One row per add or removal. Titles that were already there on the first
-- day of tracking don't get an 'added' event, since we didn't see them arrive.
with spans as (
    select * from {{ ref('availability_scd2') }}
)

select
    availability_id,
    provider_group,
    media_type,
    tmdb_id,
    title_key,
    valid_from as event_date,
    'added'    as event_type
from spans
where not is_initial_load

union all

select
    availability_id,
    provider_group,
    media_type,
    tmdb_id,
    title_key,
    valid_to   as event_date,
    'removed'  as event_type
from spans
where valid_to is not null
