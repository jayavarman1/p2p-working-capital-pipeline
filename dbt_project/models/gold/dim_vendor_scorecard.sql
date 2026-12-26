with gr_by_po as (
    select
        po_id,
        sum(received_qty) as total_received_qty
    from {{ ref('stg_goods_receipts') }}
    group by po_id
),

delivery_metrics as (
    select
        po.vendor_id,
        count(*) as fulfilled_po_count,
        round(
            avg(
                least(
                    coalesce(gr.total_received_qty, 0)::double / nullif(po.ordered_qty, 0),
                    1.0
                )
            ) * 100.0,
            2
        ) as delivery_accuracy_pct
    from {{ ref('stg_purchase_orders') }} as po
    left join gr_by_po as gr
        on po.po_id = gr.po_id
    where po.status != 'cancelled'
    group by po.vendor_id
),

billing_metrics as (
    select
        vendor_id,
        count(*) as total_invoices,
        sum(case when match_status = 'exact_match' then 1 else 0 end) as exact_match_invoices,
        sum(case when match_status != 'exact_match' then 1 else 0 end) as exception_invoices,
        sum(case when match_status = 'maverick_spend' then 1 else 0 end) as maverick_invoices,
        round(sum(invoice_total_amount), 2) as total_spend_amount,
        round(sum(at_risk_amount), 2) as total_at_risk_amount,
        round(
            sum(case when match_status = 'exact_match' then 1 else 0 end)::double
            / nullif(count(*), 0) * 100.0,
            2
        ) as billing_accuracy_pct
    from {{ ref('fct_three_way_match') }}
    group by vendor_id
),

duplicate_metrics as (
    select
        vendor_id,
        count(*) as suspected_duplicate_count,
        round(sum(duplicate_exposure_amount), 2) as duplicate_exposure_amount
    from {{ ref('fct_duplicate_invoices') }}
    group by vendor_id
),

wc_metrics as (
    select
        vendor_id,
        round(avg(avg_dpo_days), 2) as avg_dpo_days,
        round(avg(on_time_payment_rate_pct), 2) as on_time_payment_rate_pct,
        round(sum(missed_discount_dollars), 2) as missed_discount_dollars
    from {{ ref('fct_working_capital_kpis') }}
    group by vendor_id
),

scored as (
    select
        v.vendor_id,
        v.vendor_name,
        v.category,
        v.country,
        v.payment_terms_days,
        v.early_pay_discount_pct,
        coalesce(d.fulfilled_po_count, 0) as fulfilled_po_count,
        coalesce(d.delivery_accuracy_pct, 0.0) as delivery_accuracy_pct,
        coalesce(b.total_invoices, 0) as total_invoices,
        coalesce(b.exact_match_invoices, 0) as exact_match_invoices,
        coalesce(b.exception_invoices, 0) as exception_invoices,
        coalesce(b.maverick_invoices, 0) as maverick_invoices,
        coalesce(b.billing_accuracy_pct, 0.0) as billing_accuracy_pct,
        coalesce(b.total_spend_amount, 0.0) as total_spend_amount,
        coalesce(b.total_at_risk_amount, 0.0) as total_at_risk_amount,
        coalesce(dup.suspected_duplicate_count, 0) as suspected_duplicate_count,
        coalesce(dup.duplicate_exposure_amount, 0.0) as duplicate_exposure_amount,
        wc.avg_dpo_days,
        coalesce(wc.on_time_payment_rate_pct, 0.0) as on_time_payment_rate_pct,
        coalesce(wc.missed_discount_dollars, 0.0) as missed_discount_dollars,
        round(
            (coalesce(d.delivery_accuracy_pct, 0.0) * 0.35)
            + (coalesce(b.billing_accuracy_pct, 0.0) * 0.45)
            + (
                greatest(
                    0.0,
                    100.0 - (
                        coalesce(dup.suspected_duplicate_count, 0)::double
                        / nullif(b.total_invoices, 0) * 200.0
                    )
                ) * 0.20
            ),
            2
        ) as reliability_score
    from {{ ref('stg_vendors') }} as v
    left join delivery_metrics as d on v.vendor_id = d.vendor_id
    left join billing_metrics as b on v.vendor_id = b.vendor_id
    left join duplicate_metrics as dup on v.vendor_id = dup.vendor_id
    left join wc_metrics as wc on v.vendor_id = wc.vendor_id
)

select
    *,
    case
        when reliability_score >= 92 then 'low_risk'
        when reliability_score >= 82 then 'medium_risk'
        else 'high_risk'
    end as risk_tier
from scored
