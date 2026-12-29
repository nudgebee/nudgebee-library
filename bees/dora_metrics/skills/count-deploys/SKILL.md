---
name: count-deploys
description: Count every production deploy in the report period, per namespace and workload, where a deploy is a new container image. Use first in every run; the other metrics are built on it.
---
# Count deploys

A deploy is a new container image on a production workload. A replica change, an env-only or
config-only change, or a restart is not a deploy, even when it rolled out new pods.

Read counts, never lists: a busy cluster deploys hundreds of times a week, and a list of them fills
the run's budget before any number is worked out. Every read below answers one row per workload or
namespace.

## 0. Check the namespaces exist
One call: `kubectl get ns <ns1> <ns2> ...`. A namespace that doesn't exist is a setup problem, not a
quiet week: leave it out, and report "namespace <ns> not found on this cluster" under what could not
be read. If none of them exist, every metric is "not available: none of the production namespaces
(<list>) exist on this cluster", never 0, and the run's verdict is `none`.

## 1. Count from the change events (first choice)
The platform records every change to a workload's spec with the fields it changed, so a change that
set a new container image can be counted, however often a workload deploys. Two `events_execute`
calls in the same turn, copied as written with only the `<...>` values filled in: `<namespaces>` is
the production namespaces, quoted (`'payments', 'checkout'`), `<start>` and `<end>` the period, ISO
8601 UTC. The first is per namespace:

```
SELECT subject_namespace AS namespace, count(*) AS changes,
  count(*) FILTER (WHERE jsonb_path_exists(evidences, '$[*] ? (@.type == "diff").data.updated_values[*]')) AS readable,
  count(*) FILTER (WHERE jsonb_path_exists(evidences, '$[*] ? (@.type == "diff").data.updated_values[*] ? (@.path like_regex "^spec[.]template[.]spec[.]containers.*[.]image$" && @.old != @.new)')) AS deploys
FROM events
WHERE finding_type = 'configuration_change' AND subject_type IN ('deployment', 'statefulset', 'daemonset') AND subject_namespace IN (<namespaces>)
  AND starts_at >= '<start>' AND starts_at < '<end>'
GROUP BY 1 ORDER BY 1 LIMIT 100
```

The second is per workload:

```
SELECT subject_namespace AS namespace, subject_name AS workload, count(*) AS deploys
FROM events
WHERE finding_type = 'configuration_change' AND subject_type IN ('deployment', 'statefulset', 'daemonset') AND subject_namespace IN (<namespaces>)
  AND starts_at >= '<start>' AND starts_at < '<end>'
  AND jsonb_path_exists(evidences, '$[*] ? (@.type == "diff").data.updated_values[*] ? (@.path like_regex "^spec[.]template[.]spec[.]containers.*[.]image$" && @.old != @.new)')
GROUP BY 1, 2 ORDER BY 3 DESC, 1, 2 LIMIT 100
```

`deploys` in the first are the totals. When the tool says the second was cut short, use the rows it
showed for the per-workload counts, and say so.

A namespace is counted here when `readable` is above 0; its `deploys` may be 0, a quiet week. One
with no row, or with `readable` 0, has no change history to count from: count that namespace with
step 2. Count every namespace with step 2 when the queries fail, or when the period starts more than
30 days before this run (the tool reads no further back).

Limits: a workload's first creation is not a deploy; one change that sets two containers' images
counts once; a rollback counts, since it puts another image in production.

## 2. Count from the cluster's metrics
Only for the namespaces step 1 could not count. Two `prometheus_execute` calls in the same turn, both
`instant: true` with `end_time` = the period's end, where `<ns_regex>` is those namespaces joined with
`|` and `<period>` the period's length (`7d`). The first is per workload:

```
max by (namespace, workload) (
  count by (namespace, workload, container) (
    count by (namespace, workload, container, image_spec) (
      max_over_time(kube_pod_container_info{namespace=~"<ns_regex>"}[<period>])
      * on (namespace, pod) group_left(workload) max by (namespace, pod, workload) (
          label_replace(max_over_time(kube_pod_owner{namespace=~"<ns_regex>", owner_kind="ReplicaSet"}[<period>]), "workload", "$1", "owner_name", "^(.+)-[a-z0-9]{6,10}$")
          or label_replace(max_over_time(kube_pod_owner{namespace=~"<ns_regex>", owner_kind=~"StatefulSet|DaemonSet"}[<period>]), "workload", "$1", "owner_name", "^(.+)$"))))) - 1 > 0
```

The second is the same query wrapped in `sum by (namespace) ( ... )`: the deploys per namespace.

Each row of the first is a workload (Deployment, StatefulSet or DaemonSet, named from the pod's
owner) and the number of images it ran in the period less one, the image it already ran when the
period began: its deploys. Workloads with none are left out. The namespace sums are the totals; when
the tool says the per-workload answer was cut short, use the sums for the totals and the rows it
showed for the per-workload counts, and say so.

Limits: a rollback to an image the workload ran earlier in the period is not counted again, and a
deploy that changes two containers at once counts once.

- `kube_pod_container_info` or `kube_pod_owner` is missing, or the query errors: go to step 3.
- `image_spec` is missing on this cluster: run the same queries with `image` in its place.

## 3. Fall back to ReplicaSets
Only for the namespaces neither step could count. Kubernetes keeps only the last `revisionHistoryLimit`
ReplicaSets of a Deployment (10 by default) and deletes the rest, so this is right only for workloads
that rolled out less often than that. Three calls per namespace, in the same turn; only `grep`, `cut`,
`sort`, `uniq`, `head`, `tail`, `wc` and `tr` may follow a pipe (loops, `awk`, `date` and scripts are
refused), where `<days>` is the period's dates joined with `|`, for example `2026-03-02|2026-03-03|...`:

- the deploys, a count of new image sets per Deployment:
  ```
  kubectl get rs -n <ns> -o jsonpath='{range .items[*]}{.metadata.creationTimestamp}{" "}{.metadata.ownerReferences[0].name}{" "}{.spec.template.spec.containers[*].image}{"\n"}{end}' | grep -E '^(<days>)' | cut -d' ' -f2- | sort -u | cut -d' ' -f1 | uniq -c | sort -rn
  ```
- the ReplicaSets created in the period, per Deployment, whatever changed:
  ```
  kubectl get rs -n <ns> -o jsonpath='{range .items[*]}{.metadata.creationTimestamp}{" "}{.metadata.ownerReferences[0].name}{"\n"}{end}' | grep -E '^(<days>)' | cut -d' ' -f2 | sort | uniq -c | sort -rn
  ```
- the limit of each Deployment:
  ```
  kubectl get deploy -n <ns> -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.spec.revisionHistoryLimit}{"\n"}{end}'
  ```

Check every Deployment on its own: when its ReplicaSets created in the period are **more than its
limit**, older ones from the same period may be gone, and its count is capped. Never judge this from
the namespace's oldest ReplicaSet: one idle workload keeps an old one while the busy ones are capped.

When any Deployment is capped, deployment frequency is not available, for the whole report: "Not
available: <n> workloads deployed more often than Kubernetes keeps ReplicaSets for, and there are no
change events or cluster metrics to count from". Report no deploy rate, no total and no `deploys`
metrics, not even as "at least": a capped number reads as the real one, and makes a false trend.

StatefulSets and DaemonSets are not counted in this step; when it is used, add a caveat saying so.

## 4. Keep, per workload
Namespace, workload and its deploy count, and which step it came from (change events, cluster metrics
or ReplicaSets): the report names it. Deployment frequency is the total over namespaces divided by the
period's days.
