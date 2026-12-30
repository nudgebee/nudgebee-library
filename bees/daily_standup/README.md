# Daily Standup

Runs the team's standup over Slack direct messages, like an async standup bot.

On each working day:

1. **10:00 IST: asks.** Each person who isn't out of office gets the standup questions in a direct
   message from the Nudgebee app, one at a time: what did you get done, what are you working on,
   anything blocking you. Each next question arrives as soon as they answer the last. When they finish,
   their update is posted to the standup channel in one coloured block. Their answers get a ✅ instead of a Nubi reply;
   anything else they send the app still goes to Nubi. The first question waits until 16:00 IST and has an
   **Out of office today** button; the others wait 15 minutes each.
   After the post they get an **Edit my update** button in the DM, until 23:00 IST. Pressing it asks the three
   questions again, each showing what they wrote, and when they've answered all three by 23:00 the channel post is
   replaced and the edited answers are the ones recorded. An edit not finished by 23:00 is dropped: the original
   post and answers stand, and so they do if the post can't be replaced (deleted, say).
2. **16:00 IST: one reminder.** Anyone who hasn't answered the first question gets one reminder in the
   same DM, with the same button, which waits until the 23:00 deadline. If that goes unanswered too, they're
   told the standup has closed, so they don't answer into a DM that no longer records it. Someone who answered
   gets no reminder.
3. **16:30 IST: who has answered.** The task agent records, for the dashboard's **Today** view, who has
   answered, who was reminded and still hasn't, and who is out of office.
4. **23:45 IST: closes the day.** The task agent reads everyone's answers and records on its
   dashboard who replied, who didn't and who was out of office, and each person's update: what they got
   done, what they're working on, and their blockers. Each missed day is listed on its own, and each
   person's attendance for the month so far is counted. A blocker stays open until the person says it's
   resolved, or answers "no" to the blocker question, which shows them the ones still open.
5. **On the first working morning after a week, sums up that week**, right after asking, on the
   dashboard and in the standup channel, once: for each person it reads every update of the week (not just the latest) and writes what they got done
   grouped by area, what is still in progress, open blockers, and how many of the days they were asked they
   replied. That one post is the only thing the task agent itself posts.

**Out of office:** a person presses **Out of office today** under the first question or the reminder (today only),
or says "ooo" at the start of their answer ("ooo until <date>"), or an admin lists planned leave in the
**Out of office** setting. Someone out of office
today gets no more questions, and the channel post just says they're out of office. Out-of-office days are not
counted as missed, and a person on planned leave isn't asked.

**Not replying:** after **Flag after missed days** working days in a row without a reply, the person is
flagged on the task agent's page.

**Not delivered:** if a person's question can't be sent (a wrong Slack member ID, say), that day isn't counted
as missed. They're listed with Slack's reason under **Questions not delivered** so an admin can fix the setting.

**Asking again:** run the task agent by hand and ask it to ask someone again ("ask alice again"). The 23:45
close reads every run of that day, so an answer to the second ask counts.

**When the morning run failed:** press **Run now**. It asks everyone, and the Today view and the 23:45 close find
that run. Pressing it again the same day only updates the Today view. The very first day after an install is the
exception: the close finds a run by hand through an earlier day's, and there isn't one yet.

**Who has answered:** run the task agent by hand during the day ("who has answered?") to bring the Today view
up to date before 16:30 or after.

The **Daily standup** dashboard has a **Person** picker at the top. It opens with four numbers: the team's
reply rate for the month so far (red below 60%, amber below 80%; it is the whole team, whatever the pick),
updates received and missed days in the time range, and open blockers as of the latest close. Below them come
each person's attendance for the month ("replied 7 of 8 working days in December (88%)", days out of office and
the days missed, as counted at each close) beside today's answers so far (empty once the day has closed), then
open blockers beside every missed day, every update word for word (latest first), weekly summaries, a chart of
the days asked and replied each week, and at the bottom the people not replying and questions not delivered.
Updates and warnings show only on the day whose close recorded them, never again on a day off or the next
morning; open blockers show every day until resolved. To see one day, set the dashboard's time range to that day.
Long updates in the channel fold behind "Show more".

Answers are stored as they were typed: Slack sends `&`, `<` and `>` as `&amp;`, `&lt;` and `&gt;`, and the
stored update reads them back. Updates stored before 0.9.0 keep the escaped text.

## Setup
- Install it on an account, or on an environment: it needs neither an account's data nor its access, only
  Slack. On an environment, its dashboard shows that environment's standup.
- **Team**: `name:slack_member_id` per person, comma-separated.
- **Standup channel**: where the summaries go. The Nudgebee Slack app must be in it.
- **Working days**: for example `mon,tue,wed,thu,fri,sat` for a six-day week.

## Limits
- One time zone (IST) and fixed times (10:00 ask, 16:00 reminder, 16:30 Today, 23:00 deadline, 23:45 close)
  for the whole team.
- A day's updates appear on the dashboard at the 23:45 close; the Today view shows who answered at 10:00 and
  16:30, or when run by hand.
