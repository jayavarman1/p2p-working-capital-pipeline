with sequenced_invoices as (
    select
        inv.invoice_id,
        inv.po_id,
        inv.vendor_id,
        v.vendor_name,
        v.category,
        inv.invoice_date,
        date_trunc('month', inv.invoice_date)::date as invoice_month,
        round(inv.total_amount, 2) as total_amount,
        lag(inv.invoice_id) over (
            partition by inv.vendor_id, round(inv.total_amount, 2)
            order by inv.invoice_date, inv.invoice_id
        ) as suspected_original_invoice_id,
        lag(inv.invoice_date) over (
            partition by inv.vendor_id, round(inv.total_amount, 2)
            order by inv.invoice_date, inv.invoice_id
        ) as original_invoice_date
    from {{ ref('stg_vendor_invoices') }} as inv
    inner join {{ ref('stg_vendors') }} as v
        on inv.vendor_id = v.vendor_id
)

select
    invoice_id,
    suspected_original_invoice_id,
    po_id,
    vendor_id,
    vendor_name,
    category,
    invoice_date,
    original_invoice_date,
    invoice_month,
    datediff('day', original_invoice_date, invoice_date) as days_apart,
    total_amount,
    total_amount as duplicate_exposure_amount,
    case
        when datediff('day', original_invoice_date, invoice_date) = 0
            then 'Same vendor, exact amount, same-day billing'
        else 'Same vendor, exact amount, within 3 days'
    end as duplicate_reason
from sequenced_invoices
where suspected_original_invoice_id is not null
  and datediff('day', original_invoice_date, invoice_date) between 0 and 3
