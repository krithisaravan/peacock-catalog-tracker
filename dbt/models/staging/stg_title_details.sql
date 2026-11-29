select
    media_type,
    tmdb_id,
    title,
    release_date,
    runtime_minutes,
    status as production_status,
    coalesce(
        (select array_agg(c ->> 'name' order by c ->> 'name')
         from jsonb_array_elements(production_companies) c),
        '{}'::text[]
    ) as production_company_names,
    coalesce(
        (select array_agg(n ->> 'name' order by n ->> 'name')
         from jsonb_array_elements(networks) n),
        '{}'::text[]
    ) as network_names,
    genres -> 0 ->> 'name' as primary_genre,
    fetched_at
from {{ source('raw', 'title_details') }}