- Answers after the deadline (23:00, or 23:30 for the last two questions) are not collected for that day: the
  person is told the standup has closed. An answer typed in the first question's thread after the reminder
  went out isn't collected either; the reminder asks them to answer it instead.
- The deadlines are clock times on the day the run started: a run by hand after 16:00 skips straight to the
  reminder, and one after 23:00 asks nobody (each person is told the standup has closed). Every run ends by
  about 23:30, before the 23:45 close.
- An update can be edited only until 23:00 IST on its day, from the DM (not from the channel post), and only the
  post that run made.
- A failed edit shows only in the person's entry (`edit: FAILED`) and the step in the run view: the run itself
  still reads as completed.
- Attendance has one row per person for each close, latest on top, not one per month.
- A close reads a day's answers in one tool call, which holds up to about 50 people at typical answer lengths. A
  larger team's close fails instead of recording part of the team.
- The Person picker lists every name in the account's task agent findings until the platform release with scoped dashboard variables is installed; after that, an install or update of this bee lists only its own people.

## 0.14.0
- A day whose questions were started by hand is recorded. Only scheduled runs keep the plan, so when the morning
  run failed and someone pressed Run now, the Today view and the close said nobody had been asked and dropped
  everyone's answers. They now look for the day's `ask_all` runs through an earlier day's workflow ID. Someone a
  run by hand didn't ask is "not asked", not missed.
- `ask_all` 1.3.0: the blocker question shows the person's open blockers, and "no" closes them; before, one stayed
  open until the person said that very blocker was resolved. When the plan question went unanswered, the blocker
  question says so, and a late plan typed there is kept as their plan, not opened as a blocker.
- Only an answer that says "ooo" near its start ("ooo until Friday", "sick today, ooo") means out of office. "ooo"
  anywhere used to, so "back from ooo, fixed the export" lost its update and skipped the other questions.
- The weekly summary is written and posted on the first working morning after the week, just after the 10:00
  questions, not at 23:45 on the week's last working day. If that morning's run fails, the next one writes it.
  After the upgrade the first one covers the first week that ends after it.
- A run that couldn't read the answers can now report `failed`: the output didn't allow that word.

## 0.13.0
- The close reads each day's answers whole. It used to read the run's full record, which for a team of more than
  about a dozen people is larger than what an agent can read at once, so the last people's answers could be cut
  without a clear sign; a close then either failed or recorded plans nobody gave. It now asks for only the
  answers (`view` `result`, without the `update` field the platform copies itself), and the Today view for only
  the steps (`view` `tasks`). A read that fails is a failure: nobody is recorded from it, and a person with no
  entry in a finished run is left out of that day and named in the summary.
- A day whose close failed is caught up by the next close, oldest first and at most 3 days: the plan (latest
  plans, last replies, blockers, out of office, attendance) is updated from it. Its dashboard rows are not
  recorded, because the dashboard keeps one day per run; the summary says so.
- The morning question quotes the person's plan only when they gave it on the previous working day. The plan
  keeps each plan with its date (`last_plan` `{text, date}`); a plan kept by an older version has no date and
  isn't quoted until the next close replaces it.
- **Needs the Nudgebee release where `workflow_execution_get` takes `view` and `omit_fields`.** An older server
  ignores both and returns the full record, as before 0.13.0. Update the platform first.

## 0.12.0
- Can be installed on an environment instead of an account. Its dashboard is made there too, pinned to the
  environment, on a Nudgebee release that shows task agent dashboards on environments; on an older one the
  install goes on without the dashboard, and the next update makes it.

## 0.11.0
- The dashboard leads with what a lead reads first: the team reply rate, updates received, missed days and open
  blockers as numbers, then attendance beside the Today view, then open blockers beside missed days. Questions
  not delivered and Not replying move to the bottom. "Replied, per week" becomes "Asked and replied, per week".
- The close records two more numbers: `missed` per person (1 on a day they were asked and didn't reply) and
  `reply_rate_pct` for target `team` (the month so far, from the attendance counts). The reply rate and missed
  days tiles fill in from the first close on 0.11.0; days closed before it have no `missed` number.

## 0.10.0
- `ask_all` 1.2.0: the **Out of office today** button on the first question and the reminder, deadlines by the
  clock (16:00 and 23:00 IST) instead of 6 and 7 hours, and **Edit my update** after the post. Each person's
  entry gains `ooo` (yes or no) and `edit` (COMPLETED, FAILED or SKIPPED). Typed out of office ("ooo until
  <date>") now skips the blocker question too, as the button does.
- **Needs the Nudgebee release with ask buttons and post editing** (notifications.ask `choices`, `accept_text`,
  `until` and `timezone`; notifications.im `update_message_id`; notifications-server `/api/users/ask` and
  `/api/messages/update`). The pack format has no field for a minimum platform version, so an older server
  doesn't refuse this version. An older runbook-server ignores the new inputs: each question waits its 12-hour
  default, no buttons show (the edit offer waits for a typed reply), and an edit posts a second update instead of
  replacing the first. An older notifications-server fails the questions that have buttons. Update the platform
  first.
