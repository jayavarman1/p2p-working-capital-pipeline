with source_data as (
    select
        trim(po_id) as po_id,
        trim(vendor_id) as vendor_id,
        trim(item_id) as item_id,
        cast(order_date as date) as order_date,
        cast(ordered_qty as integer) as ordered_qty,
        round(cast(unit_price as double), 2) as unit_price,
        round(cast(ordered_qty as integer) * cast(unit_price as double), 2) as po_total_amount,
        lower(trim(status)) as status,
        _ingested_at,
        _source_file,
        _row_hash,
        row_number() over (
            partition by trim(po_id)
            order by _ingested_at desc, _row_hash desc
        ) as row_num
    from {{ source('bronze', 'purchase_orders') }}
)

select
    po_id,
    vendor_id,
    item_id,
    order_date,
    ordered_qty,
    unit_price,
    po_total_amount,
    status,
    _ingested_at,
    _source_file,
    _row_hash
from source_data
where row_num = 1
