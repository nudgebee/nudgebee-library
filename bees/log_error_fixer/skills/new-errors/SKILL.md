---
name: new-errors
description: How to read scan_errors and confirm_signature, and how each answer moves an error message through the plan (pending, carried, rejected, reported). Use on every run, before writing anything.
---
# New error messages

An **error message** is one app's error log lines that read the same once ids, numbers, timestamps,
addresses and long quoted strings are taken out. `scan_errors` names it by a `key` (8 hex
characters) and shows its `pattern` (the message with placeholders such as `<n>`, `<uuid>`).
The same message gets the same key every day. Use keys, never patterns, as plan keys.

## Reading `scan_errors`
Its `result` is a JSON string. Parse it. Check these first, in this order, and stop for that
namespace when one is set:
- `unsupported`: the account's log store is neither Loki nor ClickHouse. Say "logs for this account
  are in <unsupported>; this task agent reads Loki and ClickHouse logs only for now" and change
  nothing for the namespace.
- `short_retention`: the log store has no lines for the namespace from the day before the day. Say
  "this log store keeps less than 2 days of logs for <namespace>; this task agent needs at least 2 days to tell a new
  error from an old one". Change nothing.
- `too_varied`: too many different messages for one query (the log store's series limit). Say "too
  many different error messages in <namespace> to count; not supported yet". Change nothing.
- `error`: a probe failed. Treat it as `partial`.
- `history` is `short`: the log store keeps less than 9 days for the namespace, so the scan compared
  the day with the day before, and `confirm_signature` sees only the days kept. Go on as usual, and
  say once in the summary "the log store keeps less than 9 days of logs for <namespace>: an error
  that comes back after a few quiet days may be reported as new".
- `partial`: a window failed. Confirm nothing for this namespace today; the 3-day window gives the
  next runs the same chance. Still re-state reported findings (see the plan rules).

Otherwise:
- `candidates`: messages logged at least `min_count` times on the day and never on the day three
  days earlier, biggest first, with `key`, `app`, `pattern`, `literal` (plain text taken from the
  pattern, used to search) and `today` (lines on the day). `more_candidates` says how many more
  were cut.
- `unconfirmable`: candidates with no searchable literal. List how many in the summary; never a
  finding.
- `watch`: today's count for each key you passed in `watch`; `watch_patterns`: the pattern of each of
  those keys that was logged on the day.
- `explain_again`: the keys you passed in `unexplained` that were logged on the day, most logged first,
  with the same fields as a candidate. They are not new and are not confirmed: explain them this run.
- `totals.plain_text_lines`: error lines per app that are not JSON. They cannot be split into
  messages: mention apps with more than `min_count` in the summary, once.
- `totals.one_off`: messages of apps named with a UUID (a pod named per run, such as a script run),
  which are never candidates. When `messages` is above 0, say once in the summary "skipped <messages>
  error messages from <apps> one-off runs".

## Reading `confirm_signature`
Run it for each candidate you confirm, with that candidate's `app`, `literal`, `today` as
`scan_today`, and the same `day`. Its `result` is a JSON string with `verdict`, `days` (9 counts,
oldest first, the last one is the day), `first_seen` and `today`:
- `new`: first seen within the last 3 days, and enough lines on the day: it goes to `pending`.
- `young`: first seen within the last 3 days, too few lines yet: it goes to `carried`.
- `old`: it was logged on an earlier day too (an error that comes back every few days): it goes to
  `rejected` with today's date and is not confirmed again for 7 days.
- `imprecise`: the literal also matches other messages, so its history says nothing about this one.
  Treat it like `old` (into `rejected`) and count it in `dropped_signatures`.
- `error`: a call failed: it goes to `carried`, and the next run tries again.

## Plan rules
The plan is one object; keep exactly these fields (a plan over 16 KB is not kept, and the next run
starts from the previous one):
```
{"v": 1,
 "pending":  {"<ns>": [{"k": "<key>", "a": "<app>", "l": "<literal>", "p": "<pattern, first 100 chars>", "n": <today>, "first": "<first_seen>", "d": [<the 9 daily counts>]}]},
 "carried":  {"<ns>": ["<key>", ...]},
 "rejected": {"<ns>": {"<key>": "<date rejected>"}},
 "reported": {"<ns>": [{"k": "<key>", "also": ["<key>"], "t": "<finding target>", "ti": "<finding title>", "s": "<severity>", "pr": "<pull request url or empty>", "nx": "<next>", "first": "<first_seen>", "n": <last count>, "quiet": 0, "cleared": false, "ex": 1,
                        "fx": {"r": "<owner/name>", "w": "<file:line>", "c": "<cause, under 300 characters>", "tries": 0, "on": "<date last asked>"}}]}}
```
`fx` is set only while a fix pull request is still to be asked for (it was capped, or its run
failed or is still running); leave it out otherwise. `ex` is set only while the error has no cause
yet: how many runs looked for one. At 3 it is not looked for again.
Caps per namespace: `pending` 8, `carried` 10, `rejected` 40, `reported` 20. `also` holds the other
keys of a same-cause error (usually empty). When `pending` is full, a new `new` verdict goes to
`carried` and is confirmed again on a later run. When `carried` is over 10, keep the 10 with the
most lines today; the rest leave the plan.

- **skip** for `scan_errors` = every key in `pending`, `reported` (with `also`) and `rejected`
  (rejected entries older than 7 days are dropped first). **watch** = the keys in `reported`, with
  `also`; an entry's count is the sum over its keys. **unexplained** = the `k` of each `reported` entry
  with no cause yet: `nx` = `review`, no `pr`, no `fx`, not `cleared`, `ex` missing or under 3.
- Confirm at most 6 candidates per namespace per run: the `carried` keys that are still candidates
  first, then the biggest. A candidate you did not confirm goes to `carried`; a carried key that is
  no longer a candidate leaves `carried`.
- A `pending` entry waits to be explained. One that waits more than 7 days past `first` leaves the
  plan and counts in `dropped_signatures`: name it in the summary.
- `reported` holds the errors you wrote a finding for. When it has 20 entries, a `cleared` entry
  makes room first; otherwise the new error stays in `pending` and the summary says "waiting for
  room". Never drop an entry whose error is still logged.

## Reported errors, each run with a good scan
For each `reported` entry:
- `cleared` is set: list its target in `checked` with no finding, once, then drop the entry.
- `watch[key] > 0`: re-state its finding with today's count as `value` and a fresh `detail`; set
  `n` to it and `quiet` to 0. Take `target`, `title`, `severity`, `link` (`pr`), `state` (`planned`
  when `pr` is set, else `open`) and `next` from the entry, so the finding keeps what was written
  when it was explained.
- `watch[key] == 0`: add 1 to `quiet`. Re-state its finding while `quiet` is under 3. At 3, set
  `cleared`: the error stopped.

When the scan was `partial`, failed, `unsupported`, `short_retention` or `too_varied`, re-state
every reported finding with its last count (`n`) as `value` and a `detail` saying today's count
could not be read, and do not change `quiet`.
