---
name: hygiene-postgres
description: The daily hygiene checks for one PostgreSQL database. Each check names its catalogue entry, its count query, and its detail query.
---
# PostgreSQL hygiene

Every check below goes into `checked` as `{target: <database>, check: <name>}`.
- If its count is above 0: one finding.
  - `value` is the count, with the unit given below.
  - `detail` lists the top rows of the detail query (at most 20) by name: a Markdown list, one
    item (`- `) per row, one line each, with the row's own numbers. What to do with them goes in the
    finding's `fix` and `fix_code`, not in `detail`.
    Run the detail query for every check that found something. A count with no names is not a
    finding a person can act on.
- If the count is 0: no finding.

Send each query as ONE line, with no semicolon.

| check | severity | unit |
|---|---|---|
| hygiene_monitoring_off | warning | settings |
| index_unused | info | objects |
| index_duplicate | warning | objects |
| index_advice | info | objects |
| hygiene_vacuum | warning | objects |
| hygiene_stats | info | objects |
| hygiene_xid_age | critical | databases |
| hygiene_long_tx | critical | sessions |
| hygiene_connections | from the query | percent |

## hygiene_monitoring_off
`SELECT (CASE WHEN EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_stat_statements') THEN 0 ELSE 1 END) + (CASE WHEN current_setting('log_lock_waits') = 'on' THEN 0 ELSE 1 END) AS n, current_setting('log_lock_waits') AS log_lock_waits`

Fix:
- `CREATE EXTENSION pg_stat_statements` (it must also be in `shared_preload_libraries`);
- set `log_lock_waits = on`. On RDS and Cloud SQL both go through the parameter group or flags.

## index_unused
- First:
  `SELECT EXTRACT(EPOCH FROM now() - COALESCE((SELECT stats_reset FROM pg_stat_database WHERE datname = current_database()), pg_postmaster_start_time()))::bigint AS stats_age_s`
  Below 1209600 (14 days), the statistics are too young: don't judge this check (it is not run).
- Count: `SELECT count(*) AS n FROM pg_stat_user_indexes s JOIN pg_index i ON i.indexrelid = s.indexrelid WHERE s.idx_scan = 0 AND NOT i.indisunique AND NOT i.indisprimary AND pg_relation_size(s.indexrelid) > 1048576 AND s.schemaname NOT IN ('hdb_catalog') AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid) AND NOT EXISTS (SELECT 1 FROM pg_constraint f WHERE f.contype = 'f' AND f.conrelid = i.indrelid AND (i.indkey::int2[])[0:array_length(f.conkey, 1) - 1] @> f.conkey) AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = i.indrelid AND dep.deptype = 'e')`
- Detail: `SELECT s.schemaname, s.relname, s.indexrelname, pg_size_pretty(pg_relation_size(s.indexrelid)) AS size FROM pg_stat_user_indexes s JOIN pg_index i ON i.indexrelid = s.indexrelid WHERE s.idx_scan = 0 AND NOT i.indisunique AND NOT i.indisprimary AND pg_relation_size(s.indexrelid) > 1048576 AND s.schemaname NOT IN ('hdb_catalog') AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid) AND NOT EXISTS (SELECT 1 FROM pg_constraint f WHERE f.contype = 'f' AND f.conrelid = i.indrelid AND (i.indkey::int2[])[0:array_length(f.conkey, 1) - 1] @> f.conkey) AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = i.indrelid AND dep.deptype = 'e') ORDER BY pg_relation_size(s.indexrelid) DESC LIMIT 20`
- Never listed: primary keys, unique indexes, indexes backing a constraint, an index whose
  leading columns are a foreign key's columns (dropping it slows deletes and updates on the parent
  table), extensions' tables and the `hdb_catalog` schema.

Fix: check replicas too (the counters are per server), then `DROP INDEX CONCURRENTLY`.

