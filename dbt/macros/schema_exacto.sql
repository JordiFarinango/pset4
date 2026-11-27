{% macro generate_schema_name(custom_schema_name, node) %}
    {%- if target.database | upper != 'PSET4_SINTETICO' or target.role | upper != 'PSET4_ETL_ROLE' -%}
        {{ exceptions.raise_compiler_error("Destino dbt fuera de la lista sintética") }}
    {%- endif -%}
    {%- if node.resource_type == 'test' -%}
        {{ return(target.schema | upper) }}
    {%- endif -%}
    {%- set layer = custom_schema_name | trim | upper if custom_schema_name else target.schema | upper -%}
    {%- if layer not in ['BRONZE', 'SILVER', 'GOLD'] -%}
        {{ exceptions.raise_compiler_error("Esquema dbt fuera de la lista sintética") }}
    {%- endif -%}
    {{ layer }}
{% endmacro %}
