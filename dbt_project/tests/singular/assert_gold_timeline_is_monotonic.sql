-- No order in Gold may travel back in time: delivered_customer_at >= shipped_at >= purchased_at.

select
    order_item_sk,
    purchased_at,
    shipped_at,
    delivered_customer_at
from {{ ref('fct_order_unit_economics') }}
where
    delivered_customer_at < shipped_at
    or shipped_at < purchased_at
