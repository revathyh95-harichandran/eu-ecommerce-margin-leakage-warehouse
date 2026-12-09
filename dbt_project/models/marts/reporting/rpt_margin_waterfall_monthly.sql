-- Gold report: monthly financial waterfall from gross sales to net contribution.
-- One row per purchase month (Europe/Berlin).

with fct as (

    select * from {{ ref('fct_order_unit_economics') }}

),

monthly as (

    select
        cast({{ dbt.date_trunc('month', 'purchase_date') }} as date) as month_start_date,
        count(distinct order_id) as orders,
        count(distinct case when delivered_customer_at is not null then order_id end) as delivered_orders,
        count(distinct case when is_sla_breach then order_id end) as sla_breached_orders,
        sum(gross_sales_eur) as gross_sales_eur,
        sum(cancelled_sales_eur) as cancelled_sales_eur,
        sum(seller_payout_eur) as seller_payout_eur,
        sum(commission_eur) as commission_eur,
        sum(shipping_fee_eur) as shipping_fee_eur,
        sum(carrier_cost_eur) as carrier_cost_eur,
        sum(payment_fee_eur) as payment_fee_eur,
        sum(refund_eur) as refund_eur,
        sum(sla_refund_eur) as sla_refund_eur,
        sum(net_contribution_eur) as net_contribution_eur
    from fct
    group by 1

)

select
    *,
    net_contribution_eur + refund_eur as contribution_before_refunds_eur,
    net_contribution_eur / nullif(gross_sales_eur, 0) as net_contribution_margin_pct,
    (net_contribution_eur + refund_eur) / nullif(gross_sales_eur, 0) as contribution_margin_before_refunds_pct,
    cast(sla_breached_orders as double) / nullif(delivered_orders, 0) as last_mile_sla_breach_rate
from monthly
