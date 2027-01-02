---
name: coverage
description: The daily check - run find_gaps for each chosen namespace, match the failures it lists with the cluster's alert rules, decide which are gaps, and measure an alert rule for the clearest ones with measure_rule. Use for every check.
---
# From a reported failure to a gap

## 1. List the failures
Run `find_gaps` for every chosen namespace, all in the same turn. Under `decide.data`:
- `history_days`: how many days there are to judge from; say it in the summary when under 14;
- `gaps`: each `metric` and `workload`, `days` (oldest first), `total`, `highest`, `shape`, the
  `alerts` received on the workload, `same_as` (the same failure under other names) and its `key`;
- `no_app_metrics`: true when Nudgebee receives no application metric from the namespace. Its
  workloads may still send them to a store Nudgebee does not read: never say they report none;
- `status` other than `ok` (`query_refused`, `too_early`, `no_history`): the namespace's failures were
  not judged. Never say it has no gaps; its open `unwatched`, `standing` and `skips_namespace` findings
  stay as they are;
- `cut` (keys) and `names_not_read` (metrics): failures there was no room to list or to read. They are
  still failures: never close an open finding because of them;
- `not_listed`: how many those are, as a sentence. When it is not empty, copy it word for word into the
  summary, for every namespace that has one;
- `checked` and `skipped`: rows to copy as they are into the answer's fields of the same name.
Never look for more failures yourself.

## 2. Match them with the alert rules
In one go for all namespaces, read the rules that use any `metric` or `same_as` name, or the metric of
an `open` entry in the plan (agent prompt, "Reading the cluster's rules": both rule kinds and every
rule ConfigMap, recording rules, patterns).
Then each entry is one of:
- **watched**: an alert rule uses it and matches this namespace. No namespace matcher in the rule
  means it matches all. Several copies of a rule count as one: one matching copy is enough;
- **skips the namespace**: alert rules use it, and every copy has a namespace matcher that leaves
  this namespace out;
- **unwatched**: no alert rule uses it.
Quote the rule's object, name and namespace matcher for the first two. Rules that could not be read:
`verdict: partial`, and call nothing unwatched.

## 3. Decide
- `watched`: not a gap. In `checked`, with the rule in the summary or evidence.
- `skips the namespace`: a gap, check `skips_namespace:<alert>`.
- `unwatched` and `standing`: a gap, check `standing:<metric>`. It happens every day, so an alert on
  it would fire all the time: never write a rule for it.
- `unwatched`, `new` or `bursts`: a gap, check `unwatched:<metric>`.
- `no_app_metrics`: a gap, target `<namespace>`, check `no_app_metrics`.
Leave an entry out only when it is not a failure someone would act on, by what the metric's name and
labels say: failures of the caller's own making (bad login, invalid request), or a record of a
failure already listed. Put it in `checked` and give the reason in evidence. Never leave one out
because its numbers look small, or because the workload had other alerts: say those in the finding.
Two entries that are one failure seen from two sides (dropped by one workload, rejected at the
broker) are one finding on the workload that causes it, naming the other.

A gap in the plan's `closed`:
- `not_needed`: a person said no, so it stays closed, unless its last day in `days` is over 3 times `hi`;
- `gone` or `watched`: it holds nothing back. When it is a gap today, whatever its size, take it out of
  `closed` and open it.

## 4. Measure rules
**First, the rules the plan keeps.** A `rule` was measured on the days before its `on`, and the failure may have
changed since. Take the `open` entries that stay open and have a `rule` whose `on` is missing or 3 or more days
ago: at most 3 a run, those without `on` first, then the oldest `on`; between equals, the oldest `at`. Run
`measure_rule` once for each, with the rule exactly as the plan has it, without `step` (an older plan may
hold one: leave it out of the plan too):
- `usable`: it stays, with this run's ids and `on`;
- `never_fired`, `missed_worst_day`, `too_noisy`, `no_failure`: it no longer holds. Take `rule` out of the entry and say
  so in evidence, with the verdict. The gap stays open and is now one without a measured rule;
- any other verdict, or a run that failed: nothing was learnt. Keep the rule as it is, with its old `on`.

**Then new rules.** For at most 2 `unwatched` gaps a run that have no measured rule yet, `new` first, then the
highest `total`:
- `expr`: `sum by (namespace, <workload label>) (increase(<metric>{namespace="<ns>"}[<window>])) > <n>`,
  with the label `find_gaps` named in `label`, and a window of 15m to 1h.
- `n`: look at the counter once with `prometheus_execute` (the same `increase` over the day it rose
  most and over an ordinary day) and take a value ordinary days stay under.
- `for`: 2m or more, in whole minutes. `severity`: `warning`.
- `alert`: PascalCase, what fails, e.g. `PaymentsQueueDropping`; not a name `get_event_rules` shows.
Run `measure_rule` with it and the gap's `namespace`, `metric` and `workload`, and no `step`: the default is
what created rules are evaluated at:
- `usable`: the finding offers this rule;
- `too_noisy`: raise `n` or `for`. A reason that says it fires while nothing fails or stays on too long
  usually means `expr` reads the counter's value: compare its `increase` over a window instead;
- `missed_worst_day` or `never_fired`: lower them. At most 3 bodies;
  none usable: the finding stays, without a rule, and says which were tried;
- `query_refused`, `too_large`, `too_early`, or a run that failed with `too_coarse:`: no rule this time.
