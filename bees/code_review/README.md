# Code Review

Reviews a GitHub pull request when it is opened, and again whenever a member of the repository comments
`/nubi review` on it. It posts one comment-only review: a summary first, then comments on the changed lines, each tagged with what it is about and
how serious it is (`[security · high]`). It never approves or requests changes.

## How it works
1. A pull request is opened into the default branch, or taken out of draft. Or someone comments `/nubi review` (or
   `/nubi review security check the migration is safe`) on any pull request; the comment gets 👀 within seconds.
2. A comment always starts a new review of the pull request as it is now, however recent the last one is. New commits
   alone don't start one.
3. The code agent checks the repository out at the pull request's head and reviews the change against its base,
   reading as much surrounding code as it needs. It only reads: it pushes nothing and opens nothing.
4. One review is posted. A comment on a line outside the change goes into the summary under "Also noticed".
5. The task agent's page shows this week's reviews and comments. Its dashboard has them per day, and one row
   per pull request and day with its link and comment count. A review counts on the day it was made (UTC); dry runs
   count too.

## Dry run: see how it does before it posts
- **For every new pull request:** set **Review pull requests when they are opened** to `dry_run`. Each one is reviewed
  and listed on the task agent's dashboard with what it found; nothing is posted on GitHub.
- **For one pull request, also a merged one:** choose **Run now** and write which, e.g. `acme/api#42`. A run by hand is
  a dry run unless you ask it to post.
- The full comments are in the output of the run's *Review a pull request* automation.
- A `/nubi review` comment always gets an answer: a posted review, or a note that the review could not be completed.

## Large pull requests
One review reads a limited amount of a very large change. When the change doesn't fit, the model picks the files that
matter most, and the review lists the others under **Not read in full**, with the ones it read in part marked. It then
never says the whole change looks good. It also says when part of the review failed, and how many possible problems it
did not check (one review checks up to 24).

Older servers start with the largest code files, check 8 possible problems, and cut a very long file without saying so.

Fast models tend to report nothing on large changes: set **Model that looks for problems** to a stronger one if large
reviews come back empty.

## What it looks for (lenses)
- Built in: `correctness`, `security`, `design`, `performance`, `tests`.
- Your own: add `.nudgebee/review/<name>.md` to the repository with what to check, then ask `/nubi review lens:<name>`.
  Once the name is in **Default review focus** or **Focus by path**, `/nubi review <name>` works too.
- House rules for every review: `.nudgebee/review.md`.
- Lens files are read from the pull request's **base** commit, so a pull request can't change its own review.
- **Default review focus** sets what a plain `/nubi review` uses. **Focus by path** adds lenses for some paths
  (`api/**:security;ui/**:design`).

## Tell it what to look at
- **For every review:** write it in **Review instructions**, e.g. "We support Postgres 13, so flag newer SQL". It is added
  to the lenses, and doesn't replace them.
- **For one review:** write it in the comment, after any lenses.

| Comment | Lenses | Focus |
|---|---|---|
| `/nubi review` | the default ones | none |
| `/nubi review security design`, or `security and design` | security, design | none |
| `/nubi review check the migration is safe` | the default ones | check the migration is safe |
| `/nubi review security check the migration is safe` | security | check the migration is safe |
| `/nubi review lens:payments` | payments, from the repository | none |

- Before 0.4.2, any lowercase word was read as a lens. If you ask for your own lens by its plain name, write
  `lens:<name>` now, or add the name to one of the two settings.
- Lenses come first. The first word that isn't a lens starts the focus, so a misspelled lens is read as focus too.
- A review reads the first 1000 characters of the comment, `/nubi review` included, and the first 4000 of **Review
  instructions**. The rest is cut, without a note in the review.
- The task agent is told to use both only for what the review looks at: not to change which pull request is reviewed,
  whether the review is posted, or a limit.
- A run started by hand takes lenses from its note, but no focus.

## Setup
1. Install the task agent on an account, or on one environment, and choose your GitHub integration and a
   **Workflow Webhook** integration. On an environment, both must be integrations of that environment.
2. In GitHub (organization or repository settings → Webhooks), add the Workflow Webhook's URL, content type
   `application/json`, and select **Issue comments** and **Pull requests**. Leave out
   **Pull requests** to review only when asked.
3. List the repositories it may review in **Repositories**.
4. The GitHub integration needs read and write access to pull requests and issues (for the review and the
   reaction).

## Limits
- Only members (owner, member, collaborator) can ask. Pull requests from forks are not reviewed yet.
- Not reviewed when opened: drafts, pull requests by Dependabot or Renovate, and those into another branch than the
  default one. A member can still ask. Changes to only docs, lock or generated files get no review.
- Pull requests over **Largest change reviewed** lines (default 50000) get a note instead of a review.
- 200 runs a day on each account or environment, or what **Reviews per day** says (at most 1000), and 20 more started
  by hand. The day is a UTC day. Pull requests and `/nubi review` comments over the limit are skipped, not queued: raise
  the limit or wait for the next day, then ask with `/nubi review`. Older servers always use 200. A pull request opened in a repository that isn't listed, or while
  **Review pull requests when they are opened** is `off`, uses one too: leave **Pull requests** out of the webhook
  instead of choosing `off` for long. Reviews run one at a time; one that waits more than 10 minutes for its turn fails, and can be
  asked for again.
- A review asked for again reads its own earlier comments and the replies to them, so it rarely repeats one, and it says
  when some are still open. Older servers don't, and can repeat a comment.
- GitHub only.
- Installed on an environment, it goes on one environment only.
