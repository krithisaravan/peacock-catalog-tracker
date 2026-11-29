-- Warn if any service hasn't had a successful snapshot in 3 days.
{{ config(severity='warn') }}
select provider_group, media_type, max(snapshot_date) as last_success
from {{ ref('stg_snapshot_runs') }}
group by 1, 2
having max(snapshot_date) < current_date - 3
