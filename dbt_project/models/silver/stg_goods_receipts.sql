with source_data as (
    select
        trim(gr_id) as gr_id,
        trim(po_id) as po_id,
        cast(receipt_date as date) as receipt_date,
        cast(received_qty as integer) as received_qty,
        upper(trim(warehouse_id)) as warehouse_id,
        _ingested_at,
        _source_file,
        _row_hash,
        row_number() over (
            partition by trim(gr_id)
            order by _ingested_at desc, _row_hash desc
        ) as row_num
    from {{ source('bronze', 'goods_receipts') }}
)

select
    gr_id,
    po_id,
    receipt_date,
    received_qty,
    warehouse_id,
    _ingested_at,
    _source_file,
    _row_hash
from source_data
where row_num = 1
