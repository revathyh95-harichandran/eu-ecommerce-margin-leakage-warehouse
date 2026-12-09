-- Item-level unit economics before aggregation into the Gold fact.
-- Grain: one row per (order_id, order_item_id) for orders with a valid timeline.
-- Order-level costs (carrier, payment fees, refunds) are allocated to items by
-- their share of the order's merchandise value, so sums always tie back.

with items as (

    select * from {{ ref('stg_order_items') }}

),

orders as (

    select * from {{ ref('int_orders_timeline_checked') }}
    where timeline_status = 'valid'

),

customers as (

    select
        customer_id,
        customer_country
    from {{ ref('stg_customers') }}

),

sellers_current as (

    select
        seller_id,
        seller_country
    from {{ ref('stg_sellers') }}

),

seller_history as (

    select * from {{ ref('dim_sellers') }}

),

products as (

    select
        product_id,
        product_category_name,
        product_weight_g
    from {{ ref('stg_products') }}

),

carriers as (

    select * from {{ ref('carrier_rate_card') }}

),

order_payments as (

    select * from {{ ref('int_order_payments') }}

),

items_with_order as (

    select
        items.order_id,
        items.order_item_id,
        items.product_id,
        items.seller_id,
        items.shipping_limit_at,
        items.price_eur,
        items.freight_eur,
        orders.customer_id,
        orders.order_status,
        orders.carrier_name,
        orders.purchased_at,
        orders.approved_at,
        orders.shipped_at,
        orders.delivered_customer_at,
        orders.estimated_delivery_date,
        coalesce(customers.customer_country, 'XX') as customer_country,
        coalesce(sellers_current.seller_country, 'XX') as seller_country,
        products.product_category_name,
        coalesce(products.product_weight_g, 1000) as product_weight_g,
        sum(items.price_eur) over (partition by items.order_id) as order_merchandise_eur,
        sum(coalesce(products.product_weight_g, 1000)) over (partition by items.order_id) as order_weight_g
    from items
    inner join orders
        on items.order_id = orders.order_id
    left join customers
        on orders.customer_id = customers.customer_id
    left join sellers_current
        on items.seller_id = sellers_current.seller_id
    left join products
        on items.product_id = products.product_id

),

with_seller_version as (

    -- Point-in-time join to the SCD2 seller dimension: which tier and
    -- commission applied *on the purchase date*, not today.
    select
        items_with_order.*,
        seller_history.seller_sk,
        seller_history.fulfillment_tier as fulfillment_tier_at_order,
        seller_history.commission_rate as commission_rate_at_order
    from items_with_order
    left join seller_history
        on
            items_with_order.seller_id = seller_history.seller_id
            and items_with_order.purchased_at >= seller_history.valid_from
            and items_with_order.purchased_at < seller_history.valid_to

),

allocated as (

    select
        with_seller_version.*,
        case
            when with_seller_version.order_merchandise_eur > 0
                then with_seller_version.price_eur / with_seller_version.order_merchandise_eur
            else 0
        end as item_share,
        with_seller_version.customer_country <> with_seller_version.seller_country as is_cross_border,
        with_seller_version.order_status in ('canceled', 'unavailable') as is_cancelled,
        carriers.base_cost_eur
        + carriers.per_kg_eur * with_seller_version.order_weight_g / 1000.0
        + case
            when with_seller_version.customer_country <> with_seller_version.seller_country
                then carriers.cross_border_surcharge_eur
            else 0
        end
            as order_carrier_cost_eur,
        order_payments.payment_fee_eur as order_payment_fee_eur,
        order_payments.refund_eur as order_refund_eur
    from with_seller_version
    left join carriers
        on with_seller_version.carrier_name = carriers.carrier_name
    left join order_payments
        on with_seller_version.order_id = order_payments.order_id

)

select
    {{ surrogate_key(['order_id', 'order_item_id']) }} as order_item_sk,
    order_id,
    order_item_id,
    customer_id,
    product_id,
    seller_id,
    seller_sk,
    carrier_name,
    order_status,
    product_category_name,
    customer_country,
    seller_country,
    is_cross_border,
    is_cancelled,
    purchased_at,
    approved_at,
    shipping_limit_at,
    shipped_at,
    delivered_customer_at,
    estimated_delivery_date,
    fulfillment_tier_at_order,
    commission_rate_at_order,
    item_share,
    price_eur,
    freight_eur,
    coalesce(order_carrier_cost_eur, 0) as order_carrier_cost_eur,
    coalesce(order_payment_fee_eur, 0) as order_payment_fee_eur,
    coalesce(order_refund_eur, 0) as order_refund_eur
from allocated
