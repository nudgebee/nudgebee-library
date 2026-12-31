# Image CVE Fix

Brings down one number: fixable Critical and High CVEs on the images running in the namespaces you choose.

1. Shows every image on the task agent's page: one finding per image with fixable Critical or High CVEs
   (critical when any is Critical), its fix, its pull request and what's next, and the **Image CVEs**
   dashboard with the totals day by day and what each fix cleared. Its plan is kept by the platform
   between runs; there is no tracking issue.
2. For each image it picks the cheapest fix that works: turn off what nobody uses, take a waiting dependency update, upgrade, rebuild, replace a dead project, or remove a domain whose certificate can no longer renew. For an image you build yourselves (map its prefix to the repository in the `own_repos` setting), it hands the code agent what it found and the code agent chooses the fixes and opens one pull request per image (up to two asks per run), answering what it changed or why nothing should change. When it finds an image you build that `own_repos` doesn't map, its finding asks which repository builds it; a tenant admin's answer is added to `own_repos` and used from the next run.
3. Before asking to upgrade, it scans the newer version next to the running one. It asks only when CVEs are fixed and none are new, and lists what is left.
4. Opens the pull request without asking first: a person reviews and merges it. It never merges, never changes CI configuration, and never reopens a pull request someone closed.
5. After the rollout, it proves the result on the running image.

Images that need the same job (one pull request, one release to upgrade, or newer upstream images to
mirror) are one card with one ticket, on a platform that groups findings. When no repository deploys an
image, its finding gives the `helm upgrade` or `kubectl` command to run, with a Copy button.

It never changes a cluster, and works only in the namespaces you list. That list is an instruction to the agent, not a security limit: it does not restrict what the agent's tools can reach.

Needs: a GitHub integration for the pull requests.

New versions are scanned in your cluster: `scan_candidate` pulls the candidate image onto a node and scans it without running it. It runs on its own outside prod and asks first on prod. After a reinstall it first looks for a scan of the same images from the last 24 hours and uses that one.

Before installing:
- Link the GitHub integration to every cluster account the task agent is installed on.

Limits in this version: GitHub only (not GitHub Enterprise), whole-cluster runs and operating system upgrades are out of scope.
