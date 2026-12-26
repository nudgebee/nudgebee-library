# Alert Gap Finder

Finds failures your applications already report but no alert watches, in the namespaces you choose:

1. Once a day, reads the failure counters the namespaces' workloads report (dropped messages,
   timeouts, rejected or expired requests) and how much each rose per day, over up to 14 days (as many as the metrics store keeps, at least 3).
2. Compares them with the cluster's alert rules, by metric name, name pattern and through recording
   rules, and by the workload the failure is on: a rule for another workload or queue of the namespace
   does not count. It checks which rules are loaded, and lists the gaps:
   - a failure no alert rule covers;
   - an alert rule that exists but that Prometheus or vmalert has not loaded, so it cannot fire;
   - an alert rule that leaves the namespace out, and where it is kept;
   - a failure that happens every day: fix it or accept it, since an alert would fire all the time;
   - a namespace whose application metrics do not reach Nudgebee.
3. For the clearest gaps, writes an alert rule and measures it on the same days. It offers a rule
   only when it would have fired on that workload on the day the failure rose most, at most 5 times
   in 14 days, and stopped when the failure did.
4. In chat, `create <finding>` asks a person to approve, measures the rule again, creates it in the
   cluster's Prometheus rules, and says within 5 minutes whether it is loaded. A rule that is not
   loaded stays, with a finding that says why, until it is. `remove <alert>` turns it off again.

What it can say depends on where your alert rules are:

| Your setup | "No alert rule uses it" | A new rule |
|---|---|---|
| Prometheus with the Prometheus operator | yes | created, and checked to be loaded |
| VictoriaMetrics with its operator | yes, when the agent may read VMRule objects (Helm value `runner.customResourceRead.enabled`); without it, a finding says the rules could not all be read | created, and checked to be loaded |
| The metrics store installed with the Nudgebee agent | yes | created |
| Prometheus with plain rule files | no: it can see that such rules are loaded, not what they say | given as text |
| A hosted Prometheus whose rules Nudgebee can list | yes | given as text |
| Metrics in a store without PromQL alert rules | the first run says it cannot be checked | - |

Whether a rule is loaded is known only when the store holds the metrics Prometheus or vmalert report
about themselves; without them the finding says the answer comes from the rule objects only.

When a failure is expected, mark its finding **Not needed** on the task agent's page. No rule is measured for
it from then on.

Before installing:
- The account is a Kubernetes cluster with the Nudgebee agent.
- Choose at most 3 namespaces. It does nothing without them.
- The namespaces' applications send their metrics to the store Nudgebee reads for the account.
- Keep `create_rule` and `remove_rule` on ask: they are the only steps that change the cluster.

What a created rule does: it is written into the cluster's Prometheus rules with the alert name,
expression, `for` and severity (critical or warning) you approved, and pages through your existing
Alertmanager routes (it carries only a severity label, so it takes the default route). Nothing else
changes: no routing, receivers or paging configuration.

Limits in this version: Kubernetes only. It finds failures by the metric's name, not ones kept only
in a label such as `status="error"`, and only counts one that rose by less than 10 in all. It does not
read alerts kept in other tools. It never edits a rule it did not create.
