-- Gold report: what the pipeline refused to trust, and why.
-- Combines the ingestion dead-letter queue and the dbt timeline circuit breaker.

with dlq as (

    select
        'ingestion_dlq' as quality_gate,
        source_table,
        error_category as issue,
        count(*) as affected_rows
    from {{ ref('stg_quarantine_events') }}
    group by 1, 2, 3

),

timeline as (

    select
        'timeline_circuit_breaker' as quality_gate,
        'orders' as source_table,
        timeline_status as issue,
        count(*) as affected_rows
    from {{ ref('int_orders_timeline_checked') }}
    where timeline_status <> 'valid'
    group by 1, 2, 3

)

select * from dlq
union all
select * from timeline
