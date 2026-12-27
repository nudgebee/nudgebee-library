---
name: write-up
description: A new error's finding and note (they become the ticket a person opens from the page), and the goal sent with open_fix_pr. Use for every error you report.
---
# Writing a new error up

A person opens the ticket from the finding with Create ticket. The ticket is built from what you
write: the finding's `title` is its subject, the finding's `detail` and the note's `detail` go under
"What's wrong", the note's `fix` under "What to do", and the note's `links` under "Links". Write each
for an engineer who has never seen this task agent. Never write about this run's own state.

**Finding `target`:** `<namespace>/<app> · <key>`. Keep it in the plan (`t`), with the title (`ti`),
severity (`s`), pull request url (`pr`) and `next` (`nx`), and reuse them unchanged every run: a
different target is a different finding.

**Finding `title`:** the error in plain words, under 80 characters, e.g.
`checkout fails to reach the payments database`.

**Finding `detail`** (one line, rebuilt every run):
```
New since <first_seen>: <today> lines yesterday in <namespace>/<app>. Pattern: <pattern, first 120 characters>.<PR: <url> (<status>).>
```
Take the pattern from this run's scan: the candidate's `pattern`, or `watch_patterns[key]` when you
re-state an error. When the scan has no pattern for it (it was not logged yesterday), write
`Not logged yesterday.` in its place. Never write a pattern from memory.

**`severity`:** `critical` when the app logs it more than 1,000 times a day or the cause stops
requests from being served; else `warning`. **`value`:** yesterday's count. **`unit`:** `errors`.
**`link`:** the fix pull request when there is one. **`state`:** `planned` when a pull request is
open, else `open`. **`next`:** `review` when a pull request is open or the cause is unknown, else
`ticket`.

**Note `detail`** (Markdown, under 3,000 characters, written when the error is explained, and again when
explaining it again finds the cause or something new):
```
**What:** <the error in one sentence, with the app, and since when>
**Why:** <the cause in 1–3 sentences, from what you read this run>

**Evidence:**
- Counts per day, oldest first: <the 9 numbers from confirm_signature, kept in the pending entry's `d`; for an error explained again, yesterday's count only>
- <up to 3 log lines, trimmed, ids removed>
- <the code line or the workload state that shows the cause, with where it came from>

key: <key>
```
With no cause found: `**Why:** not found yet.`, then what you read and what is still unknown. No
`fix`.

**Note `fix`** (under 1,500 characters): one concrete change (the file and line, the setting and
value, or the dependency to restore), what it changes, and **How to confirm it is fixed:** "no
`<literal>` lines from `<app>` for 3 days".

**Note `links`:** the pull request, as `Fix pull request: <url>`, when there is one.

Never put secrets, tokens, customer data or full log dumps in a finding, note or goal.

Quote error text and log lines in backticks (`rbmq: consumer not running`), never in single quotes:
the page masks single-quoted text in a finding or note as `'?'`.

## The `open_fix_pr` goal
The code agent reads only the goal and the repository, so give it everything it needs:
```
Fix this error, logged by <app> in <namespace> since <first_seen> (<today> lines yesterday):
<the error text, one trimmed line>
Where: <file:line or function from the stack frame or the code search>
Cause: <the cause, 1–3 sentences>
Evidence: <the counts and up to 2 trimmed log lines>
Make the smallest change that stops this error at its cause. Do not hide it by lowering the log
level, catching and ignoring it, or deleting the log line. Do not remove or loosen a check that
refuses something on purpose (a permission, a token, a limit, a validation): change what reaches it.
If the default branch no longer has this cause, change nothing and say so. Add or update a test when
the repository has tests for this code. Do not change CI configuration.
In the pull request description, say what the error was, its cause, what the change does, and how
to confirm it is fixed (no "<literal>" lines from <app> for 3 days after deploy).
```
When asking again for a reported error (its `fx`), `Where` and `Cause` come from `fx`, the error
text is yesterday's `watch_patterns[key]`, and `Evidence` is yesterday's count; `<literal>` is that
pattern's longest plain-text run.
