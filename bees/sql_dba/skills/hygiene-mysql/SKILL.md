---
name: hygiene-mysql
description: The daily hygiene checks for one MySQL database. Each check names its catalogue entry, its count query, and its detail query.
---
# MySQL hygiene

Every check below goes into `checked` as `{target: <database>, check: <name>}`.
- If its count is above 0: one finding.
  - `value` is the count, with the unit given below.
  - `detail` lists the top rows of the detail query (at most 20) by name: a Markdown list, one
    item (`- `) per row, one line each, with the row's own numbers. What to do with them goes in the
    finding's `fix` and `fix_code`, not in `detail`.
    Run the detail query for every check that found something. A count with no names is not a
    finding a person can act on.
- If the count is 0: no finding.

`SYS` below means the schemas to leave out:
`('mysql','sys','performance_schema','information_schema')`.

| check | severity | unit |
|---|---|---|
| hygiene_monitoring_off | warning | settings |
| index_duplicate | warning | objects |
| index_unused | info | objects |
| index_advice | info | objects |
| hygiene_no_primary_key | warning | objects |
| hygiene_fragmentation | info | objects |
| hygiene_long_tx | critical | sessions |
| hygiene_connections | from the query | percent |

## hygiene_monitoring_off
`SELECT (@@performance_schema = 0) + (@@innodb_print_all_deadlocks = 0) AS n, @@performance_schema AS performance_schema, @@innodb_print_all_deadlocks AS print_all_deadlocks`

Fix:
- turn on `performance_schema` (needs a restart);
- turn on `innodb_print_all_deadlocks` (dynamic; on RDS, through the parameter group). Without it,
  only the last deadlock is kept.

## index_duplicate
An index whose columns another index on the table already starts with (`sys.schema_redundant_indexes`
names both: the redundant one and the dominant one to keep). The primary key and unique indexes are
never the one to drop.
- Count: `SELECT COUNT(DISTINCT r.table_schema, r.table_name, r.redundant_index_name) AS n FROM sys.schema_redundant_indexes r JOIN information_schema.statistics s ON s.table_schema = r.table_schema AND s.table_name = r.table_name AND s.index_name = r.redundant_index_name AND s.seq_in_index = 1 WHERE r.table_schema NOT IN SYS AND r.redundant_index_name <> 'PRIMARY' AND s.non_unique = 1`
- Detail: `SELECT r.table_schema, r.table_name, r.redundant_index_name, MIN(r.redundant_index_columns) AS redundant_index_columns, MIN(r.dominant_index_name) AS dominant_index_name, MIN(r.sql_drop_index) AS sql_drop_index FROM sys.schema_redundant_indexes r JOIN information_schema.statistics s ON s.table_schema = r.table_schema AND s.table_name = r.table_name AND s.index_name = r.redundant_index_name AND s.seq_in_index = 1 WHERE r.table_schema NOT IN SYS AND r.redundant_index_name <> 'PRIMARY' AND s.non_unique = 1 GROUP BY r.table_schema, r.table_name, r.redundant_index_name LIMIT 20`
- `detail`: per row, "drop `redundant_index_name` (`dominant_index_name` covers it)". An index
  covered by several others is one row, naming one of them.

Fix: drop the redundant index after checking that no query hint names it. Quote `sql_drop_index`
as the statement to review; never run it.

## index_unused
- Don't judge this check (it is not run) in two cases:
  - `performance_schema` is off: the view is then always empty;
  - `SHOW GLOBAL STATUS LIKE 'Uptime'` is below 1209600 seconds (14 days): the counters are too
    young to trust.
- Count: `SELECT COUNT(*) AS n FROM sys.schema_unused_indexes u JOIN information_schema.statistics s ON s.table_schema = u.object_schema AND s.table_name = u.object_name AND s.index_name = u.index_name AND s.seq_in_index = 1 WHERE u.object_schema NOT IN SYS AND s.non_unique = 1 AND NOT EXISTS (SELECT 1 FROM information_schema.KEY_COLUMN_USAGE k WHERE k.TABLE_SCHEMA = s.table_schema AND k.TABLE_NAME = s.table_name AND k.REFERENCED_TABLE_NAME IS NOT NULL AND k.ORDINAL_POSITION = 1 AND k.COLUMN_NAME = s.column_name)`
- Detail: `SELECT u.object_schema, u.object_name, u.index_name FROM sys.schema_unused_indexes u JOIN information_schema.statistics s ON s.table_schema = u.object_schema AND s.table_name = u.object_name AND s.index_name = u.index_name AND s.seq_in_index = 1 WHERE u.object_schema NOT IN SYS AND s.non_unique = 1 AND NOT EXISTS (SELECT 1 FROM information_schema.KEY_COLUMN_USAGE k WHERE k.TABLE_SCHEMA = s.table_schema AND k.TABLE_NAME = s.table_name AND k.REFERENCED_TABLE_NAME IS NOT NULL AND k.ORDINAL_POSITION = 1 AND k.COLUMN_NAME = s.column_name) LIMIT 20`
- Never listed: the primary key, unique indexes, and an index that starts with a foreign key's
  column (InnoDB needs an index on a foreign key's columns, and it slows deletes on the parent
  table without one).

