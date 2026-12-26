-- Fails if exact_match has positive at_risk_amount or maverick_spend has non-positive at_risk_amount.
select
    invoice_id,
    match_status,
    at_risk_amount
from {{ ref('fct_three_way_match') }}
where (match_status = 'exact_match' and at_risk_amount > 0)
   or (match_status = 'maverick_spend' and at_risk_amount <= 0)
   or at_risk_amount < 0
