# DORA Metrics

Once a week, works out the four DORA metrics for one cluster, adds them to a report issue, and keeps
them on the task agent's **DORA metrics** dashboard, week over week:

1. **Deployment frequency:** changes of a production workload's container image per day, rollbacks
   included, counted from the platform's change events, so it is right however often a workload
   deploys. A namespace with no change events is counted from the cluster's metrics
   (`kube_pod_container_info`, `kube_pod_owner`), then from ReplicaSets. Kubernetes keeps only the
   last `revisionHistoryLimit` ReplicaSets, so when a workload rolled out more often than that,
   deployment frequency is "not available", never a capped number.
2. **Lead time for changes:** time from a change's first commit (the first commit of its pull
   request, so a squash merge doesn't hide the work before it) to its image first running in
   production, over the latest deploy of each workload whose image tag names a commit (at most 20
   workloads), so one busy workload, one long-lived pull request or a sidecar's own update doesn't
   set the number. The pull request must have been merged before the
   deploy. Needs a GitHub or GitLab integration;
   set **Code repositories** when the commits are not in the workload's own repository.
3. **Change failure rate:** production changes (any recorded change to a Deployment, StatefulSet or
   DaemonSet spec) followed by a HIGH alert on the same workload within the failure window, before
   the workload's next change.
4. **Time to restore:** median time HIGH alerts in production took to resolve, every such alert,
   not only those a deploy caused.

These are DORA's original four keys. DORA's current model has five, with failed deployment recovery
time (recovery from a deploy that failed) instead of time to restore, and deployment rework rate.
Both need each deploy, its rollbacks and the alerts it caused, which the task agent can't read within its
budget on a busy cluster: the platform keeps no per-rollout record that ties them together. The report and the dashboard name the four as they are
measured, so they aren't read as DORA's current definitions or compared with its benchmarks.

A failure is a HIGH alert; **Alerts that are not failures** leaves out alerts by title, such as test
alerts. Each report covers the `report_days` days before it ran, so weekly reports are back to back
and a run by hand never shifts them. A report's first line says whether it is weekly or by hand. A
weekly report works out the change since the last report a run by hand didn't write, so a run by
hand in between doesn't stop it; a report by hand works out no change.

Every number comes from one aggregate read (the platform's events, the cluster's metrics), so a
cluster that deploys hundreds of times a week costs the same as a quiet one. A metric it can't read
is reported as "not available" with the reason, never as zero, and is listed on the dashboard under
**Findings**, next to each workload whose changes keep failing (3 or more failed changes in a
week, a finding the platform derives from the weekly counts). A quiet week (no changes, no failures) is worked out, with no
number.

Needs: a tracker (GitHub, GitLab or Jira) for the report. Optional: a GitHub or GitLab integration
for lead time, and the Argo CD integration for config-repository lead time.

Limits in this version:
- A failure is one HIGH alert, not a grouped incident; task agents have no incident tool yet.
- Change failure rate counts every spec change, not only image deploys, so its number of changes is higher
  than the number of deploys.
- One build on two workloads is two deploys. A workload's first creation is not a deploy.
- Counted from cluster metrics or ReplicaSets, a rollback to an image run earlier in the period is not
  counted again, and lead time's deploy time is accurate to 10 minutes on metrics.
- Lead time's latest deploy is the newest image first seen in the period, even if it was rolled back
  after. A rollback to an image from before the period can count as that image's deploy, and make lead
  time longer.
- Change events are read for the last 30 days only; a longer report period is counted from cluster
  metrics or ReplicaSets.
- Deploys per day from before 0.4.0 could be capped at about 11 per workload, so points before and
  after the update can't be compared.
- Only scheduled runs add a point to the dashboard; a run by hand updates the report issue only.
