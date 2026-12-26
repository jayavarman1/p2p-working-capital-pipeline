with source_data as (
    select
        trim(payment_id) as payment_id,
        trim(invoice_id) as invoice_id,
        cast(payment_date as date) as payment_date,
        round(cast(paid_amount as double), 2) as paid_amount,
        case lower(trim(payment_method))
            when 'ach' then 'ACH'
            when 'wire' then 'wire'
            when 'check' then 'check'
            when 'virtual_card' then 'virtual_card'
            else lower(trim(payment_method))
        end as payment_method,
        _ingested_at,
        _source_file,
        _row_hash,
        row_number() over (
            partition by trim(payment_id)
            order by _ingested_at desc, _row_hash desc
        ) as row_num
    from {{ source('bronze', 'vendor_payments') }}
)

select
    payment_id,
    invoice_id,
    payment_date,
    paid_amount,
    payment_method,
    _ingested_at,
    _source_file,
    _row_hash
from source_data
where row_num = 1
