---
name: cases
description: The weekly from_incidents sweep and a chat run for one incident - pick failures where only symptoms alerted, find the cause-side signal, check no alarm already covers it, write candidate rules and measure them with prove_rule. Use for every case.
---
# From a failure to a measured rule

## 1. List the week's symptom alerts
One `aggregate_events` call: the last 7 days, `finding_type` issue, grouped by `aggregation_key`,
`subject_namespace` and `subject_owner`. No rows: the week was quiet; answer `verdict: none` now
(only the open proposals' re-proof still runs, from the write-up skill).

A **symptom** alert is about the service that suffered: crash loop, restarts, OOM kill of the
service's own pods, error rate, latency, failed probes, replicas not available, rollout stuck,
job failed. A **cause-side** alert is about something the service depends on (a database, a queue,
another workload, a node, a volume, a certificate) or about a change (a scale, a deploy, a config
change). An event Nudgebee grouped as a duplicate or suppressed still counts as alerted.

## 2. Pick the cases
A case is a failure where **every** alert of its incident or group is a symptom, and none is on the
cause. For the most frequent symptom groups (at most 10 a run, those already in the plan's `queue`
first, skipping events in the plan's `decided`), read the incident with
`get_event_incident_assembly` and the investigation with `get_event_by_id`. Decide from them:
- the **detection time**: the earliest `starts_at` among the symptom alerts of this failure on the
  affected workload, read with `list_events` over the 6 hours before the alert you started from
  (RFC 3339, copied from the tool, never estimated). A later alert of the same failure is not the
  detection time: it inflates the lead;
- the **cause resource** (`<namespace>/<workload>` or the dependency's name), with the sentence of
  the investigation that names it. A cause on the same workload (its own memory, its own disk) is
  allowed; a cause in another account is out (decide `out_of_scope`);
- no cause named, or two causes equally likely: decide `unclear` and move on.
Cases you read but did not take to proof go to `queue` (oldest first, at most 20); the first one
goes on to step 3. One case a run.

## 3. The cause-side signal
Find a metric that shows the cause's **failure mode** (the dependency at zero replicas, connections
in use against the limit, queue depth, disk free, certificate expiry), not a symptom:
- `metrics_series_match` / `metrics_labels_list` with the cause's namespace and workload labels;
- `prometheus_execute` or `analyze_metric_series` to see the metric step before the detection time;
- at most 4 signals.

**Missing signal.** When no metric shows the failure mode under the cause's labels, search for an
exporter of that technology anywhere on the account first: `metrics_list` with its prefix (`pg_`,
`mysql_`, `redis_`, `mongodb_`, `kafka_`, `rabbitmq_`, `elasticsearch_`, `nginx_`, `haproxy_`,
`memcached_`, `jvm_` …). An exporter found under other labels is the signal (match its labels to
the cause). None found: decide `missing_signal`; the finding names the exporter to install and the
metric it would give (write-up skill). Never propose a rule on a metric that does not exist.

**No useful lead.** When the cause and the first symptom alert are within two minutes of each
other (from the metric's step time and the detection time), no rule on the cause would have warned
earlier: decide `no_useful_lead`, and name the change event that started it when there is one.

## 4. Did an alarm already exist?
Before writing a rule, all three, on the signal's metric names and the cause resource:
- the cluster's rules that use the metric names (agent prompt, "Reading the cluster's rules");
- `get_event_rules` with the cause's namespace;
- `list_events` on the cause resource, matched on **namespace and name** (the same name runs in many
  namespaces), from 6 hours before to 1 hour after detection, with `nb_status` OPEN, RESOLVED,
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
Run `prove_rule` for each body with `alert`, `expr`, `for`, `severity`, `step`, `case_namespace`,
`case_series` and `detection_time`, in the same turn. Its `verdict`:
- `proven`: the proposal (write-up skill). Of several, the one with the fewest other firings, then
  the longest lead.
- `not_proven` (fires too often, did not fire before the failure, no useful lead): try the next body;
  none left → decide `not_proven` and say why with its reason.
- `too_large`, `query_refused`, or a run that failed with `too_coarse:` (fix `for`, measure again
  once): decide `not_checked`; the case goes back to `queue` once (`retry: 1`), then to `decided`.
Every body tried goes in the finding's evidence with its verdict.

## 7. Record the decision
Each case read gets one entry in `decided` (write-up skill) with its outcome: `proposed`,
`missing_signal`, `no_useful_lead`, `alarm_existed`, `not_proven`, `unclear`, `out_of_scope`,
`not_checked`. In `checked`, the cause target with check `missing_alarm:<signal>` for
`alarm_existed`, `no_useful_lead` and `not_proven`, so the page shows it was looked at.
