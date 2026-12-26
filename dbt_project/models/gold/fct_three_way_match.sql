with goods_receipts_agg as (
    select
        po_id,
        sum(received_qty) as total_received_qty,
        max(receipt_date) as latest_receipt_date,
        count(*) as receipt_count
    from {{ ref('stg_goods_receipts') }}
    group by po_id
),

joined as (
    select
        inv.invoice_id,
        inv.po_id,
        inv.vendor_id,
        v.vendor_name,
        v.category,
        v.country,
        inv.invoice_date,
        date_trunc('month', inv.invoice_date)::date as invoice_month,
        inv.due_date,
        po.order_date,
        gr.latest_receipt_date,
        po.ordered_qty,
        coalesce(gr.total_received_qty, 0) as received_qty,
        inv.billed_qty,
        po.unit_price as po_unit_price,
        inv.billed_unit_price,
        inv.total_amount as invoice_total_amount,
        inv.is_maverick_invoice,
        case
            when inv.is_maverick_invoice then false
            when inv.billed_qty > coalesce(gr.total_received_qty, 0) then true
            else false
        end as has_qty_variance,
        case
            when inv.is_maverick_invoice or po.unit_price is null or po.unit_price = 0 then false
            when (inv.billed_unit_price - po.unit_price) / po.unit_price > 0.02 then true
            else false
        end as has_price_variance,
        case
            when inv.is_maverick_invoice then 0
            else inv.billed_qty - coalesce(gr.total_received_qty, 0)
        end as qty_variance_units,
        case
            when inv.is_maverick_invoice or po.unit_price is null or po.unit_price = 0 then 0.0
            else round(((inv.billed_unit_price - po.unit_price) / po.unit_price) * 100.0, 2)
        end as price_variance_pct
    from {{ ref('stg_vendor_invoices') }} as inv
    left join {{ ref('stg_purchase_orders') }} as po
        on inv.po_id = po.po_id
    left join goods_receipts_agg as gr
        on inv.po_id = gr.po_id
    inner join {{ ref('stg_vendors') }} as v
        on inv.vendor_id = v.vendor_id
)

select
    invoice_id,
    po_id,
    vendor_id,
    vendor_name,
    category,
    country,
    invoice_date,
    invoice_month,
    due_date,
    order_date,
    latest_receipt_date,
    ordered_qty,
    received_qty,
    billed_qty,
    po_unit_price,
    billed_unit_price,
    invoice_total_amount,
    qty_variance_units,
    price_variance_pct,
    case
        when is_maverick_invoice then 'maverick_spend'
        when has_qty_variance and has_price_variance then 'qty_and_price_variance'
        when has_qty_variance then 'qty_variance'
        when has_price_variance then 'price_variance'
        else 'exact_match'
    end as match_status,
    round(
        case
            when is_maverick_invoice then invoice_total_amount
            when has_qty_variance or has_price_variance then
                greatest(
                    invoice_total_amount - (received_qty * po_unit_price),
                    0.0
                )
            else 0.0
        end,
        2
    ) as at_risk_amount
from joined
