-- Silver: reviews. The free-text comment is dropped on purpose (GDPR data
-- minimisation): customers sometimes write phone numbers or e-mails into it.

with source as (

    select * from {{ source('raw', 'reviews') }}

),

typed as (

    select
        review_id,
        order_id,
        cast(review_score as integer) as review_score,
        review_comment_message is not null as has_comment,
        {{ to_business_tz(parse_ts('review_creation_date')) }} as review_created_at,
        {{ to_business_tz(parse_ts('review_answer_timestamp')) }} as review_answered_at,
        cast(_ingested_at as timestamp) as ingested_at
    from source

)

select *
from typed
qualify row_number() over (
    partition by review_id
    order by ingested_at desc
) = 1
