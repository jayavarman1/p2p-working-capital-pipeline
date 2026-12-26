with source_data as (
    select
        trim(invoice_id) as invoice_id,
        nullif(trim(po_id), '') as po_id,
        trim(vendor_id) as vendor_id,
        cast(invoice_date as date) as invoice_date,
        cast(due_date as date) as due_date,
        cast(billed_qty as integer) as billed_qty,
        round(cast(billed_unit_price as double), 2) as billed_unit_price,
        round(cast(total_amount as double), 2) as total_amount,
        _ingested_at,
        _source_file,
        _row_hash,
        row_number() over (
            partition by trim(invoice_id)
            order by _ingested_at desc, _row_hash desc
        ) as row_num
    from {{ source('bronze', 'vendor_invoices') }}
)

select
    invoice_id,
    po_id,
    vendor_id,
    invoice_date,
    due_date,
    billed_qty,
    billed_unit_price,
    total_amount,
    po_id is null as is_maverick_invoice,
    _ingested_at,
    _source_file,
    _row_hash
from source_data
where row_num = 1
