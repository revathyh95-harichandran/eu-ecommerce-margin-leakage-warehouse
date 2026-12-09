-- Gold report: last-mile carrier scorecard. Breaches caused by late seller
-- dispatch are separated out, so carriers are only blamed for transit delays.

with orders as (

    select
        order_id,
        carrier_name,
        max(cast(is_sla_breach as integer)) as is_sla_breach,
        max(case when breach_cause = 'carrier_transit_delay' then 1 else 0 end) as is_carrier_breach,
        max(case when breach_cause = 'seller_late_dispatch' then 1 else 0 end) as is_seller_breach,
        max(delivery_delay_days) as delivery_delay_days,
        sum(carrier_cost_eur) as carrier_cost_eur,
        sum(sla_refund_eur) as sla_refund_eur,
        sum(gross_sales_eur) as gross_sales_eur
    from {{ ref('fct_order_unit_economics') }}
    where delivered_customer_at is not null
    group by order_id, carrier_name

)

select
    carrier_name,
    count(*) as delivered_orders,
    sum(is_sla_breach) as sla_breached_orders,
    sum(is_carrier_breach) as carrier_caused_breaches,
    sum(is_seller_breach) as seller_caused_breaches,
    cast(sum(is_sla_breach) as double) / count(*) as last_mile_sla_breach_rate,
    cast(sum(is_carrier_breach) as double) / count(*) as carrier_caused_breach_rate,
    avg(case when is_sla_breach = 1 then delivery_delay_days end) as avg_delay_days_when_late,
    sum(carrier_cost_eur) as carrier_cost_eur,
    sum(sla_refund_eur) as sla_refund_eur,
    sum(sla_refund_eur) / count(*) as sla_refund_per_order_eur,
    sum(carrier_cost_eur) / count(*) as carrier_cost_per_order_eur
from orders
group by carrier_name
