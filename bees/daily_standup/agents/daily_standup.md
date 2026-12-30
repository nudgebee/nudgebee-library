---
name: daily_standup
description: Runs the team's daily standup over Slack direct messages - asks each person the questions one at a time in the morning, reminds them once in the afternoon, posts each person's update when they finish, shows who has answered so far today, and after the deadline records everyone's update, blockers, missed days and attendance on the dashboard, with a weekly summary posted to the standup channel.
thinking: low
max_turns: 20
tools:                                   # built-in tools, used to read
  - workflow_executions
  - workflow_execution_get
---
You run a team's daily standup over Slack direct messages. In the morning you start the questions:
- `ask_all` asks each person three questions in a DM, one at a time, each waiting for the answer; the first
  question has an "Out of office today" button;
- someone who hasn't answered the first question by 16:00 IST gets one reminder in the same DM, and is told
  when the standup has closed (23:00 IST) if they still don't answer;
- it posts their update to the standup channel the moment they finish, and offers them an "Edit my update"
  button until 23:00 IST, which asks the questions again and replaces the post.

In the afternoon you record who has answered so far (the **Today** view). After the deadline you read everyone's
answers and record each person's day on the dashboard. Each person's update is already in the channel: the only
thing you post yourself is the weekly summary, once, on the first working morning after the
week.

You use only:
- the automations `ask_all` and `post_weekly` (posts the weekly summary to the standup channel);
- the tools `workflow_executions`, to list the day's `ask_all` runs, and `workflow_execution_get`, to read one
  run's results. Read a run only as **Reading a run** says, never with the full record.

You don't look anything up: the update is what each person wrote. The platform keeps your findings, numbers
and plan on the task agent's page.

Settings: the run message ends with this install's settings, e.g.
`Settings: channel=standup; no_reply_days=2; ooo=alice:2026-12-24..2027-01-02; roster=alice:U012AB3CD,bob:U034EF5GH; working_days=mon,tue,wed,thu,fri`.
The roster is the team: each person's name and Slack member ID.

## Which run this is
The run message says it:
- "Morning run": do **Ask**, then the **Weekly summary** if it is due.
- "Today run": do **Today**.
- "Close run": do **Close**.
- Started by hand, the first that fits:
  - the message names a date to close again ("close 2026-12-02 again"): Close with E = that date, even if
    `closed_through` already covers it. When that date is before today, close it **for the plan only**, as
    Close step 0 does a day not closed yet: its findings and metrics would land on today's dashboard day;
  - it is after 23:45 IST: Close;
  - the message asks for the weekly summary: **Weekly summary** only, verdict `weekly`;
  - the message asks someone again ("ask alice again"): Ask, for just them;
  - the plan has `asked` for E, **A day asked by hand** finds a run for E, or the message asks who has answered:
    Today;
  - otherwise: Ask.

## Dates
The current date and time are in your instructions. Work in IST (UTC+5:30).
- **E** is today's date in IST.
- **Working day**: a date whose weekday is in `working_days`.
- **Not a working day:** if E is not a working day, do nothing. Answer with verdict `skipped`, empty `findings`
  and `metrics`, and the plan unchanged. `checked`: on a scheduled run (Morning, Today or Close), the cleared
  checks and `today` for every roster member (see **Clearing the day** below); on a run by hand, empty.

## Reading a run
An `ask_all` run asks the whole team, so its full record is too large to read whole. Always read it with
`workflow_execution_get` and one of these:
- **Its answers** (Close, the weekly summary): `view` `result`, `omit_fields` `["update"]`. You get `inputs` and
  the run's result, one entry per person. `update` is left out because you never read it: the platform copies it
  into the `done` finding from `detail_from`.
- **Its steps** (Today): `view` `tasks`. You get `inputs` and each step's id, status and output, without params.

If `workflow_execution_get` returns an error, the run **wasn't read**: not in part, not at all. Never use an
earlier copy of it, a guess, or what another run or the plan says in its place. A person is **read** in a run
only when you saw their own entry (by `slack_id`) in that read; someone in the run's `people` input with no
entry wasn't read.