## index_duplicate
Indexes on the same table with the same columns, operator classes, order, expressions and
predicate. In each group the query names the one to keep: a valid one first (a failed
`CREATE INDEX CONCURRENTLY` leaves an invalid one), then the one backing a constraint, the primary
key, a unique index, the most scanned, the oldest. An index backing a constraint (primary key,
unique, exclusion, or the one a foreign key references) is never one to drop.
- Count: `WITH ix AS (SELECT i.indexrelid, i.indrelid, i.indkey::text || ' ' || i.indclass::text || ' ' || i.indoption::text || ' ' || coalesce(i.indexprs::text, '') || ' ' || coalesce(i.indpred::text, '') AS sig, EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid) AS backs_constraint, i.indisvalid, i.indisprimary, i.indisunique, coalesce(s.idx_scan, 0) AS scans FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid JOIN pg_namespace n ON n.oid = t.relnamespace LEFT JOIN pg_stat_user_indexes s ON s.indexrelid = i.indexrelid WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'hdb_catalog') AND n.nspname NOT LIKE 'pg_toast%' AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = t.oid AND dep.deptype = 'e')), r AS (SELECT ix.*, row_number() OVER w AS rn, count(*) OVER (PARTITION BY indrelid, sig) AS cnt, first_value(indexrelid) OVER w AS keep FROM ix WINDOW w AS (PARTITION BY indrelid, sig ORDER BY indisvalid DESC, backs_constraint DESC, indisprimary DESC, indisunique DESC, scans DESC, indexrelid)) SELECT count(*) AS n FROM r WHERE cnt > 1 AND rn > 1 AND NOT backs_constraint`
- Detail: `WITH ix AS (SELECT i.indexrelid, i.indrelid, i.indkey::text || ' ' || i.indclass::text || ' ' || i.indoption::text || ' ' || coalesce(i.indexprs::text, '') || ' ' || coalesce(i.indpred::text, '') AS sig, EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = i.indexrelid) AS backs_constraint, i.indisvalid, i.indisprimary, i.indisunique, coalesce(s.idx_scan, 0) AS scans FROM pg_index i JOIN pg_class t ON t.oid = i.indrelid JOIN pg_namespace n ON n.oid = t.relnamespace LEFT JOIN pg_stat_user_indexes s ON s.indexrelid = i.indexrelid WHERE n.nspname NOT IN ('pg_catalog', 'information_schema', 'hdb_catalog') AND n.nspname NOT LIKE 'pg_toast%' AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = t.oid AND dep.deptype = 'e')), r AS (SELECT ix.*, row_number() OVER w AS rn, count(*) OVER (PARTITION BY indrelid, sig) AS cnt, first_value(indexrelid) OVER w AS keep FROM ix WINDOW w AS (PARTITION BY indrelid, sig ORDER BY indisvalid DESC, backs_constraint DESC, indisprimary DESC, indisunique DESC, scans DESC, indexrelid)) SELECT indrelid::regclass AS table_name, (SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = r.indexrelid) AS drop_index, (SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = r.keep) AS keep_index, scans, pg_size_pretty(pg_relation_size(indexrelid)) AS size FROM r WHERE cnt > 1 AND rn > 1 AND NOT backs_constraint ORDER BY pg_relation_size(indexrelid) DESC LIMIT 20`
- `detail`: per row, "drop `drop_index` (duplicates `keep_index`)", with its scans and size.

Fix: `DROP INDEX CONCURRENTLY <drop_index>`, for a person to run after checking replicas.

## index_advice
Large tables that queries read whole, again and again, and the statements behind it. Needs
`pg_stat_statements` and PostgreSQL 13 or later (its time columns); else not run, and say why in
`evidence` (`hygiene_monitoring_off` says how to add the extension). Partitions are left out:
their statements name the parent table.
- Count: `SELECT count(*) AS n FROM pg_stat_user_tables t WHERE t.n_live_tup >= 10000 AND t.seq_scan >= 1000 AND t.seq_tup_read / t.seq_scan >= 10000 AND t.schemaname NOT IN ('hdb_catalog', 'pg_catalog', 'information_schema') AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = t.relid AND dep.deptype = 'e') AND NOT EXISTS (SELECT 1 FROM pg_inherits h WHERE h.inhrelid = t.relid)`
- Detail (the five tables read most, each with its three statements that took the most time):
  `WITH t AS (SELECT t.relid, t.schemaname, t.relname, t.n_live_tup, t.seq_scan, t.seq_tup_read, COALESCE(t.idx_scan, 0) AS idx_scan, t.n_tup_ins + t.n_tup_upd + t.n_tup_del AS writes, '[[:<:]]' || regexp_replace(t.relname, '[^[:alnum:]_]', '.', 'g') || '[[:>:]]' AS rel FROM pg_stat_user_tables t WHERE t.n_live_tup >= 10000 AND t.seq_scan >= 1000 AND t.seq_tup_read / t.seq_scan >= 10000 AND t.schemaname NOT IN ('hdb_catalog', 'pg_catalog', 'information_schema') AND NOT EXISTS (SELECT 1 FROM pg_depend dep WHERE dep.classid = 'pg_class'::regclass AND dep.objid = t.relid AND dep.deptype = 'e') AND NOT EXISTS (SELECT 1 FROM pg_inherits h WHERE h.inhrelid = t.relid) ORDER BY t.seq_tup_read DESC LIMIT 5), q AS (SELECT t.relid, s.queryid, s.calls, s.total_exec_time, s.mean_exec_time, regexp_replace(s.query, '[[:space:]]+', ' ', 'g') AS flat, row_number() OVER (PARTITION BY t.relid ORDER BY s.total_exec_time DESC) AS rn FROM t JOIN pg_stat_statements s ON s.dbid = (SELECT oid FROM pg_database WHERE datname = current_database()) AND s.query ~* t.rel AND s.query ~* '[[:<:]]where[[:>:]]') SELECT t.schemaname || '.' || t.relname AS table_name, to_char(t.n_live_tup, 'FM999,999,999,999,990') AS live_rows, to_char(t.seq_scan, 'FM999,999,999,999,990') AS full_scans, to_char(t.seq_tup_read / t.seq_scan, 'FM999,999,999,999,990') AS rows_per_full_scan, to_char(t.idx_scan, 'FM999,999,999,999,990') AS index_scans, to_char(t.writes, 'FM999,999,999,999,990') AS writes, to_char(pg_relation_size(t.relid) / 1048576.0, 'FM999,999,990.0') AS table_mb, (SELECT string_agg(regexp_replace(i.indexdef, '^.* USING ', ''), '; ' ORDER BY i.indexname) FROM pg_indexes i WHERE i.schemaname = t.schemaname AND i.tablename = t.relname) AS indexes, q.queryid::text AS queryid, to_char(q.calls, 'FM999,999,999,999,990') AS calls, to_char(q.mean_exec_time::numeric, 'FM999,999,999,990.0') AS mean_ms, left(q.flat, 120) AS starts, left(COALESCE(substring(substring(q.flat FROM '(?i)' || t.rel || '.*$') FROM '(?i)[[:<:]]where[[:>:]].*$'), substring(q.flat FROM '(?i)[[:<:]]where[[:>:]].*$')), 400) AS filter, (SELECT COALESCE(to_char(d.stats_reset, 'FMDD Mon YYYY'), 'at least ' || to_char(pg_postmaster_start_time(), 'FMDD Mon YYYY')) FROM pg_stat_database d WHERE d.datname = current_database()) AS stats_since FROM t LEFT JOIN q ON q.relid = t.relid AND q.rn <= 3 ORDER BY t.seq_tup_read DESC, q.rn`
