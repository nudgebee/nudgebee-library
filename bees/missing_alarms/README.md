# Missing Alarms

Finds the alarms your Kubernetes cluster is missing, from the failures it already had:

1. Once a week, lists last week's alerts and picks the failures where only the symptoms alerted (a
   crash loop, errors, latency on the service that suffered) and nothing alerted on what failed
   first. One such failure is worked on each week; the others wait.
2. Works out what failed first from the investigation, finds a metric that shows that failure
   (a dependency at zero replicas, a pool at its limit, a queue backing up), and checks that no
   alert rule or event already covered it.
3. Writes the alert rule that would have caught it and measures it, exactly as it would ship, on
   the cluster's own last 14 days: how many minutes before the first alert it would have fired, and
   every other time it would have fired, with its time and length. A rule that fires too often, or
   would not have fired in time, is not proposed.
4. Lists each measured rule on its page with those numbers. In chat, `create <finding>` asks a
   person to approve, measures the rule again, and creates it in the cluster's Prometheus rules;
   `remove <alert>` turns it off again.
5. Where the failure has no metric at all (a database with no exporter), says which exporter to
   install instead of proposing a rule.
6. Once a month, lists application metrics that no alert or recording rule uses, and proposes
   measured rules for the important ones. One with no recent failure to measure against is listed
   as suggested, not proven.

Open proposals are measured again each week; one that no longer holds is closed.

Before installing:
- The account is a Kubernetes cluster with the Nudgebee agent, its metrics in Prometheus or
  VictoriaMetrics, and its rules in PrometheusRule (or VMRule) objects.
- Keep `create_rule` on ask: it is the only step that changes the cluster.

What a created rule does: it is written into the cluster's Prometheus rules with the alert name,
expression, `for` and severity (critical or warning) you approved, and pages through your existing
Alertmanager routes (it carries only a severity label, so it takes the default route). Nothing else
changes: no routing, receivers or paging configuration.

Limits in this version: Kubernetes only (no cloud alarms); clusters that alert through vmalert with
rules in ConfigMaps are not supported; it proposes new rules and never tunes existing ones.
