-- Silver: dead-letter queue, exposed for data-quality monitoring.
-- The raw payload is NOT carried forward because it can contain PII.

select
    event_id,
    source_table,
    error_reason,
    split_part(error_reason, ':', 1) as error_category,
    cast(_run_date as date) as run_date,
    cast(_quarantined_at as timestamp) as quarantined_at
from {{ source('raw', 'quarantine_events') }}
