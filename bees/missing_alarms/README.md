# Alert Gap Finder

Finds failures your applications already report but no alert watches, in the namespaces you choose:

1. Once a day, reads the failure counters the namespaces' workloads report (dropped messages,
   timeouts, rejected or expired requests) and how much each rose per day, over up to 14 days (as many as the metrics store keeps, at least 3).
2. Compares them with the cluster's alert rules and lists the gaps:
   - a failure no alert rule uses;
   - a failure that happens every day: fix it or accept it, since an alert would fire all the time;
   - an alert rule that leaves the namespace out, with the changed expression;
   - a namespace whose application metrics do not reach Nudgebee.
3. For the clearest gaps, writes an alert rule and measures it on the same days. It offers a rule
   only when it would have fired on that workload on the day the failure rose most, at most 5 times
   in 14 days, and stopped when the failure did. An offered rule is measured again every few days, and
   taken back when it no longer holds.
4. In chat, `create <finding>` asks a person to approve, measures the rule again, and creates it in
   the cluster's Prometheus rules; `remove <alert>` turns it off again.

Before installing:
- The account is a Kubernetes cluster with the Nudgebee agent, its metrics in Prometheus or
  VictoriaMetrics, and its rules in PrometheusRule or VMRule objects, or in rule-file ConfigMaps
  that vmalert or Prometheus mount.
- Choose at most 3 namespaces. It does nothing without them.
- The namespaces' applications send their metrics to the store Nudgebee reads for the account.
- Keep `create_rule` and `remove_rule` on ask: they are the only steps that change the cluster.

What a created rule does: it is written into the cluster's Prometheus rules with the alert name,
expression, `for` and severity (critical or warning) you approved, and pages through your existing
Alertmanager routes (it carries only a severity label, so it takes the default route). Nothing else
changes: no routing, receivers or paging configuration.

Limits in this version: Kubernetes only. It finds failures by the metric's name, not ones kept only
in a label such as `status="error"`. It reads Prometheus rules only, not alerts kept in other tools, and metrics only from
the store Nudgebee reads for the account: a namespace that reports to another store may have alerts there.
It never edits a rule it did not create.
