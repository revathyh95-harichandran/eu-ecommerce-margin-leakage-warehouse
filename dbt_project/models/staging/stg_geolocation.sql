-- Silver: one row per postcode prefix and country (the source repeats each
-- postcode with slightly different coordinates; we keep the average point).

with source as (

    select * from {{ source('raw', 'geolocation') }}

),

typed as (

    select
        geolocation_zip_code_prefix as zip_code_prefix,
        upper(geolocation_country) as country_code,
        geolocation_city as city,
        cast({{ parse_eu_decimal('geolocation_lat', 12, 6) }} as double) as latitude,
        cast({{ parse_eu_decimal('geolocation_lng', 12, 6) }} as double) as longitude
    from source

)

select
    zip_code_prefix,
    country_code,
    min(city) as city,
    avg(latitude) as latitude,
    avg(longitude) as longitude,
    count(*) as source_point_count
from typed
group by zip_code_prefix, country_code
