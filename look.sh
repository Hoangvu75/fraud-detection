#!/usr/bin/env bash
# The tables of the lake in the browser, at http://localhost:4213, until Ctrl+C.
set -euo pipefail
: "${AWS_ENDPOINT_URL:?first: source ../fraud-detection-terraform/floci/env.sh}"

views=$(for database in fraud simulator; do
  aws glue get-tables --database-name "$database" --output text \
    --query "TableList[].[Name, Parameters.metadata_location]" |
    while read -r table metadata; do
      echo "CREATE OR REPLACE VIEW $database.$table AS FROM iceberg_scan('$metadata');"
    done
done)

# DuckDB lives as long as its input stays open
{
  cat <<SQL
INSTALL ui; INSTALL httpfs; INSTALL iceberg; LOAD iceberg;
CREATE SECRET (TYPE s3, KEY_ID '$AWS_ACCESS_KEY_ID', SECRET '$AWS_SECRET_ACCESS_KEY', REGION '$AWS_REGION',
  ENDPOINT '${AWS_ENDPOINT_URL#http://}', URL_STYLE 'path', USE_SSL false);
CREATE SCHEMA fraud; CREATE SCHEMA simulator;
$views
CALL start_ui_server();
SQL
  sleep infinity
} | duckdb
