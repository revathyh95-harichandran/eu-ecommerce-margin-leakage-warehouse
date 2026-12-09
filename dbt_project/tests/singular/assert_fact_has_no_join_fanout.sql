-- Row-count guard: the fact must have exactly one row per valid order item.
-- A higher count means a join multiplied rows (fan-out).

with fact_rows as (

    select count(*) as n from {{ ref('fct_order_unit_economics') }}

),

expected_rows as (

    select count(*) as n
    from {{ ref('stg_order_items') }} as items
    inner join {{ ref('int_orders_timeline_checked') }} as orders
        on items.order_id = orders.order_id
    where orders.timeline_status = 'valid'

)

select
    fact_rows.n as fact_rows,
    expected_rows.n as expected_rows
from fact_rows
cross join expected_rows
where fact_rows.n <> expected_rows.n
