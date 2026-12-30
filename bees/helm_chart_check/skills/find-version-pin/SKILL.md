---
name: find-version-pin
description: Find the file and line in Git that set a Helm release's chart version. Use when a person asks where to change it, or for a release that is behind or whose chart is no longer maintained.
---
# Find where a release's chart version is set

Work only from what the release, its owners and the repositories say. Never guess a repository from
a name. When you cannot find the line, say which step stopped you. Without a GitHub or GitLab
integration, do steps 1 to 3 and say that the file needs one.

## 1. Read the release's markers
Read only the fields named here. Never print a whole object: a Deployment, an Application and a
HelmRelease can hold passwords in their env, parameters and values.

`kubectl get deploy,statefulset,daemonset -n <namespace> -o custom-columns='KIND:.kind,NAME:.metadata.name,RELEASE:.metadata.annotations.meta\.helm\.sh/release-name'`,
then on one that belongs to the release:
`kubectl get <kind> <name> -n <namespace> -o jsonpath='{.metadata.labels}{"\n"}{.metadata.annotations.ci\.nudgebee\.com/git\.repo}{"\n"}{.metadata.annotations.ci\.nudgebee\.com/git\.branch}{"\n"}{.metadata.annotations.argocd\.argoproj\.io/tracking-id}'`.

| Marker | Means |
|---|---|
| annotation `ci.nudgebee.com/git.repo` (+ `git.branch`) | Start the search in that repo. |
| label `argocd.argoproj.io/instance`, or annotation `argocd.argoproj.io/tracking-id` | Argo CD. Go to step 2. |
| labels `helm.toolkit.fluxcd.io/name` + `/namespace` | Flux HelmRelease. Go to step 3. |
| labels `kustomize.toolkit.fluxcd.io/name` + `/namespace` | Flux Kustomization: `kubectl get kustomizations.kustomize.toolkit.fluxcd.io <name> -n <ns> -o jsonpath='{.spec.path} {.spec.sourceRef.kind} {.spec.sourceRef.name}'` gives the folder and the GitRepository to search (its `{.spec.url}`). |
| only `meta.helm.sh/release-name` | Installed with `helm`. A script, pipeline or Terraform may still pin it: go to step 4. |

Do not use `app.kubernetes.io/instance` to decide who manages it: plain Helm sets it too.

## 2. Argo CD
- Application name: the `instance` label, or the text before the first `:` of the tracking id. With
  `_` in it, `<app-namespace>_<app-name>` is written `<app-namespace>/<app-name>`.
- Read it with `argocd_execute` (`argocd app get <app>`, never with `-o json` or `--show-params`), else
  `kubectl get applications.argoproj.io -A --field-selector metadata.name=<app-name> -o jsonpath='{range .items[*]}{.spec.source.repoURL}{" "}{.spec.source.chart}{" "}{.spec.source.path}{" "}{.spec.source.targetRevision}{"\n"}{range .spec.sources[*]}{.repoURL}{" "}{.chart}{" "}{.path}{" "}{.targetRevision}{"\n"}{end}{end}'`
  (works only where the agent may read Applications). If both fail, say so.
- A source with `chart`: the repository is `repoURL` and the version is `targetRevision`, set in the
  Application itself. Find the file that defines the Application (step 4, search for its name).
- A source with `path`: read `Chart.yaml` there; a wrapper chart pins the version under
  `dependencies`.

## 3. Flux
`kubectl get helmreleases.helm.toolkit.fluxcd.io <name> -n <ns> -o jsonpath='{.spec.chart.spec.chart} {.spec.chart.spec.version} {.spec.chart.spec.sourceRef.kind} {.spec.chart.spec.sourceRef.name} {.spec.chart.spec.sourceRef.namespace}'`
gives the chart, its version and the repository's object; `{.spec.url}` of that object is the address.
Find the file that defines the HelmRelease (step 4).

## 4. Search the repositories
Search the repository the person or a marker named; with neither, every repository the integration
can read.
- GitHub: `gh search code "<chart or release name>" --repo <owner/name> --json repository,path`
  (or `--owner <org>`).
- GitLab: `glab api "projects/<url-encoded path>/search?scope=blobs&search=<name>"`.

Look in, for example:

| File | The version is |
|---|---|
| `Chart.yaml` | `dependencies[].version` next to `name` and `repository` |
| `helmfile.yaml` | `releases[].version` next to `chart` |
| `*.tf` | `version` inside a `helm_release` with this `name` or `chart` |
| Argo CD Application / ApplicationSet | `targetRevision` next to `chart` |
| Flux HelmRelease | `spec.chart.spec.version` |
| CI workflows, scripts, Makefiles | `--version` on `helm upgrade --install <release> <chart>` |

## 5. Accept a hit only if it matches
- The file must name this chart or release **and** give a version or constraint that matches the
  installed one. Get the line with
  `gh api "repos/<owner>/<name>/contents/<path>" --jq .content | base64 -d | grep -n <version>`.
- A version held in a variable: follow it to the line that defines it, and report that line.
- A different version than installed: report it as a mismatch, with both.
- Open **every** file that installs this release before you answer, not just the first hit: there is
  often one per environment, and two can hold the same version. Report each with its line, its
  version and the cluster or environment it deploys to. Say one is the file for this cluster only
  when something you read shows it; otherwise say you cannot tell, and `fix` names all that match.
- An install with no `--version`: say it is unpinned and name the file that installs it.
- Otherwise: "not found", with what you searched.

When the file names another chart repository than the one the latest version was read from, say so,
and name both.
