select provider_group, title_key, count(*) as current_spans
from {{ ref('availability_scd2') }}
where is_current
group by 1, 2
having count(*) > 1