- `stats_since` is when the counts start. It reads "at least <date>" when they were never reset: that date
  is the server's last start, and the counts can go back further. Copy it as it is.
- The title: "<n> large tables read whole again and again". When `n` is above 5, add "; advice for the
  five read most", and advise on those five only.
- Copy every number as the query wrote it, separators included, and never put one right after `=`,
  `<` or `>` ("36,077,287 writes", not `writes=36077287`): masking replaces a bare number there
  with `?`.
- `detail`: one list item per table, one line: the table, its rows, size (`table_mb` MB), full
  scans, and its advice in a few words (new index, an index that doesn't fit, an index already
  fits, or no advice and why), marked unverified. For example
  "- `public.orders`: 2,600,000 rows, 822.0 MB, 557,000 full scans; new index on (customer_id, created_at), unverified".
- `evidence` on the finding, each with `source` the detail query. Never in `detail`:
  - one claim per table: "<table>: <writes> writes and <index_scans> index scans since
    <stats_since>; indexes: <indexes>";
  - one claim per statement: "<table>: queryid <queryid>, <calls> calls, <mean_ms> ms mean: <starts>",
    then its `filter` when `starts` doesn't reach it.
- The advice per table, from its statements' `filter` (the `WHERE` after the table's name, up to 400
  characters; `starts` is the statement's first 120). Name only columns you can read in a `filter` as
  this table's own:
  - **New:** no index starts with the columns a statement filters on by equality (then by range):
    `CREATE INDEX CONCURRENTLY ON <table_name> (<equality columns>, <range columns>)`. Always with
    the queryids of the statements it would help: an index with no statement behind it is not advice.
  - **Existing index that doesn't fit:** say which index and why (it starts with a column the
    statement doesn't filter on, or it is partial with a condition the statement doesn't have),
    and suggest the index above.
  - **An index already fits:** say so and that the planner still reads the table whole; the
    statistics or the data's spread are the place to look, not a new index.
  - **The filter can't be read** (cut before this table's columns, or a function or `OR` over them
    that a plain index doesn't serve): say so and suggest no index. Never guess the columns.
  - Its cost: roughly the size of the columns it holds (the table is `table_mb` MB), and every
    one of `writes` would also update it.
  - Mark every advice **unverified**: the task agent doesn't read query plans on PostgreSQL yet (EXPLAIN
    needs SELECT on the table, which a monitoring login doesn't have). With `hypopg` installed and
    SELECT granted, a person can check it: `SELECT hypopg_create_index('CREATE INDEX ON ...')`,
    then `EXPLAIN` the statement.
- A statement that only mentions the table in a subquery or a comment, or names another
  schema's table of the same name: leave it out of that table's advice.
