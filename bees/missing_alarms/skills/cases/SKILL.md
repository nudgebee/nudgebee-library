---
name: cases
description: The daily from_incidents sweep and a chat run for one incident - from the alerts actually received, pick failures where only symptoms alerted, find the cause-side signal, check no alarm already covers it, write candidate rules and measure them with prove_rule. Use for every case.
---
# From a failure to a measured rule

Everything starts from alerts the cluster actually sent (events Nudgebee received). Never start
from the metrics that exist, or from rules that could be written: a case is a failure that already
happened and was alerted late.

## 1. List the alerts received
One `aggregate_events` call: the last 7 days, `finding_type` issue, grouped by `aggregation_key`,
`subject_namespace` and `subject_owner` (each row has a count, `first_seen` and `last_seen`). The 7
days are there to tell chronic groups apart; a **new** group is one with `last_seen` in the last 24
hours. No new group and an empty `queue`: the day was quiet; answer `verdict: none` now (only the
open proposals' re-proof still runs, from the write-up skill).

A **symptom** alert is about the service that suffered: crash loop, restarts, OOM kill of the
service's own pods, error rate, latency, failed probes, replicas not available, rollout stuck,
job failed. A **cause-side** alert is about something the service depends on (a database, a queue,
another workload, a node, a volume, a certificate) or about a change (a scale, a deploy, a config
change). An event Nudgebee grouped as a duplicate or suppressed still counts as alerted.

## 2. Pick the cases
A case is **one failure with a start**, where every alert received around it is a symptom and none is
on the cause. Shortlist symptom groups (at most 10 a run; the plan's `queue` first, then new groups; skip
events in the plan's `decided`), and leave out:
- **chronic groups**: firing all week (`first_seen` 6 days or more back and `last_seen` within the
  last day). They need tuning or a fix, not a new alarm;
- **gone or one-off workloads**: a namespace or workload that no longer exists (`kubectl_execute`),
  test and scenario namespaces whose workloads lived under a day;
- groups whose alert is itself cause-side.
Rank the rest by priority, then by fewest events (a real failure, not a flapping alert).

For each shortlisted group, take its **first** event of the failure and read it with
`get_event_by_id` (its investigation, insights and evidence). Then read what else was received
around it: `get_event_incident_assembly` when it answers; when it is refused or empty, one
`list_events` on the same namespace from 6 hours before to 1 hour after that event, every
`nb_status`. From these, decide:
- the **failing workload** (`subject_owner` of the symptom alert) and the **alert you started
  from**: its event id and its `starts_at` (RFC 3339, copied from the tool). You never decide the
  detection time: `prove_rule` looks it up from these (the earliest alert on that workload in the
  24 hours up to that one) and says which alert it took;
- the **cause resource** (`<namespace>/<workload>` or the dependency's name), with the sentence of
  the investigation that names it. A cause on the same workload (its own memory, its own disk) is
  allowed; a cause in another account is out (decide `out_of_scope`);
- **alerted already**: an event received in that window on the cause resource (namespace and name)
  or of the cause's failure mode means an alarm existed: decide `alarm_existed`, name it;
- no cause named, or two causes equally likely: decide `unclear` and move on.
Cases you read but did not take to proof go to `queue` (oldest first, at most 20); the first one
goes on to step 3. One case a run.

## 3. The cause-side signal
Find a metric that shows the cause's **failure mode** (the dependency at zero replicas, connections
in use against the limit, queue depth, disk free, certificate expiry), not a symptom:
- `metrics_series_match` / `metrics_labels_list` with the cause's namespace and workload labels;
- `prometheus_execute` or `analyze_metric_series` to see the metric step before the failure's first
  alert;
- at most 4 signals.

**Missing signal.** When no metric shows the failure mode under the cause's labels, search for an
exporter of that technology anywhere on the account first: `metrics_list` with its prefix (`pg_`,
`mysql_`, `redis_`, `mongodb_`, `kafka_`, `rabbitmq_`, `elasticsearch_`, `nginx_`, `haproxy_`,
`memcached_`, `jvm_` …). An exporter found under other labels is the signal (match its labels to
the cause). None found: decide `missing_signal`; the finding names the exporter to install and the
metric it would give (write-up skill). Never propose a rule on a metric that does not exist.

**No useful lead.** When the cause and the first symptom alert are within two minutes of each
other (from the metric's step time and the failure's first alert), no rule on the cause would have warned
earlier: decide `no_useful_lead`, and name the change event that started it when there is one.

## 4. Did an alarm already exist?
Before writing a rule, all three, on the signal's metric names and the cause resource:
- the cluster's rules that use the metric names (agent prompt, "Reading the cluster's rules");
- `get_event_rules` with the cause's namespace;
- `list_events` on the cause resource, matched on **namespace and name** (the same name runs in many
  namespaces), from 6 hours before to 1 hour after the failure's first alert, with `nb_status` OPEN, RESOLVED,
  SUPPRESSED and DUPLICATE, leaving out the symptom alerts of the case.
An alert rule on the metric that is about this failure mode, or an event of this failure mode on
the cause resource in that window: decide `alarm_existed` and name the rule or event. A recording
rule alone is not an alarm. Neither rule kind readable: the cluster is out of this version (agent
prompt).

## 5. The rule body
- `alert`: PascalCase, what fails, e.g. `PaymentsApiDownWhileUsed`; not a name `get_event_rules`
  shows on the account (`create_rule` refuses a name that exists).
- `expr`: the rule that ships, fleet-wide where it makes sense (no pinning to the case's pod or
  namespace unless the failure mode is that workload's), labels in its answer that name the
  workload (`namespace`, and the workload label). Measured unchanged: never measure one expression
  and propose another.
- `for`: a whole number of steps, at least 2 steps (`step` 60 → `for` 2m or more).
- `severity`: `warning`; `critical` only when the failure stops the service serving.
- `case_series`: the labels that pick the case's series in the rule's answer, as a JSON object,
  e.g. `{"namespace": "shop"}`.
- At most 3 bodies (a longer `for`, a tighter threshold), each measured.

## 6. Measure
Run `prove_rule` for each body with `alert`, `expr`, `for`, `severity`, `step`, `case_series` and
`case_event_id` (the event id of the alert you started from; the workload and time are read from it),
in the same turn. Its `detection_time` and `detection_from` say which
alert it measured the lead against. Its `verdict`:
- `proven`: the proposal (write-up skill). Of several, the one with the fewest other firings, then
  the longest lead.
- `not_proven` (fires too often, did not fire before the failure, no useful lead): try the next body;
  none left → decide `not_proven` and say why with its reason.
- `too_large`, `query_refused`, or a run that failed with `too_coarse:` (fix `for`, measure again
  once): decide `not_checked`; the case goes back to `queue` once (`retry: 1`), then to `decided`.
- a run that failed because the event was not found, or with `no_alert:`: the id is not a received
  alert of this account. Take the id again from the tool that listed it; still refused: decide
  `not_checked`, no proposal.
- `too_old`: the failure is older than the 14 days measured; decide `not_checked`, no retry.
Every body tried goes in the finding's evidence with its verdict.

## 7. Record the decision
Each case read gets one entry in `decided` (write-up skill) with its outcome: `proposed`,
`missing_signal`, `no_useful_lead`, `alarm_existed`, `not_proven`, `unclear`, `out_of_scope`,
`not_checked`. In `checked`, the affected workload's target (`<namespace>/<workload>`, the
same target a proposal would have) with check `missing_alarm:<signal>` for `alarm_existed`,
`no_useful_lead` and `not_proven`, so the page shows it was looked at.
