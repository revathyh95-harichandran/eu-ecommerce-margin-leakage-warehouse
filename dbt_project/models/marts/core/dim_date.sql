-- Gold: calendar dimension (2025-01-01 .. 2026-12-31) with ISO week and EU-style labels.

with recursive calendar (date_day) as (

    select cast('2025-01-01' as date)
    union all
    select cast({{ dbt.dateadd('day', 1, 'date_day') }} as date)
    from calendar
    where date_day < cast('2026-12-31' as date)

)

select
    date_day,
    extract(year from date_day) as year_number,
    extract(quarter from date_day) as quarter_number,
    extract(month from date_day) as month_number,
    cast({{ dbt.date_trunc('month', 'date_day') }} as date) as month_start_date,
    extract(week from date_day) as iso_week_number,
    extract(dayofweek from date_day) as day_of_week_number,
    extract(dayofweek from date_day) in (0, 6) as is_weekend,
    extract(month from date_day) in (11, 12) as is_peak_season
from calendar