- A table with no statement left (no `queryid`), or whose statements read
  `<insufficient privilege>`: no advice for it; list it with "no statement names it". When every
  statement reads `<insufficient privilege>`, the check is not run: the login needs
  `pg_read_all_stats` to see other roles' statements; say so in `evidence`.

Fix: the advice above, for a person to review and run with `CONCURRENTLY`, after checking
replicas and the write cost.
- `fix`: per new index, the queryids it is for. Then: check each new index first: with the `hypopg` extension, create it as a hypothetical
  index (`hypopg_create_index` on the statement in `fix_code`, without `CONCURRENTLY`), then
  `EXPLAIN` the query; create it only if the plan uses it. Write no quoted text in `fix`: masking
  replaces it. For an index that already fits,
  run `ANALYZE` on the table and look at the data's spread instead.
- `fix_code`: every **new** index as its `CREATE INDEX CONCURRENTLY` statement, one per line, with
  the real names. Left out when no table got a new index.

## hygiene_vacuum
- Count: `SELECT count(*) AS n FROM pg_stat_user_tables WHERE n_dead_tup > 10000 AND n_dead_tup > 0.2 * GREATEST(n_live_tup, 1)`
- Detail: the same, selecting `schemaname, relname, n_live_tup, n_dead_tup, last_autovacuum`, ordered by `n_dead_tup DESC`, `LIMIT 20`.

Fix: find why autovacuum falls behind. Look for long transactions or replication slots holding
old rows, then tune `autovacuum_vacuum_scale_factor` on the table.

## hygiene_stats
- Count: `SELECT count(*) AS n FROM pg_stat_user_tables WHERE n_live_tup > 10000 AND n_mod_since_analyze > 0.2 * n_live_tup`
- Detail: the same, selecting `schemaname, relname, n_live_tup, n_mod_since_analyze, GREATEST(last_analyze, last_autoanalyze) AS last_analyzed`, ordered by `n_mod_since_analyze DESC`, `LIMIT 20`.

Fix: `ANALYZE` the table, and lower `autovacuum_analyze_scale_factor` for it.

## hygiene_xid_age
`SELECT count(*) AS n FROM pg_database WHERE age(datfrozenxid) > 500000000`

Detail: `SELECT datname, age(datfrozenxid) AS xid_age FROM pg_database WHERE age(datfrozenxid) > 500000000 ORDER BY 2 DESC LIMIT 20`

Fix: urgent. Find what blocks freezing (old transactions, abandoned replication slots, prepared
transactions) and run `VACUUM (FREEZE)`. At 2 billion the database stops taking writes.

## hygiene_long_tx
- Count (any client transaction open longer than 10 minutes, running or idle, as on the other engines): `SELECT count(*) AS n FROM pg_stat_activity WHERE xact_start < now() - interval '10 minutes' AND backend_type = 'client backend'`
- Detail: the same, selecting `pid, usename, application_name, state, xact_start, left(query, 120) AS last_query`, ordered by `xact_start`, `LIMIT 20`.

Fix: have the owning client commit, or set `idle_in_transaction_session_timeout`.

## hygiene_connections
How full the connection limit is at sweep time. The query works out the percent and the severity;
never work them out yourself. It counts client connections on the whole server (the limit is the
server's) against `max_connections` less the slots kept for superusers and, on RDS, for AWS.
`rdsadmin` and `cloudsqladmin` sessions use those kept slots and are not counted.

`SELECT c.connections, c.max_connections, c.reserved, CAST(round(100.0 * c.connections / NULLIF(c.max_connections - c.reserved, 0), 1) AS float) AS percent, CASE WHEN c.connections * 100 >= 95 * (c.max_connections - c.reserved) THEN 'critical' WHEN c.connections * 100 >= 80 * (c.max_connections - c.reserved) THEN 'warning' ELSE 'ok' END AS severity FROM (SELECT (SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend' AND COALESCE(usename, '') NOT IN ('rdsadmin', 'cloudsqladmin')) AS connections, current_setting('max_connections')::int AS max_connections, current_setting('superuser_reserved_connections')::int + COALESCE(NULLIF(current_setting('reserved_connections', true), '')::int, 0) + COALESCE(NULLIF(current_setting('rds.rds_superuser_reserved_connections', true), '')::int, 0) AS reserved) c`

- `checked` whatever the severity.
- `severity` `ok`: no finding.
- `warning` or `critical`: one finding with that severity, title "Connections at <percent>% of the
  limit" (the percent as read), `value` `percent`, `unit` percent. `detail`: the connections, the
  limit and the kept slots as read, and that this is a reading at sweep time.

Fix: find who holds the connections (`pg_stat_activity` by `application_name` and `client_addr`),
then put a connection pooler in front (PgBouncer, RDS Proxy) or raise `max_connections` (each
connection costs memory; on RDS and Cloud SQL through the parameter group or flags).
