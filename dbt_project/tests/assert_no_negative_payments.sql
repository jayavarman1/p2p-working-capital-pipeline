-- Fails if any vendor payment has a negative amount.
select
    payment_id,
    invoice_id,
    paid_amount
from {{ ref('stg_vendor_payments') }}
where paid_amount < 0
