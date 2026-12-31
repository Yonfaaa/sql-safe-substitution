#!/bin/sh
# Execute in an empty database specified through PGDATABASE.
set -eu
cd "$(dirname "$0")"
psql -Xq -v ON_ERROR_STOP=1 -f data/profile/load.sql
for name in profile narrow
do
    for file in data/"$name"/queries/*.sql
    do
        echo "$file"
        psql -Xq -v ON_ERROR_STOP=1 -o /dev/null -f "$file"
    done
done
