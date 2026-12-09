{#-
    Cross-warehouse parsing helpers. Each macro has a DuckDB (default) and a
    Snowflake version, picked automatically by adapter.dispatch.
-#}

{#- European number text -> decimal: '1.250,50 €' -> 1250.50, '-45,90 €' -> -45.90 -#}
{% macro parse_eu_decimal(column_name, precision=14, scale=4) -%}
    {{ return(adapter.dispatch('parse_eu_decimal')(column_name, precision, scale)) }}
{%- endmacro %}

{% macro default__parse_eu_decimal(column_name, precision, scale) -%}
    try_cast(
        replace(regexp_replace({{ column_name }}, '[^0-9,\-]', '', 'g'), ',', '.')
        as decimal({{ precision }}, {{ scale }})
    )
{%- endmacro %}

{% macro snowflake__parse_eu_decimal(column_name, precision, scale) -%}
    try_to_decimal(
        replace(regexp_replace({{ column_name }}, '[^0-9,\-]', ''), ',', '.'),
        {{ precision }}, {{ scale }}
    )
{%- endmacro %}


{#- Timestamp text in ISO or German format -> timestamp (UTC, no zone) -#}
{% macro parse_ts(column_name) -%}
    {{ return(adapter.dispatch('parse_ts')(column_name)) }}
{%- endmacro %}

{% macro default__parse_ts(column_name) -%}
    coalesce(
        try_strptime({{ column_name }}, '%Y-%m-%d %H:%M:%S'),
        try_strptime({{ column_name }}, '%d.%m.%Y %H:%M:%S'),
        try_strptime({{ column_name }}, '%Y-%m-%d')
    )
{%- endmacro %}

{% macro snowflake__parse_ts(column_name) -%}
    coalesce(
        try_to_timestamp_ntz({{ column_name }}, 'YYYY-MM-DD HH24:MI:SS'),
        try_to_timestamp_ntz({{ column_name }}, 'DD.MM.YYYY HH24:MI:SS'),
        try_to_timestamp_ntz({{ column_name }}, 'YYYY-MM-DD')
    )
{%- endmacro %}


{#- UTC timestamp -> local wall-clock time in Europe/Berlin -#}
{% macro to_business_tz(column_name) -%}
    {{ return(adapter.dispatch('to_business_tz')(column_name)) }}
{%- endmacro %}

{% macro default__to_business_tz(column_name) -%}
    cast(
        ({{ column_name }} at time zone 'UTC') at time zone '{{ var("business_timezone") }}'
        as timestamp
    )
{%- endmacro %}

{% macro snowflake__to_business_tz(column_name) -%}
    convert_timezone('UTC', '{{ var("business_timezone") }}', {{ column_name }})
{%- endmacro %}
