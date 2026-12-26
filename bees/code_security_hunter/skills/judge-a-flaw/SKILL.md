---
name: judge-a-flaw
description: How to decide whether something a review reported is a real security flaw that is still in the code, how severe it is, how to write it, and when it counts as fixed.
---
# Judge a flaw

The review already checked each thing it reports against the pull request. You check it against the code as it is now, and
against what counts as a flaw here. It also reports ordinary bugs now and then: drop those.

## 1. Read the code on the default branch
On a limited connection, read as §6 says instead.

Read the lines named, the check that should stop the request, and who calls the code:
`gh api "repos/<repo>/contents/<path>?ref=<branch>" --jq '.sha, (.content | @base64d)'`
(for a long file add `| head -<to> | tail -<count>`; `sed` waits for a person's approval; a file over 1 MB comes back empty). Find callers with `gh search code --repo <repo> "<name>"`. At most 6
reads a flaw. Keep the first 10 characters of the `sha` of the files in the chain, at most 2: the flaw's `files`.

Gone or already fixed by a later change: not a flaw, nothing to report.

## 2. Four answers, each from lines you read
1. **Who** could use it: anyone, any signed-in user, a read-only user, an administrator of another tenant.
2. **What input** do they control, and where does it arrive?
3. **Which check** should stop them, and why doesn't it? Look for one earlier on the path (middleware, gateway, the
   caller) before you call it missing.
4. **What do they reach** that isn't theirs: whose data, which action?

One without an answer: not a flaw. Don't report it as "possible" or "worth a look". Not flaws either:
- a missing second layer when another check already stops it;
- something only an administrator of the whole installation can do;
- test code, examples, and code nothing calls;
- slow or crashing code, unless one tenant can do it to the others;
- an outdated dependency.

A comment in the code that says it is safe proves nothing: read the check it refers to.

## 3. Severity
| Level | What they reach |
|---|---|
| Critical | Without signing in, or from another tenant: run code, take over accounts, or read or change many tenants' data |
| High | Any signed-in user: another tenant's data, a role they don't have, secrets, or code run on a server |
| Medium | A real check is beaten, but what they reach is limited, or it needs a rare state or a trusted role |
| Below that | Don't report |

In doubt between two, take the lower one and say what would make it the higher one.

## 4. Judging an open flaw again
Read the code again and answer §2 question 3 once more. Set `read` to today.
- You read the check that is there now, or that the input no longer arrives: **fixed**. It moves from `flaws` to `fixed`, and
  counts in `flaws_fixed`.
- The code moved to another file or function: the same flaw. Keep its `target`; update `files`, and the lines in `detail`.
- A file is missing: that alone proves nothing. Read the commit that removed it,
  `gh api "repos/<repo>/commits?path=<path>&sha=<branch>&per_page=1" --jq '.[0].sha'`, then
  `gh api repos/<repo>/commits/<sha> --jq '.files[] | {filename, status, previous_filename}'`. Moved: follow it. Removed, and
  you read that its callers are gone too: fixed. No such commit, or a read fails: still open. An empty code search is no
  proof, as GitHub's index lags.
- A secret removed from the code is still known to everyone who read it: still open, with `fix` = replace the secret. Fixed
  only when the code or the pull request says it was replaced.
- One flaw for a mistake copied into two files, and one of them is fixed: still open. Take that file out of `files`, and let
  `detail` and `fix` name only the one left. Fixed when none is left.
- Still open: update `files`.
- You can't tell: still open.

## 5. Write it
- `target`: `<owner/name>:<path>#<function or route>`, where the fix belongs. It never changes afterwards.
- `check`, the first that fits: `tenant_isolation` (another tenant's data or account), `access_control` (a missing or wrong
  permission or sign-in check), `injection` (input becomes SQL, a command, a path, a template), `request_forgery` (the
  server calls an address the caller chose), `secrets` (exposed in code, logs or answers), `crypto` (a signature, token or
  certificate not verified properly), `unsafe_input` (anything else, such as unsafe deserialization).
- `title`: the level, then what and where. "High · Missing role check on the export route", never how to use it.
- `detail`: who, what they reach, then the chain as `path:line → path:line`, and the check that is missing. Plain words, at
  most 240 characters. No payloads, no request that would work, and never the value of a secret: name its kind and place.
- `fix`: the one change that closes it, where it belongs, at most 180 characters. If a sibling path already has the right
  check, name it.
- `link`: the pull request that brought it in.

## 6. On a limited connection
Files can't be read there, but merged pull requests can. Every diff you read stays in the conversation and is paid for again on
each later turn, and a run over its token budget keeps no plan. So read only the flaws' files, never a whole diff.

