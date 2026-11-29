-- A title can't have two overlapping availability spans on the same service.
select a.availability_id, b.availability_id as overlaps_with
from {{ ref('availability_scd2') }} a
join {{ ref('availability_scd2') }} b
  on  a.provider_group = b.provider_group
  and a.title_key      = b.title_key
  and a.availability_id < b.availability_id
  and a.valid_from < coalesce(b.valid_to, 'infinity'::date)
  and b.valid_from < coalesce(a.valid_to, 'infinity'::date)
