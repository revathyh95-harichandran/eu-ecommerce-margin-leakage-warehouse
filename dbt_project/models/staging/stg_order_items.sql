-- Silver: one row per order item with EUR amounts parsed from European text.

with source as (

    select * from {{ source('raw', 'order_items') }}

),

typed as (

    select
        order_id,
        cast(order_item_id as integer) as order_item_id,
        product_id,
        seller_id,
        {{ to_business_tz(parse_ts('shipping_limit_date')) }} as shipping_limit_at,
        cast({{ parse_eu_decimal('price') }} as decimal(14, 2)) as price_eur,
        cast({{ parse_eu_decimal('freight_value') }} as decimal(14, 2)) as freight_eur,
        cast(_ingested_at as timestamp) as ingested_at
    from source

)

select *
from typed
qualify row_number() over (
    partition by order_id, order_item_id
    order by ingested_at desc
) = 1
