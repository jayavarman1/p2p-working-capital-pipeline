-- Fails if any monthly vendor DPO falls outside realistic ERP bounds (0 to 180 days).
select
    kpi_month,
    vendor_id,
    avg_dpo_days
from {{ ref('fct_working_capital_kpis') }}
where avg_dpo_days is not null
  and (avg_dpo_days < 0 or avg_dpo_days > 180)