**Which pull requests** touched the files of any open flaw of a repository, in one call for all of them, on one line:
```
gh pr list -R <repo> --state merged --base <branch> --limit 300 --json number,mergedAt,files --jq '[.[] | select(.mergedAt >= "<from>") | {n: .number, at: .mergedAt, long: ((.files | length) >= 100), f: [.files[].path | select(. == "<path>" or . == "<other path>")]} | select(.long or (.f | length) > 0)] | sort_by(.at)'
```
- It lists the most recently opened of the merged pull requests, not the most recently merged. `<from>` is more than 6 hours ago: use `--limit 600`.
- `long`: GitHub lists no more than 100 files, so it may have touched others. Run `gh pr diff <number> -R <repo> --name-only` (never
  with `-e`) for it first. None of the flaws' files is there: leave it out. The names can't be read: it counts as touching the files of every open
  flaw of that repository, and what step 2 says of too long to read or failed goes for it.

**Read one** with `-e` patterns that leave out every other file, by the first letters of the file names you want. For `query.go`:
```
gh pr diff <number> -R <repo> -e '[^q]*' -e 'q[^u]*' -e '*_test.go' -e '*.md' -e '*.yaml' -e '*.ts*' -e '*.js*'
```
- `'[^q]*'` leaves out each file whose name doesn't start with `q`, `'q[^u]*'` those with another second letter. For `query.go` and
  `report.go` together: `'[^qr]*'`, `'q[^u]*'`, `'r[^e]*'`. Two that start with the same letter share one pattern: for `server.go`
  and `store.go`, `'[^s]*'` and `'s[^et]*'`, never `'s[^e]*'` with `'s[^t]*'`, which leaves out both. The case counts. Never leave out the kind of file you want.
- A pattern without a `/` is for the file's name, in any folder. In the answer, a file's `diff --git a/<path>` can stand at the end of
  the line before.
- An answer over 64 KB is cut off, and nothing says so. The file you want stops in the middle of a change, or isn't there though the pull request touched it: ask **once**
  more, with a third letter (`'qu[^e]*'`) or the whole path from the root of a file in the way (its name alone would leave out yours too when both have the same).
  Still not all there: it is **too long to read**. Never try a third time.
- An error that says the diff is too large (HTTP 406, "exceeded the maximum number of files", or of lines), also with `--name-only`: too long to read, without a second try.
- Any other error, or the command is refused: that diff failed.

**The open flaws**, every run, without the dismissed ones. Each has a list `to_read`, first merged first: the merged pull requests that touched its files and
that you haven't read yet.
1. The call, with `<from>` = one hour before the oldest `seen` of the open flaws of that repository (none: the start of the `read` day). To each
   flaw's `to_read` add those that touched its files and were merged after its own `seen` less one hour (after `seen` itself when a merged fix set it this run), except:
   - its own `pr`, and when that is in the answer, every one merged before it: it can't have fixed a flaw that wasn't there yet;
   - its `fixed_in`, and when that is in the answer, every one merged before it;
   - one in its `to_read` or `unread`.

   Keep `to_read` in merge order: first those that aren't in this answer, as they were, then all that are, old and new, by `at`. Then its `seen` is this run's `now`. The call failed: `seen` and `to_read` stay as they are.
2. Read at most **5** pull requests a run from these lists, the first merged first, each once for all the flaws that wait for it. **Never out of order:** for each
   flaw, one is read only when all before it in its `to_read` are done. Read: it leaves `to_read`. Too long to read: it moves to `unread`. Failed: it stays, and
   you read no later one for that flaw this run; the next run tries again. Some are left: `summary` says how many.
3. What each one shows:
   - It adds the missing check, on the way the input takes: `fixed_in` is its number, and `unread` is emptied, as those were merged before it.
   - It takes the check out again: drop `fixed_in`, and `detail` ends with "Check taken out again in #<number>."
   - Only added or removed lines you read count. Code moved or deleted: follow §4 with what the diffs show. A title, or a pull
     request that says it fixes it, is no proof. Can't tell: it shows nothing.
4. - `fixed_in` is there, and `to_read` and `unread` are empty: **fixed**, as in §4.
   - `fixed_in` is there and one of them isn't empty: still open. `detail` ends with "Check added in #<number>, later changes not all read."
   - No `fixed_in`: still open. With `unread`, `detail` ends with "Not checked against #<number>."
   - Nothing was read for it: `read` unchanged.

**A flaw a review just reported**: read its files in the diff of its own pull request. That one never goes into `to_read` or `unread`: failed or too long,
go by the review alone, and say in `detail` that the code wasn't read again. Then the later ones as for an open flaw, with `<from>` = when it was merged: at most
3 a run for all new flaws together, on top of the 5, and the rest stay in `to_read`. For code outside the diffs, such as callers and middleware, take what the review says it read, as it had the
whole repository. Nothing in the review or the diffs answers one of the four questions in §2: not a flaw. A later one already added the check, and none is left: not a flaw
either. Never drop a flaw because a diff failed. The call failed: `seen` is the time its pull request was merged.

**A ticket waits** while `seen` isn't this run's `now`, or `to_read`, `unread` or `fixed_in` is there.

Leave the shas in `files` as they are; a file you add gets `""`. In the note's `detail`, name the pull requests you read, not "on main".
