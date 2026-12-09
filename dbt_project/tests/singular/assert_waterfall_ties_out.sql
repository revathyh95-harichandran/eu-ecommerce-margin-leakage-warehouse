-- The waterfall must add up: gross - cancelled - payouts - carrier - fees - refunds = net contribution.

select
    sum(gross_sales_eur) as gross_sales_eur,
    sum(net_contribution_eur) as net_contribution_eur,
    sum(gross_sales_eur - cancelled_sales_eur - seller_payout_eur - carrier_cost_eur - payment_fee_eur - refund_eur)
        as rebuilt_net_contribution_eur
from {{ ref('fct_order_unit_economics') }}
having abs(
    sum(net_contribution_eur)
    - sum(gross_sales_eur - cancelled_sales_eur - seller_payout_eur - carrier_cost_eur - payment_fee_eur - refund_eur)
) > 1
