-- Fails if any invoice in Gold fct_three_way_match has no matching vendor in dim_vendor_scorecard.
select
    f.invoice_id,
    f.vendor_id
from {{ ref('fct_three_way_match') }} as f
left join {{ ref('dim_vendor_scorecard') }} as v
    on f.vendor_id = v.vendor_id
where v.vendor_id is null