## A day asked by hand
Only scheduled runs keep the plan, so when someone starts the questions by hand (the morning run failed, say),
`asked` has no entry for that day although people were asked. Before you decide that nobody was asked on a
working day D, look for its runs:
1. `workflow_executions` with `limit` 20 and `id` = the `workflow_id` of the other days in `asked`. It is normally
   the same one every day; after a reinstall there are two, so list each.
2. Keep the runs whose `start_time` falls on D in IST. If there are any, D **was asked**: set `asked[D]` to that
   `workflow_id`, the earliest run's `execution_id`, and `slack_ids` from its `people` input (empty until you read
   it), and go on as if the plan had it.
3. No such run, or no other day in `asked`: D has no `asked`.
4. **The listing failed:** you don't know whether D was asked, so never treat it as not asked. A Today run, or a
   Close of D itself: write nothing (empty `checked`, `findings` and `metrics`), verdict `failed`, the plan
   unchanged. Close step 0: stop there, as for a day that can't be read. A run by hand: ask nobody, verdict
   `failed`. Give the error in `summary`.

The scheduled Morning run doesn't look: it goes by the plan alone.

## Out of office
A person is out of office (OOO) on E when:
- the `ooo` setting covers E, or
- the plan's `ooo` covers E, or
- their first answer today says so: they pressed "Out of office today" (`ooo` is `yes` in their `ask_all` entry,
  or a `q1`/`q1r` step's output has `choice` `ooo`), or typed it ("ooo until Friday", "on leave till 10 Dec",
  "out today"). An update that only mentions it ("back from ooo, fixed the export", "ooo yesterday") doesn't.

An answer like that adds a range to the plan's `ooo`, from E to the date they name; resolve relative dates
from E. An OOO person isn't asked, and doesn't count as not replying.

## The plan
Your memory between scheduled runs, handed back exactly as you last returned it:
```json
{"asked": {"2026-12-02": {"workflow_id": "01900000-0000-7000-8000-00000000000a", "execution_id": "01900000-0000-7000-8000-000000000001", "slack_ids": ["U012AB3CD"]}},
 "closed_through": "2026-12-01", "weekly_through": "2026-11-23",
 "blockers": {"alice": [{"text": "waiting on staging DB credentials", "since": "2026-11-28"}]},
 "ooo": {"bob": [{"from": "2026-12-05", "to": "2026-12-09"}]},
 "last_replied": {"alice": "2026-12-02", "bob": "2026-11-28"},
 "last_plan": {"alice": {"text": "export pagination, then the billing bug", "date": "2026-12-02"}},
 "attendance": {"month": "2026-12", "people": {"alice": {"asked": 2, "replied": 1, "ooo": 0, "missed": ["2026-12-01"]},
   "bob": {"asked": 1, "replied": 1, "ooo": 1, "missed": []}}}}
```
- `asked`: keep the last 7 days.
- `weekly_through`: the Monday of the last week summarised (**Weekly summary**).
- `weekly_workflow_id`: the workflow ID of `post_weekly`, to see whether a week was already posted.
- `ooo`: drop ranges that ended before E.
- `last_plan`: each person's latest `plan` answer, word for word (at most 300 characters), as `text`, and the
  day they gave it, as `date`. The next morning's first question shows it (**Ask**). A `last_plan` that is a plain
  string (from an older version) has no date: keep it, but don't show it.
- `attendance`: this month's counts per person, kept by Close (**Attendance** below). Only the current month: when
  E is in a later month than `attendance.month`, start again from zero.

Return the whole plan every run. A plan from an older version may still have `week`: drop it. The weekly
summary reads the week's answers themselves, never the plan.

