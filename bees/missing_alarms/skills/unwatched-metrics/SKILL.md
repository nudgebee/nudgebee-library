---
name: unwatched-metrics
description: The monthly unwatched_metrics sweep and a chat run for one service - find application metrics no alert or recording rule uses, pick the important ones, and propose measured rules. Use for every metric you raise.
---
# Application metrics nothing watches

1. **List.** `metrics_list` for the account's metric names. Keep **application** metrics: those an
   application exports about its own work (requests, errors, latency, queue depth, jobs, pool use,
   business counts). Leave out platform and exporter families: `kube_`, `container_`, `node_`,
   `kubelet_`, `apiserver_`, `etcd_`, `coredns_`, `process_`, `go_`, `python_`, `jvm_`, `prometheus_`,
   `alertmanager_`, `vm_`, `vmagent_`, `scrape_`, `up`, `otelcol_`, `workqueue_`, `rest_client_`,
   `grpc_server_handled_total` of the platform itself, and the plan's `metrics_seen` from the last
   month.
2. **Unused.** Read the cluster's rules for up to 20 names at a time (agent prompt, "Reading the
   cluster's rules"; at most 3 rounds). Keep the names no rule uses. A metric a recording rule reads
   is used. Neither rule kind readable: stop and say so; raise nothing.
3. **Important.** Of the unused ones, rank by what a failure of that service costs: errors and
   latency of a service that takes requests first, then backlogs and pool exhaustion, then the rest.
   Use `metrics_series_match` to see which workloads export each (its `namespace` and `job` or app
   labels). At most 5 a run.
4. **Measure.** For each, write a rule body as the cases skill's step 5 says and run `prove_rule`.
   - When the service had a failure in the last 14 days (a symptom alert on it from `list_events`),
     pass that alert's start as `detection_time`: `proven` is a proposal, as in the cases skill.
   - With no failure to measure against, `prove_rule` answers `not_proven` ("no failure to measure
     it against") with its firings: the finding is **suggested, not proven** (write-up skill),
     severity `info`. Never call it proven.
   - Fires too often: raise nothing for it; say so in the summary.
5. Put every name you looked at in the plan's `metrics_seen` (at most 200; oldest out first).
