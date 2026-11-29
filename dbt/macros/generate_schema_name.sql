-- Use custom schema names as-is (marts, staging, ...) instead of dbt's
-- default "<target_schema>_<custom>" (analytics_marts), so queries and the
-- dashboard can just say marts.availability_scd2.
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}
