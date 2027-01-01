---
name: write-up
description: The plan's shape, how each gap becomes a finding, which findings stay open or close, and chat create and remove. Use on every run.
---
# Findings, plan, create and remove

## The plan
```json
{"v": 2,
 "open": [{"t": "<namespace>/<workload>", "c": "unwatched:<metric>", "ti": "<title>", "at": "YYYY-MM-DD",
           "k": "<gap key>", "wf": "<workflow id>", "ex": "<execution id>",
           "rule": {"alert": "...", "expr": "...", "for": "5m", "sev": "warning", "step": 60,
                    "ns": "<namespace>", "m": "<metric>", "w": "<workload>", "on": "<its `on`>",
                    "wf": "<measure_rule workflow id>", "ex": "<its execution id>"}}],
 "closed": [{"t": "...", "c": "...", "o": "not_needed|watched|gone", "hi": 0, "at": "YYYY-MM-DD"}],
 "created": [{"t": "...", "c": "...", "alert": "...", "rule_id": "...", "at": "YYYY-MM-DD", "sweeps": 0}]}
```
`rule` only when `measure_rule` said `usable`; its `on` is the day it was measured, from the same
answer. `hi` is the gap's `highest` when it was closed. Caps: `open` 10, `closed` 60, `created` 10; oldest out first. The platform keeps at most 16 KB and keeps
the old plan when a new one is larger, so stay under 12 KB: drop the oldest `closed` first. A target
and check, once written, never change. A plan with another `v` is an older version's: start empty.

## Findings, one per open entry, every daily check
At most 10. When there are more, keep: with a usable rule, then `new`, `bursts`, `standing`,
`skips_namespace`, `no_app_metrics`; say in the summary how many were left out.
- **Unwatched**: `title` e.g. `No alert rule uses payments-api's dropped messages`, `severity` `warning`,
  `next` `review`. With a usable rule: `detail_from` = `measure_rule`'s sentence (key `proof`),
  `fix` = `In chat: create <target> <check>`, `fix_code` = the rule as a PrometheusRule entry.
  Without: `detail_from` = `find_gaps`' sentence, `fix` = what to look at first.
- **Standing**: `title` e.g. `payments-api drops messages every day and no alert rule uses it`,
  `severity` `warning`, `next` `ticket`, `detail_from` = `find_gaps`' sentence, `fix` = `Fix the
  cause, or mark this Not needed if it is expected. An alert would fire all the time.` No `fix_code`.
- **Skips the namespace**: `title` e.g. `<alert> does not cover <namespace>`, `severity` `warning`,
  `next` `review`, `detail_from` = `find_gaps`' sentence, `fix` = where the rule is kept (object and
  namespace) and that a person changes it there, `fix_code` = its expression with the namespace added.
- **No metrics received**: `title` `Nudgebee receives no application metrics from <namespace>`, `severity`
  `info`, `next` `ticket`, `detail_from` = `find_gaps`' sentence (key `no_app_metrics`), `fix` = send its
  workloads' metrics to the Nudgebee agent over OTLP, or connect the store that has them.
- **Created** (`created`, for 4 daily checks): `check` `created:<alert>`, `severity` `info`, `state`
  `planned`, `title` `Created: <alert>`, `detail` = `Rule <alert> was created on <at> (rule id
  <rule_id>). In chat: remove <alert>`.

`detail_from` is `{"workflow_id": ..., "execution_id": ..., "key": ..., "key_field": "key", "field":
"sentence"}`: for `find_gaps` this run's execution and the gap's `key`, for `measure_rule` its execution
and `proof`. Also write a one-line `detail` without numbers, for when the copy fails. `value` = the gap's
`total` copied exactly, `unit` `failures`; none for no metrics. `evidence` = the rules read (object kinds and
count), the rule quoted, and each rule body tried with its verdict.

## Keeping findings up to date
For each `open` entry, from this run's `find_gaps`, the first line that fits:
- an alert rule uses it now: to `closed` (`watched`) and `checked`;
- still listed, by its `k` or with its metric in `same_as` on the same workload: keep it, with this
  run's `ex` (and that entry's key as `k`); keep its `rule` unless the coverage skill's
  step 4 measured it again and it no longer holds;
- its `k` is in `cut`, or its metric in `names_not_read`: it still fails, there was no room to list it.
  Keep it as it is, with its old `ex`;
- `no_app_metrics`: true again: keep it. In `find_gaps`' `checked` rows: to `closed` (`gone`), those
  rows close it;
- in none of these, and its namespace's `status` is `ok`: to `closed` (`gone`) and `checked`. It opens
  again if it comes back;
- any other `status`: keep it, also when `gaps` is empty: nothing was judged. `find_gaps`' `skipped`
  row says why.

## Chat: create
"create <target> <check>" (or the title of an open finding):
1. Find the entry in `open` with its `rule` (the plan in the run message). A finding made by a run by
   hand is not in the plan: take the rule from its `fix_code` and evidence, and say you did. No measured
   rule: say a rule is created only after `measure_rule` found it usable, and stop.
2. Run `create_rule` with that rule (`alert`, `expr`, `for`, `severity`, `step`, `namespace`, `metric`,
   `workload`), a one-line `summary`, a `description` (what it means and what to check first), and
   `finding_target` / `finding_check` = the entry's `t` / `c`. It asks a person first, then measures the
   rule again and creates exactly the body it measured, only if it is still usable.
3. Answer: it is waiting for approval (with the rule in full: alert, expr, for, severity, the default
   Alertmanager route it pages through), or, once it ran, `result` `created` with `rule_id`. A run that
   failed with "not created: no longer usable" created nothing: say why.
The next daily check finds the run with `workflow_executions` (create_rule, since the last check),
moves the entry from `open` to `created` with its `rule_id`, and lists the created finding.

## Chat: remove
"remove <alert>": find the `rule_id` in `created`, or in the `create_rule` runs from
`workflow_executions` (only rules this task agent created). Run `remove_rule` with it and the
`alert` name; it asks a person first. Not found: say which rules this task agent created,
and that a rule it did not create is removed from Alert Manager.

## A person says no
"don't propose <finding>" or a dismissed finding: move the entry to `closed` (`not_needed`)
with its `hi`. It comes back only as the coverage skill says.
