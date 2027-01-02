# Helm Chart Check

Every morning at 07:00 UTC, looks at every Helm release in a cluster and tells you:

- which charts are one or more **major versions behind**, with the installed and the latest version;
- which come from a source that is **no longer maintained**: marked deprecated, moved or frozen, with the notice quoted;
- for a chart that is behind, the **known Critical and High CVEs** of its running images, from the scans Nudgebee already
  has. It starts no scan.

It posts to your channel only what is new or cleared since the day before. It upgrades nothing and opens no pull request.

You can ask it about a release at any time, for example `@helm_chart_check is grafana in monitoring out of date?`. Then
it also looks for the file in Git that sets the version.

## Where a chart comes from
Helm doesn't record which repository a release was installed from. The check uses the first of these, and says which:

1. the repository **Flux** names for the release;
2. your line in the setting **Chart sources**: `<chart>=…` for every release of that chart, or
   `<namespace>/<release>=…` for one. Use the second when a chart of your own has the name of a public one;
3. a **clear match in the public chart directory** (Artifact Hub): exactly one repository lists your chart version, its
   publisher is official or verified, and the home page and app version agree.

Anything less certain is not used. Those charts are "not checked", and are listed in one finding, **Charts without a known
source**. Copy its list into Chart sources, complete the lines, and they are checked from the next day on. Charts that the
directory doesn't know, such as your own, are skipped without a question.

No chart name is sent out: Nudgebee downloads the whole directory and matches on its side.

## Before installing
- The cluster agent has to be **0.1.33 or later**, with `runner.helmReleaseDiscovery` on. Without it, the check fails and
  says so.
- The cluster has to reach the chart repositories. The check reads each one from a short-lived pod that has no access to
  the cluster. For Bitnami's repository, that pod takes about 660 MB of memory for half a minute.
- For Flux, repositories with an `https://` or `oci://` address are read, not `http://` ones. Turn on `runner.customResourceRead` in the cluster agent's Helm values, and add the API groups
  `helm.toolkit.fluxcd.io` and `source.toolkit.fluxcd.io`.

## What it doesn't do
- Charts that Argo CD renders are not Helm releases, so the daily check doesn't see them.
- A source that only has versions older than the installed one is taken for another chart of the same name, and the
  release is "not checked".
- Repositories that need a sign-in are not read. A registry often gives the same answer for a chart it doesn't have.
- A project that retires a chart without saying so in the chart itself, as ingress-nginx did, is not found.
- It doesn't check whether an upgrade would fix the CVEs. Image CVE Fix can.
- It reads at most 40 repositories a day, the most used first, and judges at most 20 new notices.
- It is installed on Kubernetes accounts, not on a whole environment.

## How it works
The daily check is plain code. AI is used in one place: to tell whether a sentence in a README is about the chart itself.
It answers with the number of a sentence, once for each new text, and the finding quotes that sentence.

A repository that is down, or a check that fails, never closes a finding: the release is "not checked" that day.

| Automation | What it does | Tier |
| --- | --- | --- |
| `check_releases` | Compares the releases with their charts' latest versions. The daily check, and the lookup for chat | read |
