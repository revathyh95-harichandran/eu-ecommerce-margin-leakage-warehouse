-- Silver: payments. Charges are positive, refunds negative.

with source as (

    select * from {{ source('raw', 'payments') }}

),

typed as (

    select
        order_id,
        cast(payment_sequential as integer) as payment_sequential,
        lower(payment_type) as payment_type,
        cast(payment_installments as integer) as payment_installments,
        cast({{ parse_eu_decimal('payment_value') }} as decimal(14, 2)) as payment_value_eur,
        {{ to_business_tz(parse_ts('payment_timestamp')) }} as paid_at,
        cast(_ingested_at as timestamp) as ingested_at
    from source

)

select
    *,
    payment_type = 'refund' as is_refund,
    payment_type = 'voucher' as is_voucher
from typed
qualify row_number() over (
    partition by order_id, payment_sequential
    order by ingested_at desc
) = 1
