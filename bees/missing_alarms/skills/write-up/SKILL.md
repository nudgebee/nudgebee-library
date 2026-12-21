---
name: write-up
description: The plan's shape, how each outcome becomes a finding (proposal, suggested rule, missing signal, created rule), the weekly re-proof of open proposals, and chat create and remove. Use on every run.
---
# Findings, plan, create and remove

## The plan
```json
{"v": 1,
 "queue": [{"e": "<event id>", "t": "<detection time>", "retry": 0}],
 "decided": [{"e": "<event id>", "o": "proposed|missing_signal|no_useful_lead|alarm_existed|not_proven|unclear|out_of_scope|not_checked", "at": "YYYY-MM-DD"}],
 "open": [{"t": "<namespace>/<workload>", "c": "missing_alarm:<signal>", "ti": "<title>",
           "alert": "...", "expr": "...", "for": "2m", "sev": "warning", "step": 60,
           "ns": "<case namespace>", "series": "{\"namespace\": \"...\"}", "det": "<detection time>",
           "kind": "proven|suggested", "wf": "<prove_rule workflow id>", "ex": "<prove_rule execution id>",
           "at": "YYYY-MM-DD"}],
 "signals": [{"t": "<namespace>/<workload>", "c": "missing_signal:<technology>", "ti": "...", "d": "<detail>", "at": "YYYY-MM-DD"}],
 "created": [{"t": "...", "c": "...", "alert": "...", "rule_id": "...", "at": "YYYY-MM-DD", "sweeps": 0}],
 "declined": [{"t": "...", "c": "..."}],
 "metrics_seen": ["<metric name>"]}
```
Caps: `queue` 20, `decided` 200, `open` 10, `signals` 10, `created` 20, `declined` 50,
`metrics_seen` 200; oldest out first. `<signal>` is a short snake_case name of the failure mode,
e.g. `dependency_replicas_zero`; a target and check, once written, never change (a different one is
a different finding).

## Findings, one per open item, every sweep
- **Proposal** (`open`, `kind: proven`): `target` and `check` from the entry, `severity` `warning`,
  `title` e.g. `No alert when payments-api is at zero while checkout runs`,
  `detail_from` = `{"workflow_id": <wf>, "execution_id": <ex>, "key": "proof", "key_field": "key",
  "field": "sentence"}` (the platform copies `prove_rule`'s sentence in; write a one-line `detail`
  too, without numbers, for when the copy fails), `value` = the answer's `lead_minutes`, `unit`
  `minutes`, `next` `review`, `fix` = `In chat: create <target> <check>`, `fix_code` = the rule as a
  PrometheusRule entry (alert, expr, for, labels.severity), `evidence` = each body tried with its
  verdict and the case's event id and detection time.
- **Suggested, not proven** (`kind: suggested`): the same, `severity` `info`, the title starts
  `Suggested:`, no `value`.
- **Missing signal** (`signals`): `severity` `info`, `title` e.g. `orders-db has no Postgres metrics`,
  `detail` = what failed, which metric would have shown it (e.g. `pg_stat_activity_count` against
  `pg_settings_max_connections` from postgres_exporter), and that none was found under the
  workload's labels or by the exporter's prefix. `fix` = the exporter to install. No `value`.
- **Created** (`created`, for 4 sweeps after creation): `severity` `info`, `state` `planned`,
  `title` `Created: <alert>`, `detail` = `Rule <alert> was created on <at> (rule id <rule_id>). In
  chat: remove <alert>`.
A finding's wording says what this one failure shows: "would have fired 5.9 min before this
failure", never "prevents outages". Other firings are listed with time and length for a person to
judge; never call them false alarms.

## Weekly re-proof (from_incidents sweep)
Re-prove at most 3 `open` entries, oldest `at` first, with `prove_rule` and the entry's own body,
case and detection time:
- still `proven` (or `not_proven` with "no failure to measure it against" for a suggested one):
  keep it; new `wf`, `ex` and `at`;
- now fires too often, or did not fire before the failure: drop it from `open`, no finding (the page
  shows it closed), and say why in the summary;
- `query_refused` or `too_large`: keep the entry, put `{target, check, reason}` in `skipped`.
Entries not re-proved this week keep their `wf` and `ex`: the finding copies the earlier sentence.

## Chat: create
"create <target> <check>" (or the alert or title of an open proposal):
1. Find the entry in `open` (the plan in the run message). A proposal made by a run by hand is not
   in the plan: then take the body and case from that finding as the person gives it or as its
   `fix_code` and evidence show it (alert, expr, for, severity, case namespace, case series,
   detection time), and say you did. `kind: suggested`, or no body and detection time to be had:
   say a rule is created only from a proven proposal, and stop. `create_rule` measures the rule
   again before it creates anything, so a body that no longer holds is not created.
2. Run `create_rule` with the entry's `alert`, `expr`, `for`, `sev` as `severity`, `step`, `ns` as
   `case_namespace`, `series` as `case_series`, `det` as `detection_time`, a one-line `summary` and a
   `description` (what it means and what to check first), and `finding_target` / `finding_check`
   = the entry's `t` / `c`. It asks a person first, then measures the rule again and creates it only
   if it still holds.
3. Answer: it is waiting for approval (with the rule body in full: alert, expr, for, severity, the
   default Alertmanager route it pages through), or, once it ran, `result` `created` with `rule_id`,
   or `unchanged` with the new proof's reason.
The next sweep finds the run with `workflow_executions` (create_rule, since the last sweep), moves
the entry from `open` to `created` with its `rule_id`, and lists the created finding.

## Chat: remove
"remove <alert>": find the `rule_id` in `created`, or in the `create_rule` runs from
`workflow_executions`. Run `remove_rule` with it. Not found: say which rules this task agent created,
and that a rule it did not create is removed from Alert Manager.

## A person says no
"don't propose <finding>" or a dismissed finding: move the entry to `declined`; never propose that
target and check again.
