# Alert Gap Finder

Finds the alarms your Kubernetes cluster is missing, from the failures it already had:

1. Once a day, lists the alerts received and picks the failures where only the symptoms alerted (a
   crash loop, errors, latency on the service that suffered) and nothing alerted on what failed
   first, among those seen in the last 24 hours. One such failure is worked on each day; the others
   wait.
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

Open proposals are measured again each day; one that no longer holds is closed.

Before installing:
- The account is a Kubernetes cluster with the Nudgebee agent, its metrics in Prometheus or
  VictoriaMetrics, and its rules in PrometheusRule or VMRule objects, or in rule-file ConfigMaps
  that vmalert or Prometheus mount.
- Keep `create_rule` and `remove_rule` on ask: they are the only steps that change the cluster.

What a created rule does: it is written into the cluster's Prometheus rules with the alert name,
expression, `for` and severity (critical or warning) you approved, and pages through your existing
Alertmanager routes (it carries only a severity label, so it takes the default route). Nothing else
changes: no routing, receivers or paging configuration.

Limits in this version: Kubernetes only (no cloud alarms). It works only from alerts the cluster
actually sent: it never goes looking for metrics without a rule. It proposes new rules and never
tunes existing ones.
