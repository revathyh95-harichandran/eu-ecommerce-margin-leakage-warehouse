-- Gold: last-mile carrier dimension from the contracted rate card (seed).

select
    carrier_name,
    cast(base_cost_eur as decimal(8, 2)) as base_cost_eur,
    cast(per_kg_eur as decimal(8, 2)) as per_kg_eur,
    cast(cross_border_surcharge_eur as decimal(8, 2)) as cross_border_surcharge_eur,
    contracted_sla_days
from {{ ref('carrier_rate_card') }}
