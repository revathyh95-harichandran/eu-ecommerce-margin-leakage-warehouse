-- One row per order: cash collected, vouchers, refunds and payment-provider fees.

with payments as (

    select * from {{ ref('stg_payments') }}

),

fee_rates as (

    select * from {{ ref('payment_fee_rates') }}

),

priced as (

    select
        payments.order_id,
        payments.payment_type,
        payments.payment_value_eur,
        payments.is_refund,
        payments.is_voucher,
        -- Provider fees apply to real money charges only (not vouchers, not refunds).
        case
            when payments.is_refund or payments.is_voucher then 0
            else
                payments.payment_value_eur * coalesce(fee_rates.fee_pct, 0)
                + coalesce(fee_rates.fee_fixed_eur, 0)
        end as payment_fee_eur
    from payments
    left join fee_rates
        on payments.payment_type = fee_rates.payment_type

)

select
    order_id,
    sum(case when not is_refund and not is_voucher then payment_value_eur else 0 end) as cash_charged_eur,
    sum(case when is_voucher then payment_value_eur else 0 end) as voucher_eur,
    -sum(case when is_refund then payment_value_eur else 0 end) as refund_eur,
    sum(payment_fee_eur) as payment_fee_eur,
    max(case when not is_refund and not is_voucher then payment_type end) as primary_payment_type
from priced
group by order_id
