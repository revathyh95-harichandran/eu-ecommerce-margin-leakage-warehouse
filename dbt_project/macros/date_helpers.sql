{#- Whole days between two dates/timestamps (b - a), portable across warehouses -#}
{% macro days_between(start_col, end_col) -%}
    {{ dbt.datediff("cast(" ~ start_col ~ " as date)", "cast(" ~ end_col ~ " as date)", "day") }}
{%- endmacro %}
