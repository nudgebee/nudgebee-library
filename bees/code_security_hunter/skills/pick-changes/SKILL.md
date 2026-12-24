---
name: pick-changes
description: How to list the pull requests merged since the last run, leave out those that can't hold a security flaw, and rank the rest by risk.
---
# Pick which merged changes to review

## 1. The branch
The default branch you read this run, never the one kept in the plan: it can be renamed. Only merges into it count.

## 2. The listing
One call a repository. `<since>` is one hour before the plan's (GitHub's search can list a merge late), or 24 hours before `now` on a repository's first run: older code is not
in scope, so don't go further back.
```
gh pr list -R <repo> --state merged --base <branch> --limit 100 --search "merged:>=<since> sort:created-asc" \
  --json number,title,mergedAt,author,additions,deletions,files,isCrossRepository \
  --jq '.[] | {n: .number, t: .title[0:80], at: .mergedAt, by: .author.login, fork: .isCrossRepository, lines: (.additions + .deletions),
    files: ([.files[].path | select(test("(\\.(md|mdx|txt|svg|png|jpg|css|snap|lock|sum)$)|(^|/)(docs?|__tests__|testdata)/|_test\\.(go|py)$|\\.(test|spec)\\.[jt]sx?$|package-lock\\.json$") | not)] | {count: length, first: .[0:12]})}'
```
- On a limited connection `--search` and a command of several lines are refused. Use this one instead, on one line:
  ```
  gh pr list -R <repo> --state merged --base <branch> --limit 100 --json number,title,mergedAt,author,additions,deletions,files,isCrossRepository --jq '[.[] | select(.mergedAt >= "<since>") | {n: .number, t: .title[0:80], at: .mergedAt, by: .author.login, fork: .isCrossRepository, lines: (.additions + .deletions), files: ([.files[].path | select(test("(\\.(md|mdx|txt|svg|png|jpg|css|snap|lock|sum)$)|(^|/)(docs?|__tests__|testdata)/|_test\\.(go|py)$|\\.(test|spec)\\.[jt]sx?$|package-lock\\.json$") | not)] | {count: length, first: .[0:12]})}] | sort_by(.at)'
  ```
  It sees only the 100 most recently opened of the merged pull requests. Never split the time: when all it lists were
  merged since `<since>` and there are 100, say in `summary` that some may be missing.
- Set `since` to `now`. One in `recent`, `waiting`
  or `running` is not new. `recent` is the numbers listed now that were merged in the last 2 hours.
- Exactly 100 came back, not on a limited connection: there may be more. Split the time in two and list each half.
- The call failed: leave `since` as it was, put the repository in `skipped`.

## 3. Leave out
- `files.count` is 0, and the pull request has fewer than 100 files (GitHub lists no more than that): only docs, tests, styles or lock files.
- By a dependency bot (`dependabot`, `renovate`): not this task agent's work.
- `fork` true: the review step doesn't read pull requests from forks. Name them in `summary` and count them in
  `changes_not_reviewed`; never leave them out silently.

## 4. Rank the rest by what the paths and title say
1. **Where a request is let in or kept out:** authentication, sessions, roles, permissions, tenants or accounts, gateways,
   middleware, webhooks, tokens, keys, encryption. Also any title that says it fixes security: fixes are often partial.
2. **Where input reaches something powerful:** routes and handlers, RPC actions, query builders, SQL and migrations that
   change access, command execution, templates, file upload, outgoing HTTP, tools an AI agent can call, CI workflows,
   cluster roles and network policy.
3. **Other server code.**
4. **Only the user interface, scripts or configuration without secrets.**

Unsure between two ranks: take the riskier one. Size is no reason to rank a change lower.

Every new change that §3 doesn't leave out gets a rank and goes into `waiting`, rank 3 and 4 too. The limit of `waiting`
applies after the reviews, when you answer: what finds no place then counts in `changes_not_reviewed`.

After the reviews, a change still in `waiting` 3 days after it was merged leaves it, and counts in `changes_not_reviewed`.
