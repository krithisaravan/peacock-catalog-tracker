-- One row per title. Details come from TMDB's title endpoint when enriched,
-- falling back to the most recent snapshot row otherwise.
with latest_snapshot as (
    select distinct on (media_type, tmdb_id)
        media_type, tmdb_id, title, release_date, original_language
    from {{ ref('stg_catalog_snapshots') }}
    order by media_type, tmdb_id, snapshot_date desc
),

nbcu as (
    select lower(entity_name) as name, entity_type
    from {{ ref('nbcu_entities') }}
),

ownership as (
    select
        d.media_type,
        d.tmdb_id,
        bool_or(n.entity_type = 'company') as has_nbcu_company,
        bool_or(n.entity_type = 'network') as has_nbcu_network
    from {{ ref('stg_title_details') }} d
    cross join lateral (
        select unnest(d.production_company_names) as name, 'company' as kind
        union all
        select unnest(d.network_names), 'network'
    ) x
    join nbcu n on n.name = lower(x.name) and n.entity_type = x.kind
    group by 1, 2
)

select
    s.media_type,
    s.tmdb_id,
    s.media_type || ':' || s.tmdb_id                as title_key,
    coalesce(d.title, s.title)                      as title,
    coalesce(d.release_date, s.release_date)        as release_date,
    extract(year from coalesce(d.release_date, s.release_date))::int as release_year,
    s.original_language,
    d.primary_genre,
    d.runtime_minutes,
    d.production_company_names,
    d.network_names,
    d.tmdb_id is not null                           as is_enriched,
    case
        when d.tmdb_id is null then 'unknown'
        when coalesce(o.has_nbcu_company, false) or coalesce(o.has_nbcu_network, false) then 'nbcu'
        else 'licensed'
    end                                             as content_origin
from latest_snapshot s
left join {{ ref('stg_title_details') }} d using (media_type, tmdb_id)
left join ownership o using (media_type, tmdb_id)
