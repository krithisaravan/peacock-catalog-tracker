-- How long titles stay on each service.
--
-- Only spans whose start we actually observed (not initial load) are used.
-- Spans still running are right-censored: including them as if they ended
-- today would bias stays short, and dropping them biases toward short stays
-- too. This mart reports completed stays plus the censored count. A
-- Kaplan-Meier survival curve over all observed spans is the right way to
-- answer "how long do titles last" once you have a few months of data.
with spans as (
    select
        a.provider_group,
        a.media_type,
        t.content_origin,
        a.is_current,
        coalesce(a.valid_to, current_date) - a.valid_from as days_on_service
    from {{ ref('availability_scd2') }} a
    join {{ ref('dim_title') }} t using (media_type, tmdb_id)
    where not a.is_initial_load
)

select
    provider_group,
    media_type,
    content_origin,
    count(*) filter (where not is_current)  as completed_stays,
    count(*) filter (where is_current)      as censored_stays,
    round(avg(days_on_service) filter (where not is_current), 1) as mean_days_completed,
    percentile_cont(0.5) within group (order by days_on_service)
        filter (where not is_current)        as median_days_completed
from spans
group by 1, 2, 3