Fix: confirm with the owning team that no monthly job uses it, then drop it. Unused indexes still
cost every write.

## index_advice
Large tables whose rows queries read without an index, millions of times over, and the statements
behind it. `<database>` is the entry's database, written as a quoted string.
- Not run when `performance_schema` is off, or when
  `SELECT ENABLED FROM performance_schema.setup_consumers WHERE NAME = 'statements_digest'` isn't
  `YES`: say why in `evidence`.
- Count (a table counts only when a statement with a `WHERE` is behind the reads: a backup reads whole
  tables too):
  `SELECT COUNT(*) AS n FROM performance_schema.table_io_waits_summary_by_index_usage w JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = w.OBJECT_SCHEMA AND t.TABLE_NAME = w.OBJECT_NAME WHERE w.OBJECT_SCHEMA = '<database>' AND w.INDEX_NAME IS NULL AND w.COUNT_FETCH >= 10000000 AND t.TABLE_ROWS >= 10000 AND EXISTS (SELECT 1 FROM performance_schema.events_statements_summary_by_digest d WHERE d.SCHEMA_NAME = '<database>' AND LOCATE(CONCAT(CHAR(96 USING utf8mb4), w.OBJECT_NAME, CHAR(96 USING utf8mb4)), d.DIGEST_TEXT) > 0 AND LOCATE('WHERE ', d.DIGEST_TEXT) > 0 AND d.SUM_NO_INDEX_USED + d.SUM_NO_GOOD_INDEX_USED > 0 AND d.SUM_ROWS_EXAMINED >= 1000000)`
