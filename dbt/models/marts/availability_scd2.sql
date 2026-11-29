-- Type 2 history of where each title has been available.
-- valid_to is exclusive and null while the title is still available.
select
    md5(provider_group || '|' || media_type || '|' || tmdb_id || '|' || span_num) as availability_id,
    provider_group,
    media_type,
    tmdb_id,
    media_type || ':' || tmdb_id   as title_key,
    span_num,
    first_seen                     as valid_from,
    removed_on                     as valid_to,
    not is_removed                 as is_current,
    is_initial_load,
    is_pending_removal,
    last_seen,
    runs_present
from {{ ref('int_availability_spans') }}
