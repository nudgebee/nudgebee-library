---
name: verify-window
description: How to record the baseline before an upgrade, and judge the window after it with numbers. Use when a cluster is ready to upgrade and again once the window has passed.
---
# Baseline and verify window

## Before the upgrade (a "ready" or "can't tell yet" run)
Only while nothing is on the target version yet. Record a baseline in the tracking issue with the time it was taken (UTC):
- **Alerts:** Nudgebee alerts on this account by priority over the last `verify_hours` (`aggregate_events` grouped by priority, or `list_events` with a time range).
- **Restarts:** the pods with restarts. Never `-o json` on all pods: the output is cut and the numbers come out wrong. Give the total, and the namespaces with the most.
  ```
  kubectl get pods -A --no-headers -o custom-columns='NS:.metadata.namespace,POD:.metadata.name,R:.status.containerStatuses[*].restartCount' | grep -vE ' (0|<none>)(,0)*$'
  ```
- **Not ready:** workloads with fewer ready than desired replicas; the last two columns are desired and ready, and rows where they match are left out:
  ```
  kubectl get deploy,sts -A --no-headers -o custom-columns='KIND:.kind,NS:.metadata.namespace,NAME:.metadata.name,WANT:.spec.replicas,READY:.status.readyReplicas' | grep -vE ' ([0-9]+) +\1$| 0 +<none>$'
  kubectl get ds -A --no-headers -o custom-columns='KIND:.kind,NS:.metadata.namespace,NAME:.metadata.name,WANT:.status.desiredNumberScheduled,READY:.status.numberReady' | grep -vE ' ([0-9]+) +\1$'
  ```
- **API server errors:** if Prometheus has it (`prometheus_execute`): `sum(increase(apiserver_request_total{code=~"5.."}[<verify_hours>h]))`. Otherwise write "not available".

## When the upgrade is done
Done means the control plane and every node pool are at the target:
- the control plane: `kubectl version`;
- pools with nodes: every node's kubelet version;
- pools with no nodes: the provider's list of pools (upgrade-checks, check 8), read in this run or posted by a person after the last pool command was given. Nodes can't show these.

If all nodes are at the target and only the provider's list is missing, it is not done yet: ask for that list, and say that is all that's left. Write the time you first saw it done into the issue: it starts the window.

No baseline in the issue (the cluster was upgraded before one could be taken): say so. The verdict is `unsure`, with the window's numbers.

## After `verify_hours`
Take the same numbers for the window. Compare them with the baseline (the latest one taken before the control plane moved), and write both side by side.
- For restarts, count only pods present in both readings, and new pods' own counts. Drained pods start at zero.

| Verdict | When |
|---|---|
| `regressed` | Critical or high alerts, or not-ready workloads, are higher at the end of the window than in the baseline |
| `verified` | No number rose by more than 20%, with small counts (under 3) treated as noise |
| `unsure` | Anything else; say which number a person should look at |

Never call a verdict without the numbers next to it.
