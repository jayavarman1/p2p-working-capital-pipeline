with payments_by_invoice as (
    select
        invoice_id,
        max(payment_date) as payment_date,
        round(sum(paid_amount), 2) as paid_amount,
        count(*) as payment_count
    from {{ ref('stg_vendor_payments') }}
    group by invoice_id
),

invoice_working_capital as (
    select
        date_trunc('month', inv.invoice_date)::date as kpi_month,
        inv.vendor_id,
        v.vendor_name,
        v.category,
        v.payment_terms_days,
        v.early_pay_discount_pct,
        inv.invoice_id,
        inv.invoice_date,
        inv.due_date,
        inv.total_amount,
        pay.payment_date,
        pay.paid_amount,
        case
            when pay.payment_date is not null then datediff('day', inv.invoice_date, pay.payment_date)
        end as days_to_pay,
        case
            when pay.payment_date is not null and pay.payment_date <= inv.due_date then 1
            when pay.payment_date is not null then 0
        end as is_on_time_payment,
        case
            when v.early_pay_discount_pct > 0 then 1
            else 0
        end as is_discount_eligible,
        case
            when v.early_pay_discount_pct > 0
             and pay.payment_date is not null
             and datediff('day', inv.invoice_date, pay.payment_date) <= 10
                then round(inv.total_amount * v.early_pay_discount_pct, 2)
            else 0.0
        end as captured_discount_dollars,
        case
            when v.early_pay_discount_pct > 0
             and pay.payment_date is not null
             and datediff('day', inv.invoice_date, pay.payment_date) > 10
                then round(inv.total_amount * v.early_pay_discount_pct, 2)
            else 0.0
        end as missed_discount_dollars
    from {{ ref('stg_vendor_invoices') }} as inv
    inner join {{ ref('stg_vendors') }} as v
        on inv.vendor_id = v.vendor_id
    left join payments_by_invoice as pay
        on inv.invoice_id = pay.invoice_id
)

select
    kpi_month,
    vendor_id,
    vendor_name,
    category,
    count(*) as invoice_count,
    count(payment_date) as paid_invoice_count,
    round(sum(total_amount), 2) as total_invoiced_amount,
    round(coalesce(sum(paid_amount), 0.0), 2) as total_paid_amount,
    round(avg(days_to_pay), 2) as avg_dpo_days,
    round(
        case
            when sum(case when payment_date is not null then total_amount else 0 end) > 0
                then sum(case when payment_date is not null then days_to_pay * total_amount else 0 end)
                    / sum(case when payment_date is not null then total_amount else 0 end)
            else null
        end,
        2
    ) as weighted_dpo_days,
    round(avg(is_on_time_payment) * 100.0, 2) as on_time_payment_rate_pct,
    sum(is_discount_eligible) as eligible_discount_invoices,
    round(sum(captured_discount_dollars), 2) as captured_discount_dollars,
    round(sum(missed_discount_dollars), 2) as missed_discount_dollars
from invoice_working_capital
group by kpi_month, vendor_id, vendor_name, category
