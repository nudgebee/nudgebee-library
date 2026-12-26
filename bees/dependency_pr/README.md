# Dependency PR Reviewer

Says whether each open Dependabot pull request is **safe to merge**, **needs a change**, is **breaking**, or whether
it **can't tell**, and posts that verdict on the pull request with its evidence. It never approves, merges, closes,
rebases or pushes.

## How it works
It runs when there is something to judge. Every 30 minutes Nudgebee looks at the open Dependabot pull requests in
the repositories you choose, without the AI. It starts a run when one of these happened:
- a pull request opened or closed;
- a pull request got new commits;
- one still waits for its checks, or for a later run;
- you changed its settings or modes.

When nothing changed, the run is skipped. The page shows one skipped row for the whole quiet stretch. It still runs at
least every 6 hours. Once all of a pull request's checks have finished, it works out the verdict:

1. **The updates.** It reads them from Dependabot's own commit, which lists every package, its new version and
   whether the jump is major, minor or patch. The "from" versions come from the pull request.
2. **Which CI jobs ran the new versions.** A pull request whose directory no job builds or tests gets "Can't tell".
3. **Why each failing job failed**, from its log. A pull request that only changes manifests can't break the build
   by itself, so these count as the update's:
   - a type, compile, lint, format or import error that the base branch doesn't have;
   - a start-up failure that names a bumped package.

   These don't count against the update, and the comment says so:
   - missing secrets on Dependabot runs;
   - a package-manager failure before any dependency is installed;
   - a failure the base branch has too, in the last 7 days.
4. **The release notes between the versions** for major jumps, and **where your code uses what changed**, through
   GitHub code search.
5. **Tests that are allowed to fail** (`continue-on-error`) are read from the log. They're compared with the base
   branch when there is a recent run; otherwise the comment says tests weren't verified.

The comment is built from a fixed template:
- package names, versions and error lines go in code spans;
- links are kept only to github.com, pkg.go.dev, pypi.org and npmjs.com;
- nothing in it can @mention anyone.

It posts again only when the versions or the verdict change, never for a rebase or a CI re-run with the same
outcome. If a person pushes to a Dependabot pull request, it steps back and posts nothing more there.

Example comment:

> ### 🛠️ Needs a change
> rag/core/llm/providers.py:143 and :166 call messages.create with arguments 1.0 removed.
>
> | Package | From | To | Update | Release notes | Used at |
> |---|---|---|---|---|---|
> | `anthropic` | `0.122.0` | `2.14.0` | major | [notes](https://github.com/anthropics/anthropic-sdk-python/releases) | `rag/core/llm/providers.py:143` |
>
> **CI**
> - RAG-Server CI / app-build: fails because of this update: `rag/core/llm/providers.py:143: error: No overload variant of "create"`

## Setup
1. **Where.** Install it on **one** account in a **non-production** environment, or on **one non-production
   environment**. It works on repositories, not on a cluster, and the install refuses a second account or a production
   account or environment. On an environment it needs no cloud account or cluster: only the environment's GitHub
   integration.
2. **GitHub.** Pick your GitHub integration (on an environment, one of the environment's). It needs to read pull
   requests, Actions runs and logs, and code, and to write pull request reviews.
3. **Repositories.** List them in **Repositories** (`owner/name`, comma-separated).
4. **Posting.** A new install starts at **Suggest only**: verdicts appear on the task agent's page and nothing is
   posted. Set **Non-production** to **Act** to post them. Verdicts suggested earlier are posted within a day.

## Limits
- **Dependabot only**, for npm, pip/poetry, uv and Go modules. Renovate, Docker and GitHub Actions updates are
  listed as not covered.
- **GitHub only.** Actions logs older than the repository's retention can't be read.
- **Repository list:** it's kept to the list by its instructions. The posting step itself only checks that the pull
  request is Dependabot's and hasn't moved on.
- **GitHub access limited to some repositories:** it can't search your code or, unless the package's repository can be
  read, its releases. It uses the notes Dependabot copied into the pull request, and more major updates get "Can't tell".
- **Per run:** up to 2 pull requests are checked in depth and 10 green patch or minor ones; the rest wait for the
  next run, 30 minutes later.
- **Quiet times:** a verdict that waits for posting to be switched on is offered again within a day and 6 hours, not
  exactly a day. Repositories on GitHub Enterprise Server, or with more than 1,000 open pull requests, aren't watched
  this way: it runs every 30 minutes there.