- Detail, two queries in one turn. The five tables read most:
  `SELECT t.TABLE_NAME AS table_name, FORMAT(t.TABLE_ROWS, 0) AS live_rows, FORMAT((t.DATA_LENGTH + t.INDEX_LENGTH) / 1048576, 1) AS table_mb, FORMAT(w.COUNT_FETCH, 0) AS rows_read_without_index, FORMAT(b.COUNT_INSERT + b.COUNT_UPDATE + b.COUNT_DELETE, 0) AS writes, (SELECT GROUP_CONCAT(k.part ORDER BY k.INDEX_NAME SEPARATOR ', ') FROM (SELECT s.TABLE_NAME, s.INDEX_NAME, CONCAT(s.INDEX_NAME, ' (', GROUP_CONCAT(COALESCE(s.COLUMN_NAME, 'expression') ORDER BY s.SEQ_IN_INDEX SEPARATOR ', '), ')') AS part FROM information_schema.STATISTICS s WHERE s.TABLE_SCHEMA = '<database>' GROUP BY s.TABLE_NAME, s.INDEX_NAME) k WHERE k.TABLE_NAME = t.TABLE_NAME) AS indexes, (SELECT DATE_FORMAT(NOW() - INTERVAL g.VARIABLE_VALUE SECOND, '%e %b %Y') FROM performance_schema.global_status g WHERE g.VARIABLE_NAME = 'Uptime') AS since FROM performance_schema.table_io_waits_summary_by_index_usage w JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = w.OBJECT_SCHEMA AND t.TABLE_NAME = w.OBJECT_NAME JOIN performance_schema.table_io_waits_summary_by_table b ON b.OBJECT_SCHEMA = w.OBJECT_SCHEMA AND b.OBJECT_NAME = w.OBJECT_NAME WHERE w.OBJECT_SCHEMA = '<database>' AND w.INDEX_NAME IS NULL AND w.COUNT_FETCH >= 10000000 AND t.TABLE_ROWS >= 10000 AND EXISTS (SELECT 1 FROM performance_schema.events_statements_summary_by_digest d WHERE d.SCHEMA_NAME = '<database>' AND LOCATE(CONCAT(CHAR(96 USING utf8mb4), w.OBJECT_NAME, CHAR(96 USING utf8mb4)), d.DIGEST_TEXT) > 0 AND LOCATE('WHERE ', d.DIGEST_TEXT) > 0 AND d.SUM_NO_INDEX_USED + d.SUM_NO_GOOD_INDEX_USED > 0 AND d.SUM_ROWS_EXAMINED >= 1000000) ORDER BY w.COUNT_FETCH DESC LIMIT 5`

  The statements behind them, for each of those five tables the three that took the most time:
  `SELECT x.table_name, x.digest, FORMAT(x.calls, 0) AS calls, FORMAT(x.mean_ms, 1) AS mean_ms, FORMAT(x.examined / x.calls, 0) AS rows_examined_per_call, LEFT(x.q, 120) AS starts, LEFT(SUBSTRING(x.q, LOCATE('WHERE ', x.q, IF(LOCATE('WHERE ', x.q, x.at_table) > 0, x.at_table, 1))), 400) AS filter FROM (SELECT m.table_name, m.fetched, s.DIGEST AS digest, s.COUNT_STAR AS calls, s.AVG_TIMER_WAIT / 1000000000 AS mean_ms, s.SUM_ROWS_EXAMINED AS examined, s.SUM_TIMER_WAIT AS total_t, REPLACE(s.DIGEST_TEXT, CHAR(96 USING utf8mb4), '') AS q, LOCATE(m.table_name, REPLACE(s.DIGEST_TEXT, CHAR(96 USING utf8mb4), '')) AS at_table FROM (SELECT w.OBJECT_NAME AS table_name, w.COUNT_FETCH AS fetched, SUBSTRING_INDEX(GROUP_CONCAT(d.DIGEST ORDER BY d.SUM_TIMER_WAIT DESC), ',', 3) AS top_digests FROM performance_schema.table_io_waits_summary_by_index_usage w JOIN information_schema.TABLES t ON t.TABLE_SCHEMA = w.OBJECT_SCHEMA AND t.TABLE_NAME = w.OBJECT_NAME JOIN performance_schema.events_statements_summary_by_digest d ON d.SCHEMA_NAME = '<database>' AND LOCATE(CONCAT(CHAR(96 USING utf8mb4), w.OBJECT_NAME, CHAR(96 USING utf8mb4)), d.DIGEST_TEXT) > 0 AND LOCATE('WHERE ', d.DIGEST_TEXT) > 0 AND d.SUM_NO_INDEX_USED + d.SUM_NO_GOOD_INDEX_USED > 0 AND d.SUM_ROWS_EXAMINED >= 1000000 WHERE w.OBJECT_SCHEMA = '<database>' AND w.INDEX_NAME IS NULL AND w.COUNT_FETCH >= 10000000 AND t.TABLE_ROWS >= 10000 GROUP BY w.OBJECT_NAME, w.COUNT_FETCH ORDER BY w.COUNT_FETCH DESC LIMIT 5) m JOIN performance_schema.events_statements_summary_by_digest s ON s.SCHEMA_NAME = '<database>' AND FIND_IN_SET(s.DIGEST, m.top_digests) > 0) x ORDER BY x.fetched DESC, x.total_t DESC`
- `since` is when the server started. MySQL restarts a table's reads and writes when an index is added
  to it or dropped, so a table's counts can cover less time: say "counted since <since>, or since its
  indexes last changed" in its evidence. A table whose new index works leaves this check on the next sweep.
- The title: "<n> large tables read without an index". When `n` is above 5, add "; advice for the five
  read most", and advise on those five only.
- Copy every number as the query wrote it, separators included, and never put one right after `=`,
  `<` or `>`: masking replaces a bare number there with `?`.
