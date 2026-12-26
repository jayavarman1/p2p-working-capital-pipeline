with source_data as (
    select
        trim(vendor_id) as vendor_id,
        trim(name) as vendor_name,
        case lower(trim(category))
            when 'raw materials' then 'Raw Materials'
            when 'logistics' then 'Logistics'
            when 'it & cloud' then 'IT & Cloud'
            when 'packaging' then 'Packaging'
            when 'facilities' then 'Facilities'
            when 'professional services' then 'Professional Services'
            else trim(category)
        end as category,
        cast(payment_terms_days as integer) as payment_terms_days,
        cast(early_pay_discount_pct as double) as early_pay_discount_pct,
        trim(country) as country,
        _ingested_at,
        _source_file,
        _row_hash,
        row_number() over (
            partition by trim(vendor_id)
            order by _ingested_at desc, _row_hash desc
        ) as row_num
    from {{ source('bronze', 'vendors') }}
)

select
    vendor_id,
    vendor_name,
    category,
    payment_terms_days,
    early_pay_discount_pct,
    country,
    _ingested_at,
    _source_file,
    _row_hash
from source_data
where row_num = 1
