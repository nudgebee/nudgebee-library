# SQL DBA

Checks SQL Server, PostgreSQL and MySQL databases the way a DBA would: daily hygiene, every twelve
hours the deadlocks and blocking that repeat, and every day on SQL Server the waits, the top
queries, the critical queries over time and the queries that got slower, with the code behind them. Findings live on the task agent's
page; the team hears about them in the report channel only when something changed. Every fix is a
plan for a person. The task agent sends only read queries, and before each run it checks that its login
can do nothing more than read. That check is not a guarantee: the guarantee is giving it a
read-only login.

## v0.6 (this version)
What changed since v0.5:
- **Fix pull requests by the code agent.** For a deadlock pattern that repeats, or a query that
  regressed, the task agent no longer reads the repositories itself. It asks the code agent, through its
  automation "Open a database fix pull request" (`open_fix_pr`), to find the code that sends the
  statements in the database's repository and open one pull request with the fix, or say why
  nothing should change. The ask runs without an approval (unless the install's admin set it to ask);
  a person reviews and merges the pull request, and nothing merges on its own.
  - The statements go to the code agent with their literal values replaced by `?`; no instance
    names or row values reach it or the pull request.
  - Each pattern or query is asked about once per repository, one ask at a time per database and
    repository, at most 10 patterns per ask. An ask that hit the daily pull request limit, or one set
    to ask that nobody approved in time, is asked again a day later, at most 3 times; one the
    platform refused is asked again a day later until it gets through; a declined or failed one is not.
  - The run that reads the answer puts the pull request link in its summary. The pattern's note
    names the files and lines the code agent found and links the pull request, from the next sweep
    that reads the pattern. One pull request can be asked for several patterns; the note says how
    many.
- **`repos` per database:** `name=owner/repo` gives a database its own repository; a plain
  `owner/repo` still applies to every database, tried in the order written (a repository where the
  code agent finds nothing is skipped).
- **GitHub access is write** (the code agent opens the pull request). The task agent itself has no GitHub
  tool any more, so it can't read a pull request's state: the deadlock finding closing is the sign
  a fix worked. The code agent reads GitHub through the tenant's GitHub integrations, not only the
  one picked at install.
- The asks and their answers are the task agent's plan, kept by the platform between sweeps. Runs by hand
  never ask.
- Notes written before 0.6.0 kept their code until their pattern was asked about and answered;
  from 0.6.3 they are replaced (below).
- **One subject per deadlock pattern** (0.6.1): a deadlock's subject names each statement once,
  however many sessions ran it, so the same two statements deadlocking across two, three or four
  sessions are one pattern and one finding, not one per session count. A pattern recorded before
  0.6.1 under a repeated part keeps its old subject until its 7 days of deadlocks pass, then
  closes; its deadlocks count under the new subject from the first 0.6.1 sweep, which is a new
  pattern with no note yet, so it is traced (and asked about) again. The Database health
  dashboard's stat tiles are half a row wide, so their titles show.
- **No line from before the code agent** (0.6.3): a deadlock or regression note written before
  0.6.0 named lines the task agent counted itself, and some were wrong (a blank line, a closing
  brace, another statement: #46115). With `repos` set, such a note (or a service and endpoint
  written before `repos` was set) is now written again the next time its pattern is read, as a new
  one (regressions within the sweep's three per run): its pattern is asked about, and until the
  answer the note says `code agent asked` or `code agent not asked yet` instead of the old line.
  Without `repos`, nothing changes.
- **Every line in a note comes from the code agent** (0.14.1, #46115), closing what 0.6.3 left:
  - a "Blocking repeats" note names no file or line. Nobody looks up the code behind a blocking
    snapshot, but each run copied the line an old version had counted (`app/settle.go:60`, a closing
    brace) into the new note;
  - an ask the platform refused before the code agent started (the task agent had no access to the
    repository) is asked again a day later, like one refused because the automation was off. It was
    kept as failed, so its pattern said "look by hand" for good. Asks that earlier versions kept as
    failed are read once more, and those that were refused this way are asked again;
  - `code not found (searched …)`, which versions before 0.6.0 wrote, counts as an old note, so the
    query is asked about;
  - a note lists every place the code agent cited, each with the line the platform found that code
    on, or the file alone when it could not or the code agent cited none. A platform that doesn't
    pass on the citations of a fix gives the file alone. A pattern whose fix is already in an open pull request
    links that pull request.

- **Index advice names statements for every table** (0.20.1, #50996). On MySQL, one busy table could take all
  20 statements the query returns, and the others were listed as having none. Each of the five tables now
  has its own three. On PostgreSQL, counts that were never reset now say "since at least" the server's last
  start, because they can go back further.
- **One card for one problem** (0.20.0, #47944). The task agent says which open findings have one cause:
  deadlocks, lock waits and blocking on the same table, or a regression, a slower critical query and lock
  waits of the same query. The page then shows one card and makes one ticket for all of them. Everything
  else stays a card of its own. It needs a platform that groups findings; an older one shows them as
  before.
  - Sweeps share a problem: each adds the findings it knows about under the name the problem has.
  - A finding the platform opens after a sweep joins its problem on a later sweep, so it can be on its
    own until then.
- **Findings for a database outside its usual range** (0.19.0, #43632). Connections (every engine),
  query CPU and query waits (SQL Server) each open a warning when a reading is far above the
  database's own last 28 days: 3 standard deviations and 50% above the mean, once 14 days are known.
  - A quiet database opens none: below 20 connections, 10 minutes of CPU a day or an hour of waits a
    day, nothing is judged.
  - It opens on one reading and closes after two normal ones in a row.
- **Index advice on MySQL** (0.19.0, #43632, `index_advice`, daily hygiene): the large tables whose rows
  are read without an index, with the statements behind it, the existing indexes, the writes a new
  index would add to, and one advice per table. Unverified: no query plan is read. It needs
  `performance_schema`; a table only a backup reads is left out.
- **Index advice on PostgreSQL shows its numbers and names its queries** (0.19.0, #43632).
  - Write counts showed as `?` when the run wrote them right after `=`, where masking replaces numbers.
    The query now writes every number with separators, and the advice never puts one there.
  - A long statement was cut before its `WHERE`, so the advice for one table changed from day to day. The
    query now returns the `WHERE` itself. When it still can't be read, no index is suggested.
  - Every suggested index names the queryids it is for, and the title says when more tables are read whole
    than the five it advises on.
- **"Checks not run" says why, and is right on a deadlocks sweep** (0.18.1, #48069).
  - A deadlocks sweep now lists a database it could not reach as `deadlock_gate` not run, with the
    reason. It named the database in its summary but reported nothing as skipped. A SQL Server whose
    `system_health` can't be read is listed the same way.
  - Every sweep reports `unreachable`, `identity` and `read_only` as checked for a database that
    passes them, so a database that is back clears on the next sweep, not after three more.
  - The deadlocks sweep always reports `deadlock_gate`, and no sweep reports `preflight`. Neither
    name was defined, so some runs listed them and others didn't, and they showed as not run on a
    healthy day. A `preflight` row an earlier version left goes after three more sweeps.
  - The dashboard's table shows the day, the database, the check and the reason. Its newest day is
    what the "Checks not run" number counts; before, it listed the whole date range under a "Last
    checked" date.

- **One fix pull request per query** (0.18.0). Since 0.16.0 a database had one pull request per
  kind of fix, so one waiting for review held back every other regression, lock wait or slow
  statement there: a new regression was answered with the open pull request of another query. "Open
  a database fix pull request" (1.5.0) now also puts the query (its hash, queryid or digest) in the
  key for `regression`, `lock_wait` and `slow_sql`. Deadlocks keep one pull request per database.
  - Regressions or lock waits that one run asks about together still share one pull request, under
    the first query's key: they often have one cause.
  - More pull requests can be open at once. The limits stay: one ask at a time per database and
    repository, two asks per run, and three pull requests a day. The evidence now lists the pull
    requests already asked for on the database, so the code agent can say one of them already
    makes the fix.
  - Closing a pull request without merging it holds back only the queries it was for, and any query
    the code agent answered with its link.
  - Regression, lock-wait and slow-statement pull requests opened before 0.18.0 have a key without
    the query. A query already in the plan is not asked about again, but one whose earlier ask is
    tried again may get a second pull request.
- **A deadlock that stopped holds others back for 2 days, not 7** (0.18.0). Deadlocks and regressions
  are asked about before lock waits and slow statements. One whose ask had failed kept those waiting
  for 7 days even when it never happened again. One that still happens is asked about again within 2
  days, so an older one no longer holds anything back.
- **A repository the code agent could not read is tried again** (0.18.0). When cloning failed, the
  code agent answered "no change needed", and the query was marked as having no fix for good. That
  answer now counts as an ask that did not finish: asked again a day later, at most 3 tries. Asks
  that earlier versions closed this way stay closed.

- **A large result is read, not cut** (0.17.0). When a query's result is too large to show, the
  platform saves it to a workspace file; the task agent now reads that file with `shell_execute`
  (`jq`, `grep`, `head`, `python3`) instead of working from the part that fit. The shell is only
  for reading those files: it writes none, and every database, log and cloud read still goes
  through its own tool.

- **A fix pull request is in review on its own findings** (0.16.1). An ask now names the subjects
  it is about (`finding_subjects`, the same list as its plan entry), so the page shows those
  patterns, queries or statements as in review while the pull request waits for a person, and no
  other subject of the same database. A slow-statement ask now names its check and statement too
  (only where the subjects are offered), so it shows in review on that statement only. The agent passes the subjects only where the
  platform offers them; elsewhere it leaves them out, and a subject's finding shows no in-review
  badge.

- **One fix pull request per database and kind** (0.16.0). The key the fix step keeps one pull
  request under was written by the task agent and held the time of the ask, so the same deadlock
  asked about on two days could open two pull requests, and a declined fix could come back under
  a new key. "Open a database fix pull request" (1.4.0) now builds the key itself from the
  database's entry name and the kind of fix (deadlock, regression, lock_wait or slow_sql), in lower
  case, with any character the key can't hold made `-` (a name with nothing left becomes `db`).
  Every ask for that database and kind in a repository, a retry too, finds the same pull request:
  an open one is returned, and one a person closed without merging is not opened again.
  - One key per database and kind also means a declined deadlock fix holds back later, different
    deadlock fixes on that database.
  - From 0.18.0 this is for deadlocks only; the other kinds have one per query (above).
  - Pull requests opened before 0.16.0 carry the old key, so the first ask after the upgrade may
    open one more.

- **Checks not run are reported** (0.14.7, #48069). A run lists in `skipped` every check it meant
  to make and couldn't, with the reason: a database that failed preflight, a query that failed,
  or something a check needs that is off (Query Store,
  `pg_stat_statements`, `performance_schema`, wait capture). The Database health dashboard's
  "Checks not run" tile and table now show them, and a later run that checks them clears them.
  - In a hygiene sweep a database that failed preflight is skipped as a whole, so every check the
    page knows for it shows as not run, its open findings too: it really wasn't checked. A
    performance sweep names only its own checks, so a connection that fails only then doesn't
    mark the day's hygiene checks not run. A deadlocks sweep reported none until
    0.18.1 (above). A run by hand names only the checks it was asked for.
  - SQL Server server checks whose label had no database pass preflight are listed under the
    label, one per check.
  - Not listed: a database a run stopped before reaching (the platform keeps the last sweep's
    word), a check waiting on counters under 14 days old, one that doesn't apply (a version too
    old, an RDS error log that isn't exported), and source-account runs.

- **A code search that did not finish is tried again** (0.14.6, #48123). An ask whose run failed
  before the code agent answered (the AI request, the workflow, or its time limit) was kept as failed
  for good, so its pattern said "look by hand" after one passing failure. It is now asked again a
  day later, the next time its pattern is read, at most 3 tries. The fix step finds the pull request
  an earlier try opened, open or closed, so a retry doesn't open a second one. Asks that earlier versions kept as
  failed are read once more, and those that failed this way are asked again.
  - A note that ends in "look by hand" now says why: the code agent gave up after 3 tries (and
    whether the last one did not finish or was not approved in time), the fix changes CI
    configuration, the code agent found no fix, or its answer can't be read any more. A note whose
    ask waits for approval again says so.
  - An ask that is due to be asked again keeps its whole plan entry past 30 days, so a later ask
    keeps its key and the step still finds the pull request an earlier try opened.
  - An ask is asked again only when its pattern deadlocks again (or its query is read again): the
    run needs the statements to ask about. A pattern that stops repeating keeps its last note until
    its finding closes.

## v0.5
What changed since v0.4:
- **Index advice, SQL Server** (`index_advice`, daily hygiene): the indexes SQL Server's optimizer
  asked for, merged with the table's existing indexes (an existing index whose leading keys match
  is extended with INCLUDE columns instead of adding a new one), each with the queries it would help
  (SQL Server 2019 and later name them), the table's size and its writes since the server started.
  Every advice is marked unverified: it is SQL Server's own estimate, and an index can't be tested
  without creating it. Commands are written for a person, never run.
- **The code behind a note** (0.5.8): a note never says it searched a repo it did not search in
  that run. Without GitHub access on the install it says `code not looked up (no GitHub access)`,
  and a deadlock note that says so is traced again a day later, like one that says "code not
  found". Since 0.5.9 the `path:line` is the line `grep -n` finds the statement on, not a counted
  one.
- **Index advice, PostgreSQL** (`index_advice`, daily hygiene, 0.5.7): the large tables queries
  read whole again and again (`pg_stat_user_tables`), each with the `pg_stat_statements`
  statements that took the most time on it and its existing indexes, and one advice per table
  from those statements' filters, with the table's size and writes. Unverified: the task agent doesn't
  read PostgreSQL plans yet.
- **Lock waits, SQL Server** (`perf_lock_waits`, daily performance, 0.5.6): how much of the last
  24 hours' Query Store wait time was lock waits, with the severity decided by the query, and the
  five queries that waited longest. Before 0.5.10 a sweep that gave this finding was refused (its
  unit, seconds, was not in the answer's units), and nothing from that sweep was kept.
  From 0.11.0 each of the five has a cause and a fix: the share of its time spent waiting (its
  average less its CPU) and its reads name the pattern (one hot row many writers update, writers
  that wait, readers blocked by writers). A statement that is part of a repeating deadlock points
  at that deadlock's fix. One that waited 10 minutes or more in a day, at least 90% of its time,
  counts once a day (`lock_wait_heavy`); two such days in 7 open "Lock waits repeat"
  (`lock_wait_repeat`, ticket offered), and the scheduled sweep asks the code agent for a fix pull
  request (`kind: lock_wait`) when the query's note is a day to a week old. A lock-wait ask waits
  while a deadlock or regression of the same database and repository is due, and a deadlock ask
  carries the lock-wait rows of its statements as evidence.
  From 0.11.1 a sweep with no heavy query reports `lock_wait_heavy` 0, so "Lock waits repeat"
  closes once the waits stop; statement verbs are read in any case (ORM statements), and the
  statement is read past a long parameter list. Only a deadlock whose note is under 7 days old
  covers a statement, and only an ask due within the week holds a lock-wait ask back.
- **Slow statements, PostgreSQL and MySQL** (`slow_sql`, daily performance, 0.13.0): statements
  whose mean is 1 s or more over 50 calls, or that take 10% or more of the database's statement time
  at 200 ms or more, from `pg_stat_statements` or the MySQL digest table (MySQL: seen in the last
  day). Each gets a cause read from its counters (PostgreSQL: reads from disk, spills to disk, many
  rows; MySQL: no index, a poor index, temporary tables on disk, sort merges, lock time, far more
  rows read than returned), the `statement_calls` metric and a note. A slow statement that ran
  again between two sweeps opens "Slow statement still running" (ticket offered), and the
  scheduled sweep asks the code agent for a fix pull request (`kind: slow_sql`, one statement per
  ask) while its finding is open, after any due deadlock or regression ask. That needs a platform
  that tells the run which findings are open; on an older one no slow-statement ask is made. The ask
  carries the date the counters start, so the code agent first checks whether a change since then
  already fixed it. The finding does not show as in review while that pull request waits: the
  pull request is in the statement's note.
- **Duplicate and unused indexes, every engine** (`index_duplicate`, `index_unused`): an index
  backing a primary key or unique constraint, or one a foreign key references, is never one to drop,
  and each duplicate names the index to keep. Unused leaves out unique indexes and indexes on a
  foreign key's columns. They replace v0.1's `hygiene_duplicate_index`, `hygiene_unused_index` and
  `hygiene_missing_index`: the first hygiene report after the upgrade shows those cleared and the
  new ones as new, once.
- **Connections, every engine** (`hygiene_connections`, daily hygiene, 0.9.0): how full the
  connection limit is at sweep time, worked out by the query: PostgreSQL client connections against
  `max_connections` less the kept slots, MySQL `Threads_connected` against `max_connections`, SQL
  Server user sessions against `user connections` (once per server; nothing to judge when no limit
  is set). Warning at 80%, critical at 95%.
- **Usual-range readings:** connections per database every twelve hours (every engine), and each SQL
  Server database's CPU and query waits over the last 24 hours (Query Store). They are levels, not
  running totals, so a missed sweep doesn't look like a spike. Since 0.19.0 a reading far above the
  database's usual range opens a finding.
- **Tickets:** a critical hygiene finding, a repeating deadlock and a regressed query offer a
  ticket on the task agent's page ("needs a ticket"), one per episode; a second click comments on it.

## v0.4
- **Preflight:** the database is reachable, and its login can only read. A database whose login can
  write is skipped.
- **Daily hygiene sweep:** per-engine checks in `skills/hygiene-*`, one catalogue per engine.
  On SQL Server, besides indexes, statistics, Query Store, long transactions (counted only in the
  database they touch) and file space per database, it checks each server once:
  - **log space** and **failed Agent jobs**;
  - **tempdb** files near their cap, and a **version store** that holds half of tempdb (one long
    snapshot transaction keeps it from being cleaned);
  - **disks** under 15% free (critical under 5%), every volume that holds a database file, from
    SQL Server itself, so it works without an AWS account. On RDS, it also says whether storage autoscaling will grow the volume;
  - **memory pressure:** queries waiting for memory for 10% of the wait time, a query waiting
    now, or SQL Server told physical memory is low;
  - **edition facts** on Enterprise: CPUs and memory against Standard's limits for the server's
    version, Resource Governor, and each database's Enterprise features, marked where Standard
    allows them. These are facts for a review, not a
    recommendation; the saving is the platform's to work out.
- **Deadlocks sweep, every twelve hours** (`skills/deadlocks`):
  - reads each engine's deadlock counter and how long blocked sessions have waited. When the
    counter has not moved since the last sweep, the run stops there: a few turns;
  - when it moved, reads the deadlocks themselves (SQL Server `system_health`; PostgreSQL and
    MySQL from their logs on RDS, Cloud SQL or the account's log store) and groups them by
    pattern;
  - SQL Server's counter is the whole server's, so it only decides whether to look. The task agent reads
    only the deadlocks that involve each database (a session in it, or a lock on its rows), so a
    deadlock on one database of a server isn't charged to the others. `system_health` keeps a few
    files of events, so on a busy server a database's count is a floor;
  - hands a pattern to the code agent, which finds the code in the database's repository and opens
    one fix pull request for a person to review; without `repos`, the app's error line and traces
    name the service. The note says what deadlocks, where in the code, and how to fix it.
- **The platform decides what repeats:** the task agent reports numbers; rules open a finding when a
  pattern deadlocks twice in 7 days (critical at twice a day), when the counter moves twice in 7
  days and the statements can't be read (PostgreSQL and MySQL; on SQL Server, where
  `system_health` runs by default, a run that can't read it is `partial` and says why), and when
  a sweep finds a session blocked for 30s or more twice in 7 days. Live blocking alerts are the product's alert path, not the task agent's.
- **Performance sweep, daily.** SQL Server (`skills/performance-sqlserver`, from Query Store and
  `sys.dm_os_wait_stats`):
  - **waits** per server: the wait types with at least 1% of the server's wait time, as a
    counter per wait type, for the dashboard. No "waits above usual" finding for the
    server yet (`waits_high` is for one database, from `db_wait_ms`): a counter's day
    is "since the last read", so a missed sweep would double a day and look like a spike. That
    needs the platform to scale a counter's amount by the time between reads;
  - **top queries**: the ten that took the most time in the last 24 hours, as one info finding per
    database, with each query's hash. From 0.10.1 the top statements (all engines), the lock-wait
    queries and the Performance Insights statements are a table, with the numbers written by the
    query itself in readable units (`18.6 h`, `5.7 s`, `33,231,656`) and each statement cut to
    about 120 characters;
  - **critical queries**: time, CPU, reads and executions of the hashes in `critical_queries`,
    every day; "Critical query slower than usual" against its own 4 weeks, once 7 days have a
    sweep;
  - **regressions**: a query averaging twice its week before, and costing 10 s a day more, opens
    "Query regressed". The note
    says whether the plan changed, what else changed (statistics, SQL Server's own advice),
    whether forcing an earlier plan of the same query looks safe (the command is written for a
    person, never run),
    and where the code is. At most one new note per database and three per run, so a first run on
    a busy server stays in budget; the rest follow on later days;
  - PostgreSQL and MySQL (`skills/performance-postgres`, `skills/performance-mysql`, 0.9.0): the
    ten statements that took the most time since their statistics start (`pg_stat_statements`;
    `performance_schema` statement digests), as one info finding per database. The text is the
    engine's normalized form, with no values. No regression finding yet: it needs the platform to
    turn a counter's growth into a rate between sweeps.
- **RDS and Aurora** (`skills/cloud-rds`, 0.10.0), for databases with an entry in `resources`,
  read through the instance's AWS account with `account` named on every call:
  - **hygiene:** the entry itself (`resource`: the instance exists, the account can be read, the
    engine matches), what isn't sent (`rds_sources`: Performance Insights off, the log not exported),
    the RDS events of the last 24 hours (`rds_events`; a failover, failure or low-storage event is a
    warning), and a read replica's lag in the last hour (`rds_replica_lag`, warning at 60 s);
  - **performance:** `rds_load`, 24 hours of CPU, free memory, connections and read and write
    latency as CloudWatch computes them, and the ten statements with the most load from
    Performance Insights, by tokenized statement only (never `db.sql`, which holds values);
  - **deadlocks:** the logs from the entry's account and region, and in a new pattern's note the CPU,
    connections and load at the time.
- **Cloud SQL** (`skills/cloud-sql`, 0.12.0), for databases with a `gcp:` entry in `resources`,
  read through the instance's GCP account with `account` and `--project` named on every call:
  - **hygiene:** the entry itself (`resource`: the instance exists, the account can be read, the
    engine matches), failovers, HA auto restarts and failed backups since 26 hours back
    (`cloudsql_incidents`, warning, ticket offered), scheduled maintenance (`cloudsql_maintenance`,
    info), and automated backups, point-in-time recovery or storage auto-resize turned off on a
    primary (`cloudsql_recovery`, info; replicas are not judged; SQL Server's point-in-time
    recovery from 0.12.1);
  - **unreachable:** a database that fails preflight gets its instance's state in the finding when
    it isn't `RUNNABLE` (a stopped instance, for one);
  - **deadlocks:** the instance's Cloud SQL logs from the entry's account, matched on
    `<project>:<instance>`;
  - **not yet:** CPU, memory and disk numbers, and Query Insights statements.
- **When a query got slow, and what changed around then** (0.14.0, SQL Server regressions): the
  note behind a "Query regressed" finding starts with when the query got slow, from Query Store
  in 6-hour buckets over the last 8 days against the 7 days before. When that time is placed, it
  lists what changed around then (from 24 hours before to 6 hours after):
  - the tables and procedure created or altered (creating or dropping an index alters its
    table); `sys.objects` keeps only the last change, so a later one hides it, and the note says
    so;
  - the RDS instance's events, or the Cloud SQL instance's operations, with a `resources` entry;
  - deploys of the apps connected to the database now, from their sessions' host names (a
    Kubernetes pod name gives its workload) and Nudgebee's Kubernetes change events in the run's
    own account.

  These are leads, "around then", never "the cause": the fix still comes from the plans,
  statistics and indexes. The code agent's ask carries them, and its pull request may name a
  commit from the week before as a candidate; it never reverts a commit for its timing alone.
  A time that can't be placed yet (slow only in the last 6 hours) is tried again on the next
  sweep. What the note needs again later is kept in the plan, under `regressions`.
- **Serious errors, SQL Server** (`sql_errors`, daily hygiene, once per server, 0.14.0): from
  SQL Server's own `system_health` session, any host: I/O corruption (823, 824), a scheduler that
  stopped yielding, memory errors (701, 802, 8645, 8651, 17803), and other errors of severity 21
  or more, in the last 24 hours, counted by the query. `system_health` keeps a few files: on a busy
  server that can be under a day, and the evidence says since when.
- **Error log, RDS** (`rds_error_log`, daily hygiene, 0.14.0): when the engine's log is exported to
  CloudWatch Logs, one Logs Insights query a day that matches and counts each class of error (SQL Server: I/O taking over 15 s,
  reads that succeeded on retry, log or file full; PostgreSQL: PANIC and crashes, disk full,
  wraparound, out of memory, checkpoints too frequent, connection slots; MySQL: crashes, page
  corruption, long semaphore waits, out of memory, too many connections). CloudWatch matches and
  counts; only the matching line is quoted, with addresses and host names masked (and PostgreSQL's user@database). A log that
  isn't exported is not downloaded: `rds_sources` says to export it. The patterns are the
  engines' documented message texts and were not matched against real error lines.
- **OS numbers, RDS** (0.14.0): with Enhanced Monitoring on, `rds_load` gets one more line, from
  one Logs Insights query on `RDSOSMetrics`: on Linux engines the highest hourly CPU steal and I/O
  wait, the most swapped out and the least free memory; on SQL Server the least available memory,
  the most committed memory against its limit, and SQL Server's memory. Facts only, no finding.
  Enhanced Monitoring off is now an item of `rds_sources`.
- **Report channel:** a sweep posts only new, worse and cleared findings. Nothing changed, no post.
- **Database health dashboard** (`dashboards/database_health.yaml`): open and critical findings,
  objects to fix, checks not run, findings per day; deadlocks this week, per day by database and
  by pattern, and blocked seconds by database; SQL Server wait time by wait type, critical
  queries' average time, and regressed queries per day.

v0.1's ledger issue and weekly report are gone: the task agent's page and the report channel replace them.

Baselines (critical queries, connections, CPU and waits) only ever warn: a platform rule of that kind has no critical level.
Query Store must be collecting: a full (read-only) store is reported as not checked, not as an
idle day.

**Later:** plans for PostgreSQL and MySQL index advice, and regressions on PostgreSQL and MySQL.

## Setup
- **One SQL integration per database,** named after it. On RDS and Cloud SQL, use the instance
  identifier: the deadlocks sweep finds the instance's logs by that name.
- **A read-only login on each database:**
  - SQL Server: `VIEW SERVER STATE`, `VIEW DATABASE STATE`, and `SQLAgentReaderRole` in msdb for the
    jobs check.
  - PostgreSQL: `pg_monitor`.
  - MySQL: `SELECT`, `PROCESS`.
- **Deadlock statements need the database's logs** (PostgreSQL and MySQL):
  - RDS: log export to CloudWatch on (`postgresql`, or `error` for MySQL), read through the AWS
    account;
  - Cloud SQL: Cloud Logging, read through the GCP account (`roles/logging.viewer`);
  - MySQL anywhere: `innodb_print_all_deadlocks = ON`.

  Without logs the task agent still counts deadlocks and says the statements are unavailable.
- **Databases on RDS or Aurora** (optional): set `resources`
  (`orders-db=aws:prod-aws:us-east-1:orders-db`, `cluster/<id>` for Aurora) and add that AWS
  account to the install, with cross-account access on for the tenant. The account gets the task
  agent's role and its three sweeps like any install account; a run that starts there finds its own
  account named in `resources`, sees that it can't reach the databases, and stops at once with
  nothing written (a few turns a day). The account's Nudgebee role needs read access to RDS,
  CloudWatch, CloudWatch Logs (Logs Insights included) and Performance Insights (`ReadOnlyAccess`
  covers them). For `rds_error_log`, export the engine's log to CloudWatch Logs (`error` for SQL
  Server and MySQL, `postgresql` for PostgreSQL); for the OS line, turn on Enhanced Monitoring
  (60 s is enough). Logs Insights bills by the data it reads: these queries read one day of one
  instance's log and OS stream.
- **Databases on Cloud SQL** (optional): set `resources`
  (`billing=gcp:prod-gcp:acme-prod:billing-mysql`: the Nudgebee GCP account's name as Nudgebee shows
  it, the project id, the instance id) and add that GCP account to the install, with cross-account
  access on for the tenant. An account name holding `:` or `,` can't be used in an entry: rename
  the account. As with RDS, the account gets the task agent's three sweeps, and a run that starts
  there stops at once with nothing written. Its service account needs `roles/cloudsql.viewer` and
  `roles/logging.viewer`.
- **Query Store on** for each SQL Server database the performance sweep should read
  (`ALTER DATABASE ... SET QUERY_STORE = ON`); the hygiene sweep flags those where it's off.
- **Install settings:** `databases` as `name:engine:database` entries; `repos` (`name=owner/repo`
  per database, or `owner/repo` for all, comma separated) for the code agent's fix pull requests;
  `report_channel` for the change posts; `critical_queries`
  (`name:0xHASH`, from the Top queries finding) for the queries to follow day by day.
- **Several databases on one SQL Server:** add the same server label to each entry
  (`orders:mssql:orders:prod-sql-1`, on RDS the instance identifier), so the server checks and the
  waits run once per server. Without it the task agent says which entries share a server, and each
  entry reports the server's checks again.
- **At install, pick one integration for each engine you use,** even when there are several.
  That choice gives the task agent read access to that engine's integrations. An engine left without a
  pick has every database report `unreachable`. Pick the GitHub integration that can write to
  `repos`: the code agent opens its pull requests there.
