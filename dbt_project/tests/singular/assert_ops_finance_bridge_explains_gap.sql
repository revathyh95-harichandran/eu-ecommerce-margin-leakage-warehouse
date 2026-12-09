-- The Ops-to-Finance bridge must explain the gap: whatever is left unexplained
-- (rows held in the DLQ) must stay below 1% of Finance net cash per month.

select
    month_start_date,
    unexplained_eur,
    finance_net_cash_eur
from {{ ref('rpt_ops_finance_reconciliation') }}
where abs(unexplained_eur) > 0.01 * abs(finance_net_cash_eur)
