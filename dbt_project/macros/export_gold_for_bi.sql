{#-
    Export the Gold star schema to Parquet files for the local Power BI model.

    Why: in production Power BI imports straight from Snowflake (PROD database).
    Locally there is no Snowflake account, so after `dbt build` has passed its
    tests we write each Gold table to data/bi/<table>.parquet and Power BI
    Desktop reads those files instead (parameter DataSource = "Local Parquet").
    Everyday example: printing this week's menu for the shop window - the
    kitchen (warehouse) stays closed to guests, they only see the finished card.

    Usage (from dbt_project/, the folder must already exist):
        dbt run-operation export_gold_for_bi --args "{export_dir: ../data/bi}"
-#}
{% macro export_gold_for_bi(export_dir='../data/bi') %}

    {#- Only the local DuckDB target writes files; Snowflake is read directly. -#}
    {% if target.type != 'duckdb' %}
        {{ log("export_gold_for_bi: target is " ~ target.type ~ ", nothing to export", info=true) }}
        {{ return(none) }}
    {% endif %}

    {#- The same six tables the Power BI semantic model imports. -#}
    {% set gold_models = [
        'fct_order_unit_economics',
        'dim_sellers',
        'dim_customers',
        'dim_products',
        'dim_carriers',
        'dim_date'
    ] %}

    {% for model_name in gold_models %}
        {% set relation = ref(model_name) %}
        {% set target_file = export_dir ~ '/' ~ model_name ~ '.parquet' %}
        {% do run_query("copy (select * from " ~ relation ~ ") to '" ~ target_file ~ "' (format parquet)") %}
        {{ log("exported " ~ relation ~ " -> " ~ target_file, info=true) }}
    {% endfor %}

{% endmacro %}