- `detail`: one list item per table, one line: the table, its rows (MySQL's estimate), size
  (`table_mb` MB), the rows read without an index, and its advice in a few words,
  marked unverified. For example
  "- `orders`: 2,600,000 rows, 822.0 MB, 41,000,000 rows read without an index; new index on (customer_id, created_at), unverified".
- `evidence` on the finding, each with `source` the query it came from. Never in `detail`:
  - one claim per table: "<table>: <writes> writes counted since <since>, or since its indexes last
    changed; indexes: <indexes>";
  - one claim per statement: "<table>: digest <digest>, <calls> calls, <mean_ms> ms mean,
    <rows_examined_per_call> rows examined per call: <starts>", then its `filter` when `starts`
    doesn't reach it.
- The advice per table, from its statements' `filter` (the `WHERE` after the table's name, up to 400
  characters; `starts` is the statement's first 120). Name only columns you can read in a `filter` as
  this table's own. A digest prints a column whose name is also a keyword in capitals (`STATUS`):
  write it as `indexes` does.
  - **New:** no index starts with the columns a statement filters on by equality (then by range).
    Always with the digests of the statements it would help: an index with no statement behind it is
    not advice.
  - **Existing index that doesn't fit:** say which index and why (it starts with a column the
    statement doesn't filter on), and suggest the index above.
  - **An index already fits:** say so and that the optimizer still doesn't use it well; the
    statistics (`ANALYZE TABLE`) or the data's spread are the place to look, not a new index.
  - **The filter can't be read** (cut before this table's columns, or a function, a leading `%` or an
    `OR` over them that a plain index doesn't serve): say so and suggest no index. Never guess the
    columns.
  - Its cost: roughly the size of the columns it holds, and every one of `writes` would also update
    it.
  - Mark every advice **unverified**: the task agent doesn't read query plans on MySQL. Send no
    `EXPLAIN`, and never read `QUERY_SAMPLE_TEXT`: it holds the statements' real values.
- A statement that only writes to the table (`INSERT INTO` it from another one), or whose `WHERE` is on
  another table: leave it out of that table's advice. A table with no statement left: no advice; list
  it with "no statement names it".

Fix: the advice above, for a person to review and run after checking replicas and the write cost.
- `fix`: per new index, the digests it is for. Then: create it on a copy or a replica first and
  `EXPLAIN` the query there; keep it only if the plan uses it. `LOCK=NONE` makes the statement fail
  rather than block writes, when MySQL can't build the index online. Write no quoted text in `fix`:
  masking replaces it. For an index that already fits, run `ANALYZE TABLE` and look at the data's
  spread instead.
- `fix_code`: every **new** index, one statement per line, with the real names:
  `CREATE INDEX idx_<table>_<columns> ON <table> (<equality columns>, <range columns>) ALGORITHM=INPLACE LOCK=NONE;`
  An index name is at most 64 characters. Left out when no table got a new index.

## hygiene_no_primary_key
- Count: `SELECT COUNT(*) AS n FROM information_schema.tables t WHERE t.table_type = 'BASE TABLE' AND t.table_schema NOT IN SYS AND NOT EXISTS (SELECT 1 FROM information_schema.table_constraints c WHERE c.table_schema = t.table_schema AND c.table_name = t.table_name AND c.constraint_type = 'PRIMARY KEY')`
- Detail: the same query, selecting `t.table_schema, t.table_name, t.table_rows`, ordered by
  `t.table_rows DESC`, `LIMIT 20`.

Fix: add a primary key. InnoDB otherwise uses a hidden one, and row-based replication slows
down.

## hygiene_fragmentation
- Count: `SELECT COUNT(*) AS n FROM information_schema.tables WHERE table_schema NOT IN SYS AND engine = 'InnoDB' AND data_free > 104857600 AND data_free > 0.2 * (data_length + index_length)`
- Detail: the same query, selecting `table_schema, table_name, ROUND(data_free/1048576) AS free_mb, ROUND((data_length+index_length)/1048576) AS size_mb`, ordered by `data_free DESC`, `LIMIT 20`.

Fix: `OPTIMIZE TABLE` (or `ALTER TABLE ... FORCE`) in a quiet window. It rebuilds the table.

## hygiene_long_tx
- Count: `SELECT COUNT(*) AS n FROM information_schema.innodb_trx WHERE trx_started < NOW() - INTERVAL 10 MINUTE`
- Detail: `SELECT trx_id, trx_started, trx_state, trx_rows_locked, trx_mysql_thread_id FROM information_schema.innodb_trx WHERE trx_started < NOW() - INTERVAL 10 MINUTE ORDER BY trx_started LIMIT 20`

Fix: find the client holding the transaction (thread id → `performance_schema.threads`) and have
its owner commit or end it. Old transactions hold locks and stop purge.

## hygiene_connections
How full the connection limit is at sweep time. The query works out the percent and the severity;
never work them out yourself. It counts the server's connections (the limit is the server's).

`SELECT CAST(s.VARIABLE_VALUE AS UNSIGNED) AS connections, @@max_connections AS max_connections, ROUND(100 * s.VARIABLE_VALUE / @@max_connections, 1) AS percent, CASE WHEN s.VARIABLE_VALUE * 100 >= 95 * @@max_connections THEN 'critical' WHEN s.VARIABLE_VALUE * 100 >= 80 * @@max_connections THEN 'warning' ELSE 'ok' END AS severity FROM performance_schema.global_status s WHERE s.VARIABLE_NAME = 'Threads_connected'`

- No row (`performance_schema` is off): not run, and `evidence` says why. `hygiene_monitoring_off`
  is the finding.
- Otherwise `checked`, whatever the severity.
- `severity` `ok`: no finding.
- `warning` or `critical`: one finding with that severity, title "Connections at <percent>% of the
  limit" (the percent as read), `value` `percent`, `unit` percent. `detail`: the connections and
  the limit as read, and that this is a reading at sweep time.

Fix: find who holds the connections (`performance_schema.threads` by `PROCESSLIST_USER` and
`PROCESSLIST_HOST`), then put a connection pooler in front (ProxySQL, RDS Proxy) or raise
`max_connections` (each connection costs memory; on RDS and Cloud SQL through the parameter group
or flags).
