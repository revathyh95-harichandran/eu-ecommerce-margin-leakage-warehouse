{#-
    SCD Type 2 history of seller fulfilment tiers and commission rates.

    Everyday example: a passport stamp book. A new stamp is added each time the
    seller moves tier, and old stamps are never erased - so I can always ask
    "which tier was this seller in on the day the order was placed?".

    Strategy "timestamp": a new version is recorded when seller_updated_at moves.
    The snapshot runs after every ingestion run (see orchestration/run_pipeline.py).
-#}
{% snapshot snap_sellers %}

{{
    config(
        target_schema='snapshots',
        unique_key='seller_id',
        strategy='timestamp',
        updated_at='seller_updated_at',
        invalidate_hard_deletes=False
    )
}}

    select
        seller_id,
        fulfillment_tier,
        {{ parse_eu_decimal('commission_rate', 8, 4) }} / 100 as commission_rate,
        {{ parse_ts('seller_updated_at') }} as seller_updated_at
    from {{ source('raw', 'sellers') }}
    qualify row_number() over (
        partition by seller_id
        order by {{ parse_ts('seller_updated_at') }} desc
    ) = 1

{% endsnapshot %}
