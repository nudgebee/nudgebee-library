---
name: write-up
description: The plan's shape, how each gap becomes a finding, which findings stay open or close, and chat create and remove. Use on every run.
---
# Findings, plan, create and remove

## The plan
```json
{"v": 2,
 "open": [{"t": "<namespace>/<workload>", "c": "<check>", "ti": "<title>", "tried": "YYYY-MM-DD",
           "rule": {"alert": "...", "expr": "...", "for": "5m", "sev": "warning", "step": 60,
                    "ns": "<namespace>", "m": "<metric>", "w": "<workload>", "on": "<day measured>",
                    "text": false}}],
 "created": [{"t": "...", "c": "...", "m": "<rule.m>", "alert": "...", "rule_id": "...", "loaded": "yes|no|not_known",
              "at": "YYYY-MM-DD", "sweeps": 0}]}
```
`t` and `c` are the gap's `target` and `check`. `rule` only when `measure_rule` said `usable`: its `plan_rule`,
and `text` true when `can_create_rule` was false. `tried` only when none of the rules measured for it was
usable: the day. A `created` entry without `loaded` is `not_known`; `m` is
the metric its rule uses. At most 10 `created`; oldest out first. The platform keeps at most 16 KB and keeps
the old plan when a new one is larger. A target and check, once written, never change. A plan with another
`v` is an older version's: start empty. A `closed` list in it is an older version's too: leave it out.

## Findings: every row of `findings`
Copy all the rows of every `find_gaps` answer first; only then work on the ones below. Before you answer,
count: as many findings as `about.findings` says, but for those the coverage skill lets you leave out.
Every finding has all of these fields, copied from its row (`value` and `unit` only when the row has them):
```json
{"target": "payments/payments-api", "check": "unwatched:payments_dropped_total", "severity": "warning", "next": "ticket",
 "title": "No alert rule covers payments-api's dropped messages", "value": 235, "unit": "failures",
 "detail": "<the row's detail>", "fix": "<the row's fix>",
 "detail_from": {"workflow_id": "<find_gaps' workflow_id>", "execution_id": "<find_gaps' execution_id>",
                 "key": "payments-api|payments_dropped_total", "key_field": "key", "field": "sentence"}}
```
- `detail_from` has all five keys, every time: the numbers of the finding come through it. The two ids are
  those of the `find_gaps` run the row is from; the rest is in the row.
- `title`: you may say the failure in plain words instead of the metric's name. It says no more than the
  row's own.
- `fix_with_rule` is not copied: it is for a row you have a usable rule for.
Then:
- **A row with a usable rule**: `fix` = the row's `fix_with_rule`; `fix_code` and `detail_from` = those of
  `measure_rule`'s `finding`, with the two ids of that `measure_rule` run. Never leave its `fix_code` out: it is
  the rule a person adds.
- A row that has a `fix_code` already has the rule measured before: copy it with its `fix`, `fix_code` and
  `evidence`.
- **A row whose measured rules were not usable**: `evidence` = each body tried, with its verdict.
- **Created** (`created` of the plan, for 4 daily checks), one more finding each: `check` `created:<alert>`,
  `severity` `info`, `state` `planned`, `title` `Created: <alert>`, `detail` = `Rule <alert> was created on
  <at> (rule id <rule_id>) and is loaded. In chat: remove <alert>`; with `loaded` `no`: `... and is not
  loaded yet`; with `not_known`: `...; whether it is loaded cannot be seen here`.
No other finding has a `fix_code`. Say in the summary how many failures are in `cut`.

## Keeping findings up to date
Which open findings stay is decided by `find_gaps`, never by you: each row of `earlier` is the answer
for the `open` entry with that `t` and `c`.
- `stays` false: take it out of `open`. Its row in `copy.checked`, if there is one, closes the finding.
- `stays` true, by `why`:
  - `gap`, `not_known` or `quiet`: it has its row in `findings`. Write the finding from that row. `gap`: keep
    its `rule` without measuring again, with `text` true when `can_create_rule` is false today, else false.
    `not_known`: whether an alert rule covers it can't be told now, so the title says no more;
  - `not_judged`: it could not be judged now. Keep the entry as it is and list no finding for it: its row in
    `copy.skipped` keeps the finding open as it was.
An entry with rows of several runs: the one that says it stays counts. An `open` entry with no row in any
`earlier`: its `find_gaps` run failed, or could not read it (`about.plan_entries_not_read`). Keep it as it is,
list no finding for it, and put its `t` and `c` in `skipped` with that as `reason`.
A finding with no `open` entry is a new one: it gets one. For each `created` row: `found` `no`: someone removed
the rule, so take it out of `created`; else write its `loaded` down. A created rule that is not
loaded is also a `not_loaded` finding like any other. Never suggest removing it for that reason alone.

## Chat: create
"create <target> <check>" (or the title of an open finding):
1. Find the entry in `open` with its `rule` (the plan in the run message). A finding made by a run by
   hand is not in the plan: take the rule from its `fix_code` and evidence, and say you did. No measured
   rule: say a rule is created only after `measure_rule` found it usable, and stop. `text` true: say why
   Nudgebee cannot create it here, give the rule to add by hand, and stop.
2. Run `create_rule` with that rule (`alert`, `expr`, `for`, `severity`, `step`, `namespace`, `metric`,
   `workload`), a one-line `summary`, a `description` (what it means and what to check first), and
   `finding_target` / `finding_check` = the entry's `t` / `c`. It asks a person first, then measures the
   rule again and creates exactly the body it measured, only if it is still usable.
3. Answer: you asked for approval to create it, not that it is waiting (with the rule in full: alert, expr,
   for, severity, the default Alertmanager route it pages through), or, once it ran, `result` `created` with
   `rule_id` and, from `loaded`, whether it can fire: `loaded`: it can; `not_loaded`: it was created and stays, and cannot
   fire until `loaded_reason` is changed; `not_known` or `not_found`: it was created, and whether it is
   loaded could not be seen. Still running when the tool answers: say so, and that the next daily check
   lists the result. Never say a rule watches anything before it is loaded. A run that failed
   with "not created: no longer usable" created nothing: say why.
The next daily check finds the run with `workflow_executions` (create_rule, since the last check),
moves the entry from `open` to `created` with its `rule_id` and `loaded` (`yes` for `loaded`, `no` for
`not_loaded`, else `not_known`), and lists the created finding.

## Chat: remove
"remove <alert>": find the `rule_id` in `created`, or in the `create_rule` runs from
`workflow_executions` (only rules this task agent created). Run `remove_rule` with it and the
`alert` name; it asks a person first. Not found: say which rules this task agent created,
and that a rule it did not create is removed from Alert Manager.

## A person says no
"don't propose <finding>": say that they mark it Not needed on the task agent's page, with a reason. A run from
chat cannot keep that for them.