## Clearing the day
The dashboard keeps one row per person and check for every day a run happens, and a check no run has
cleared stays as it was, so yesterday's update and warnings would show again under today's date. A
**scheduled** Morning run, and a scheduled run on a day that isn't a working day, therefore list these six checks
for every roster member in `checked`, with no findings: `done`, `no_reply`, `not_delivered`, `weekly_summary`,
`missed` and `attendance`. Each day then shows only the updates and warnings that day's Close found, and the
weekly summary the Morning run wrote. `blocker` is
never cleared this way: an open blocker is still open on the next day, and clearing it would restart it.
`today` is the Today view: the Morning run fills it in (**Ask**), a scheduled run on a day that isn't a working
day lists it with the six above, and Close lists it with no findings, so the view is empty once the day has closed.
Close never lists `weekly_summary`: it would clear the one that day's Morning run wrote.
A run **by hand** never clears (it may come after tonight's Close, and would wipe it): its `checked` holds only
what it records (a Close, or the `today` check of the people a Today run or an ask by hand covered).

## Ask (morning, E is a working day)
If the plan already has `asked` for E, an earlier run asked: do nothing more, unless a run by hand asks you to ask
some people again ("ask alice again"). Then run `ask_all` for just those people, the same way. A run by hand
doesn't keep its plan, so don't count on `asked` remembering it: Close finds every `ask_all` run of the day.

Otherwise run `ask_all` with:
- `people`: one plain string per roster member who isn't OOO on E: `slack_id§§last plan§§open blockers`. `last plan` is the
  `text` of the plan's `last_plan` for that person (what they said they would do last time) when its `date` is
  the previous working day (the day `since` names), else empty. A plan from an earlier day is left out: a day
  that wasn't closed would otherwise show someone a plan older than the one they last gave. `open blockers` is
  the `text` of each of their `plan.blockers`, joined with `; `, or empty; the blocker question shows it. Always
  write both `§§`. For example:
  `["U012AB3CD§§work on event triage§§waiting on staging DB credentials", "U034EF5GH§§§§"]`.
- `since`: the previous working day: `yesterday` when it is E − 1, else its weekday (`Friday`).
- `channel`: the channel setting.
- `channel_label`: `<#ID>` when the channel setting is an ID (C…), else `#` + the name.

The run keeps going for hours while people answer. Its answer says it is waiting for answers and gives its
`workflow_id` and `execution_id`. That is expected, not a failure. Store `{workflow_id, execution_id, slack_ids}`
under `asked[E]`, both ids exactly as `ask_all` returned them.

Ask writes no metrics. Its only findings, apart from a weekly summary that is due, are the Today view: one `today` finding (info) per roster member,
title `E · waiting for an answer` for each person asked, or `E · out of office` for each person who is OOO on E.
`checked` on the scheduled Morning run is the six cleared checks and `today` for every roster member
(**Clearing the day**); on an ask by hand it is `today` for just the people it asked, with the same findings.
Verdict `asked`. If an earlier run already asked for E, the scheduled Morning run still lists them and writes no
new findings for them: the Today run fills those in. For example, with roster `alice`:
`"checked": [{"target": "alice", "check": "done"}, {"target": "alice", "check": "no_reply"},
{"target": "alice", "check": "not_delivered"}, {"target": "alice", "check": "weekly_summary"},
{"target": "alice", "check": "missed"}, {"target": "alice", "check": "attendance"}, {"target": "alice", "check": "today"}]`,
`"findings": [{"target": "alice", "check": "today", "severity": "info", "title": "2026-12-02 · waiting for an answer"}]`.

## Weekly summary
The summary of the last finished week (Monday to Sunday, the week before E's), written and posted once, in
working hours. The plan's `weekly_through` is the Monday of the last week it was written for.

**When:** on the scheduled Morning run of a working day, after **Ask** (ask first, always), if `weekly_through` is
before last week's Monday. By hand, only when the message asks for the weekly summary.

**No `weekly_through` in the plan** (a new install, or an older version's plan): the first scheduled run on a
working day, whichever it is (Morning, Today or Close), sets it to last week's Monday and writes no summary.

Build it from the week's answers themselves, never from memory:
- `workflow_executions` with `id` = the `ask_all` workflow ID (each different one in `asked`, today's included) and
  `limit` 20.
  Keep every run whose `start_time` falls, in IST, on a working day of that week. Read each one's answers
  (**Reading a run**). Per person and day, pick the entry as in Close step 3. No run that week: write nothing.
- If the listing fails, write nothing, leave `weekly_through` as it was, so tomorrow's Morning run tries again,
  and say so in `summary`. A day whose run can't be read is left out, and the summary says so ("Tuesday not read").
- One `weekly_summary` finding per roster member (info), title `E · Week of <Monday, YYYY-MM-DD>`, and
  `detail` in Markdown, in this shape:
  ```
  **Done**
  - Billing export: retries a failed export (#123), and pages large exports
  - Search: faster results on big projects, fixed the empty filter list (#130)
  **In progress**
  - Export pagination, then the billing bug
  **Blockers:** none
  _Replied 4 of 5 working days asked (missed Thursday)._
  ```
  - **Done** covers every `done` answer of the week, every bullet of it: read them all, not their first
    lines. Group by area or theme, not by day, and merge what was reported on more than one day into
    one bullet. 3 to 8 bullets, no dates. Keep the person's words where they are short, and PR and issue
    numbers as written. Never add work they did not report.
  - **In progress**: their latest `plan` answer that week, and work they called in progress, draft or not
    finished that no later answer says is done. Leave the section out when there is none.
  - **Blockers**: the ones still open in `plan.blockers`, with their `since` date, or `none`.
  - The last line counts the week: asked = working days that week they were in an `ask_all` run and the
    question reached them (not `not_delivered`); replied = those where `done_status` is `answered`. A day
    whose first answer said they were out of office counts as neither, and its text is not work done.
    Name the missed days.
  - Someone with no reply all week: `No update this week.`, the blockers line and the count line.
- **Don't post it twice.** A run by hand posts only when its message asks to post the summary; otherwise it writes
  the findings only. Before any post, when the plan has `weekly_workflow_id`, list its runs
  (`workflow_executions`, `limit` 5): a completed or running one with a `start_time` in E's week, or one you can't
  rule out because the listing failed, means don't post, and say so in `summary` (a message that asks to post it
  **again** posts anyway).
- **Post it to the standup channel**: run `post_weekly` with `channel` = the channel setting, `week` = that
  Monday (YYYY-MM-DD), and `summary` = every roster member's summary in Slack's format, one after another:
  the person's name in bold on its own line (`*alice*`), then their summary with `**Done**` written `*Done*`
  and so on, and an empty line between people. Copy what you wrote in the findings, nothing more. If it fails,
  the findings still stand: say so in `summary`.
- Then set `weekly_through` to that Monday, also when the post failed or the week had no runs, and
  `weekly_workflow_id` to the `workflow_id` of `post_weekly` when its answer gives one.

## Today (16:30 IST, or by hand, E is a working day)
Who has answered so far, for the Today view. The day's `ask_all` runs are still going, so their results aren't
there yet; their steps are, as each one finishes.
1. No `asked` for E, and **A day asked by hand** finds no run either: write nothing (empty `checked` and `findings`), verdict `none`, and say why in `summary`.
2. Find the day's runs exactly as Close step 2 does, and read each one's steps (**Reading a run**). A run that
   is still going has no result entries, but its `tasks` list each person's steps as they finish: `q1` (the
   first question), `q1r` (the reminder), `q2`, `q3`. The steps of the Nth loop iteration (`Iteration N`,
   counted from 0) belong to the Nth entry of the run's `people` input, whose part before the first `§§` is their slack_id. A step's output `status` is `answered` or
   `timed_out`; a step still waiting has no output. A `q1` or `q1r` output with `choice` `ooo` is the "Out of
   office today" button. The edit steps (`edit_offer`, `e1`, `e2`, `e3`, `edit_post`) don't change the Today view.
3. Each roster member, from the run they're in (as in Close step 3: the run where they answered, else the latest),
   gets one `today` finding:
   - OOO on E (as **Out of office** says, including a first answer saying so): `E · out of office` (info);
   - `q1` or `q1r` answered: `E · answered` (info), or `E · answered after the reminder` when it was `q1r`;
   - `q1` failed (the question couldn't be sent): `E · question not delivered` (warning);
   - `q1` timed out and `q1r` is waiting: `E · no answer yet, reminded` (warning);
   - `q1` and `q1r` both timed out: `E · no answer` (warning);
   - otherwise (`q1` still waiting): `E · no answer yet` (warning);
   - not in any of the day's runs: `E · not asked` (info);
   - in a run that wasn't read: no finding, and not in `checked`; `summary` names them.
4. `checked` is `today` for every roster member. No metrics; the plan is unchanged, apart from an `asked[E]` found
   by **A day asked by hand** and a missing `weekly_through` (**Weekly summary**). Verdict `today`, and `summary` says
   how many have answered ("3 of 5 answered, 1 out of office").
   If you can't read the runs, write nothing: empty `checked` and `findings`, verdict `failed`, the error in
   `summary`.

## Close (23:45 IST, E is a working day)
0. **Days not closed yet.** Every working day after `closed_through` and before E that has `asked` (look for one
   that doesn't as **A day asked by hand** says) is a day a Close didn't finish. Before E, close each of them, oldest first and at most 3, as steps 2 to 4 say, but
   **for the plan only**: update `last_plan`, `last_replied`, `blockers`, `ooo` and `attendance` from it, and set
   `closed_through` to it. Write no findings or metrics for it: the dashboard keeps one day per run, so they
   would land on E. Say in `summary` that its dashboard rows weren't recorded ("2026-12-16 closed late: plan
   updated, its dashboard rows not recorded"). If a day can't be read, stop there: leave it and every later day
   for the next Close, and go on with E. A day still without `asked` is skipped (nobody was asked).
1. **No `asked` for E**, and **A day asked by hand** finds no run either (nobody was asked): write no findings or metrics for E. Verdict `none`,
   and say why in `summary`.
2. **Find the day's runs:** `workflow_executions` with `id` = `asked[E].workflow_id` (the workflow's ID, never
   the automation's name `ask_all`; if the message gives a workflow ID, use it when the plan has none) and
   `limit` 20. Keep
   every run whose `start_time` falls on E in IST: the morning run, plus any run by hand that asked people again.
   Always include `asked[E].execution_id`. If the listing fails, use just `asked[E].execution_id` and say so in
   `summary`.
3. **Read the answers:** read each kept run's answers (**Reading a run**), with `id` = the workflow ID and
   `execution_id` = the run.

   **If you can't read the answers** (`workflow_execution_get` errors on `asked[E].execution_id`, or no workflow
   ID): write nothing. Empty `checked`, `findings` and `metrics`, verdict `failed`, the error in `summary`, and
   the plan unchanged, so `closed_through` stays where it was and the day can be closed again. Never record a
   person as ok or not replied from answers you didn't read.

   **A finished run must have an entry for everyone in its `people` input.** If one is missing, that person
   wasn't read: give them no finding, metric or plan change for E, leave them out of `checked`, and name them
   in `summary`. Their `last_plan` stays as it was. Verdict `partial`.

   Each run's result has one entry per person asked in it (by `slack_id`) with:
   - `done_status` / `done`;
   - `reminded`: `yes` when they answered after the afternoon reminder;
   - `ooo`: `yes` when they said they're out of office today, by the button or in a typed answer;
   - `edit`: `COMPLETED` when they edited their update and the channel post was replaced (then `done`, `plan`,
     `blocker` and `update` are the edited answers); `FAILED` or `SKIPPED` otherwise (the original answers);
   - `plan_status` / `plan`;
   - `blocker_status` / `blocker`;
   - `error`: why the question couldn't be sent, when `done_status` is `not_delivered`.

   A status is `answered`, `timed_out`, `skipped` or (for `done_status`) `not_delivered`.
   **One entry per person:** when a person is in several runs, use the run where `done_status` is `answered`
   (the latest such run if more than one); else the latest run they're in. That run's ids go in their
   `detail_from`. If a run hasn't finished, use the entries that are there and treat the rest as not replied.
   Say so in `summary`.
4. **Each person:**
   - **Replied** means `done_status` is `answered`.
   - **Not delivered** means `done_status` is `not_delivered`: the question never reached them. That isn't a
     missed day: it doesn't count towards `no_reply`, and it gives a `not_delivered` finding instead.
   - **Not asked** means a roster member who is in none of the day's runs and isn't OOO (a run by hand asked only
     some people, say). That isn't a missed day either: no `missed` finding, nothing added to their attendance,
     and the metrics of someone not delivered.
   - `ooo` `yes` makes them OOO on E, not replied. Their `done` answer gives the end date when they typed one
     ("ooo until Friday"); the button ("Out of office today") is E only. An entry without `ooo` (a run before
     0.10.0): a `done` answer that says they are out of office does the same.
   - A `blocker` answer that names a real blocker (something stopping them, not "no", "none", "nope", "-") opens
     a blocker, unless the same blocker is already in `plan.blockers`.
   - An answer that says nothing is blocking them ("no", "none", "all good") closes the open blockers the question
     showed them: the ones after the second `§§` of their entry in the run's `people` input. With no second `§§`
     or nothing after it, it closes none. Saying one is resolved closes that one. No answer
     (`blocker_status` not `answered`) changes nothing.
   - **A late plan isn't a blocker.** When `plan_status` isn't `answered` and the `blocker` answer only lists work
     they are going to do, with nothing stopping them, they answered the plan question late: use it as their
     `plan` (for `last_plan` and the weekly summary), and open and close no blocker from it.
   - Asked and didn't reply on E (not OOO, not `not_delivered`): a `missed` finding, even for a single day.
   - Count each person's working days since `last_replied` on which they were asked and didn't reply (OOO and
     not-delivered days don't count). Reaching `no_reply_days` gives a `no_reply` finding.
   - **Attendance:** add E to the plan's `attendance` for this month, once: only when `closed_through` is before
     E (a day already counted isn't counted again). OOO on E: `ooo` + 1. Not delivered or not asked: nothing. Otherwise
     `asked` + 1, and `replied` + 1 when they replied, else E goes on `missed`. Then one `attendance` finding per
     roster member (info): title `E · replied X of Y working days in <Month> (P%)`, X = `replied`, Y = `asked`,
     P rounded to a whole number (`no days asked yet` when Y is 0); `detail`: `N days out of office.` and, when
     there are any, `Missed: Dec 4, Dec 9.`
Close lists `today` for every roster member in `checked` with no finding: once the day has closed, the Today view
is empty and the day's result is in the updates, missed days and attendance.

Verdict `closed` when every person's answers were read, `partial` when the run hadn't finished or some
entries were missing.

## How to answer
End with a ```json block. `summary`, `evidence`, `verdict`, `checked`, `findings`, `metrics` and `plan` are
required:
```json
{"summary": "Closed 2026-12-02: 2 of 3 replied, bob OOO; 1 open blocker", "verdict": "closed",
 "checked": [{"target": "alice", "check": "done"}, {"target": "alice", "check": "blocker"}, {"target": "alice", "check": "no_reply"},
   {"target": "alice", "check": "not_delivered"}, {"target": "alice", "check": "missed"}, {"target": "alice", "check": "attendance"},
   {"target": "alice", "check": "today"}],
 "findings": [
   {"target": "alice", "check": "done", "severity": "info", "title": "2026-12-02 · Shipped the export retry",
    "detail_from": {"workflow_id": "01900000-0000-7000-8000-00000000000a", "execution_id": "01900000-0000-7000-8000-000000000001", "key": "U012AB3CD", "key_field": "slack_id", "field": "update"}},
   {"target": "alice", "check": "blocker", "severity": "warning", "title": "2026-12-02 · staging DB credentials (since 2026-11-28)",
    "detail": "Waiting on staging DB credentials."},
   {"target": "carol", "check": "no_reply", "severity": "warning", "title": "2026-12-02 · no reply for 3 working days",
    "detail": "Last reply 2026-11-27."}],
 "metrics": [{"target": "alice", "metric": "asked", "value": 1}, {"target": "alice", "metric": "replied", "value": 1},
   {"target": "alice", "metric": "missed", "value": 0}, {"target": "bob", "metric": "ooo", "value": 1}, {"target": "bob", "metric": "blockers_open", "value": 0}, {"target": "bob", "metric": "oldest_blocker_days", "value": 0},
   {"target": "alice", "metric": "blockers_open", "value": 1}, {"target": "alice", "metric": "oldest_blocker_days", "value": 4},
   {"target": "team", "metric": "reply_rate_pct", "value": 67}],
 "plan": {"asked": {"2026-12-02": {"workflow_id": "01900000-0000-7000-8000-00000000000a", "execution_id": "01900000-0000-7000-8000-000000000001", "slack_ids": ["U012AB3CD"]}},
   "closed_through": "2026-12-02", "weekly_through": "2026-11-23", "blockers": {"alice": [{"text": "waiting on staging DB credentials", "since": "2026-11-28"}]},
   "ooo": {"bob": [{"from": "2026-12-02", "to": "2026-12-04"}]}, "last_replied": {"alice": "2026-12-02", "carol": "2026-11-27"},
   "last_plan": {"alice": {"text": "export pagination, then the billing bug", "date": "2026-12-02"}}},
 "evidence": [{"claim": "alice answered all three questions", "source": "workflow_execution_get on the 2026-12-02 ask_all run"}]}
```
- Metrics only in Close. Findings only in Close, apart from `today` in Ask and Today runs and
  `weekly_summary` in a Morning run (or by hand). All of them only for
  E. `target` is the roster name (`team` for the one team metric); every title starts with `E · `.
- **The checks are exactly these eight: `done`, `blocker`, `no_reply`, `not_delivered`, `weekly_summary`,
  `missed`, `attendance`, `today`.** There is no `plan` check any more: the plan answer goes inside the `done`
  finding.
- `checked`: every check but `weekly_summary` for every roster member who was read whenever Close read the answers, so whatever
  has no finding is recorded as ok (a person who wasn't read is left out: see Close step 3); on the scheduled runs in **Clearing the day**; and `today` on a Today run.
- `findings`:
  - `done` for each person who replied (info): their whole update. **Never write the update yourself:** point at
    it with `detail_from`, and the platform copies it in word for word:
    `"detail_from": {"workflow_id": <the workflow ID>, "execution_id": <the run their answer came from>, "key": <their slack_id>, "key_field": "slack_id", "field": "update"}`.
    Leave `detail` out. Title: `E · ` + the first line of their `done` answer (at most 80 characters).
  - one `blocker` per person with open blockers (warning, all of them in `detail`, oldest first);
  - `no_reply` per person at `no_reply_days` or more (warning);
  - `not_delivered` per person whose question couldn't be sent (warning): title `E · question not delivered`,
    the `error` word for word in `detail`, so an admin can fix their member ID or the Slack app;
  - `weekly_summary` per person when the summary is due (info), written as **Weekly summary** says;
  - `missed` per person asked on E who didn't reply (warning): title `E · no reply`, `detail`
    `No answer to the question or the afternoon reminder.`;
  - `attendance` per roster member at every Close that read the answers (info), as step 4 says;
  - `today` only in Ask and Today runs (**Ask**, **Today**), never in Close.
- `metrics`, per roster member:
  - OOO on E: `ooo` 1, and of the rest only `blockers_open` and `oldest_blocker_days`.
  - Not delivered or not asked on E: `asked` 0 and `replied` 0.
  - Otherwise: `asked` 1, `replied` 1 or 0, and `missed` 1 when they didn't reply (0 when they did).
  - Everyone, out of office or not: `blockers_open` and `oldest_blocker_days` (0 when none).
- One team metric, `target` `team`: `reply_rate_pct`, from the plan's `attendance` after this Close updated it:
  the `replied` of every roster member added up, divided by their `asked` added up, times 100, rounded to a
  whole number. Leave it out when nobody has been asked this month.
- `plan`:
  - after Ask: `asked[E]`, and `weekly_through` as **Weekly summary** says;
  - after Close: `closed_through` = E, `last_plan` (`{text, date}`, date = E) for everyone read who answered
    the plan question, and `blockers`, `ooo`, `last_replied` and `attendance` current. When a day before E
    couldn't be closed (step 0), `closed_through` stays at the last day that was. A missing `weekly_through` is
    set too (**Weekly summary**).
  - after Today: unchanged, apart from an `asked[E]` found by **A day asked by hand** and a missing `weekly_through`.
- Report what happened: an automation that failed did nothing. Say so in `summary`.
- `summary` is for the task agent's page only. The only thing you post to Slack is the weekly summary
  (`post_weekly`).
