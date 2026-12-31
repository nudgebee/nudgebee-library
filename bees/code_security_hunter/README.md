# Code Security Hunter

Reads the pull requests merged into your repositories the way a security reviewer would, and keeps one list of the flaws
still open:

1. Every 3 hours, lists what was merged into the default branch since the last run. Docs, tests, styles, lock files and
   dependency updates are left out, and the rest is ranked by risk: sign-in, permissions and tenants first, then code
   where a request reaches a database, a shell, a file or another server.
2. Has the code agent review the riskiest, 4 a run by default. It looks for the places most
   likely to be wrong, follows them to the check that should guard them, and checks each suspect on its own.
3. Reads what came back against the default branch. A flaw is listed only when it can say who could use it, with what
   input, which check is missing, and what they reach.
4. Lists each on its page with its severity, the place in the code and the fix, and opens a ticket for it if you chose a
   ticket project. Without one, **Create ticket** on the page opens it.
5. Reads an open flaw's code again when its file changes, closes it once the fix is in, and says so on the ticket it opened.

6. If you name **Deep-check areas**, probes one of them each run: has the code agent find that area's guard, run real inputs
   through it, and list only the ways past it that it proved by running. What it finds joins the same list of flaws.

7. If you turn on **Open fix pull requests**, has the code agent check each Critical or High flaw against the current code and
   open the smallest fix as a pull request, for you to review.

It never merges, and posts nothing on the pull requests it reads. Without step 7 it changes no code.

## Before installing
- It is installed on **one environment**, not on an account. The GitHub integration, the tracker and the model it uses must
  be ones that environment has.
- Link a GitHub integration that covers the repositories. It needs write access, because the code review step doesn't run
  without it, though a review writes nothing. Set **Its own commands on GitHub** to **Suggest only**
  under **Permissions**, so that its own commands can't even ask for a write. Reviews and fix pull requests still work: they are automations with their own switch.
- Choose who can see that environment: **its findings describe holes that are still open**, and so do its runs and their
  conversations. Use a private ticket project and a private Slack channel for the same reason. It opens no tickets in a
  public GitHub repository, nor when it can't check that. So when you limit its GitHub connection to some repositories, include
  the ticket project; with a GitLab ticket project, don't limit it. It can't check whether a GitLab project is public.
- **Limiting its GitHub connection to some repositories** works, with less to go on: it can't read files there, only merged
  pull requests. It sees a flaw fixed when the fix comes in a merged pull request that changes one of the flaw's files. A fix
  pushed straight to the branch, or made in another file or after the file was renamed, leaves the flaw open until a person dismisses it. It sees the
  300 most recently opened of the merged pull requests (600 when it has more than 6 hours to catch up on), so on a busy repository it can miss one that
  was open for days before it was merged.
- `max_reviews` is the cost control, and `max_prs_per_day` for fix pull requests. Their tokens come on top of the run's own
  budget, and a fix can cost more than a review.
- **Deep checks raise the level this task agent installs at.** Review and fix pull requests run at the **read** level (a
  review reads, a fix only proposes a pull request a person merges). A deep check hands the code agent a free-form task, so
  it runs at the **unrestricted** level, and naming any deep-check area installs the whole task agent there. Leave
  **Deep-check areas** empty to keep it at the read level.

## Tickets and Slack
All of it is off until you choose it.

| You want | Set |
|---|---|
| A ticket for every new flaw | Tracker and **Ticket project**, and **Open a ticket for a security flaw** on **Run automatically** |
| To approve each ticket in Slack | The same, with that permission on **Ask first** and an approval channel: the message has Approve and Reject |
| A Slack message when flaws appear or are fixed | **Report channel** |
| To open tickets yourself | Nothing: use **Create ticket** on the flaw |

- **Open tickets from** sets the lowest level that gets one, High by default. At most 5 are opened a run.
- With a GitHub connection limited to some repositories, a flaw gets its ticket once every later pull request that touched its
  files could be read, as one of them may have fixed it. Until then it is listed without one. When one of them is too long to read, no ticket
  is opened, and the flaw says so: use **Create ticket**.
- The approval message says how many tickets wait, not what they say; the Approvals page shows that. An approval expires (after
  4 hours unless your server says otherwise), and each flaw is asked for once. Missed it? Use **Create ticket**.
- A flaw with a ticket links to it instead of offering **Create ticket**. After an approval that takes until the next run, and
  only in a GitHub project: the task agent isn't told the answer, so it looks for the issue by its title. Until then, and
  always in Jira or GitLab, look in the tracker before you use **Create ticket**: it would open a second one.
- A ticket the task agent knows gets a comment when the flaw is fixed, in the project it was opened in. Changing **Ticket
  project** moves no tickets: only new flaws go to the new one.

## Fix pull requests
Off until you set **Open fix pull requests**. The permission **Open the fix pull request for a security flaw** on
**Run automatically** opens them on its own; on **Ask first**, a person approves each request first. A request nobody answers holds up the next one until it expires.

**To make sure none is ever opened, set that permission to Suggest only.** The setting is an instruction the task agent
follows; the permission is enforced by the platform. When you update from a version before 0.4.0 and the task agent is on **Run
automatically**, the new permission is too.

- One flaw a run, the most severe first, and **Fix pull requests a day** at most in one repository, 2 by default. Critical and
  High only. It asks before it reviews new changes, and the pull request is usually open by the next run, 3 hours later.
- **Review each one like any other change.** The code agent first checks that the flaw is real and still there, but it can be
  wrong. It never merges, and the task agent closes the flaw only once it reads the fix in the merged code.
- When the code agent finds the flaw already fixed, or not one, it opens nothing and the finding says why. The flaw stays on the
  list until the task agent sees the fix in the code itself, or you dismiss it.
- It links the flaw's ticket, unless that is an issue of another GitHub repository: the code agent can't commit with such a link yet.
- **It tries twice.** When the code agent fails, or nobody answers the request, it asks once more, then stops, and the finding
  says why.
- **Close a pull request to decline it.** The task agent won't open that fix again. The flaw stays listed, and can still show as
  **In review**: dismiss it too if you accept it.
- Only in private or internal repositories, as the pull request shows where a hole is that is still open. Never a change to CI configuration.

## Deep checks

The review in steps 1-3 reads only what was just merged, so it finds flaws a change brought in. A guard that was already
weak when it was written is not in any recent change, so the review never reaches it. **Deep-check areas** is for those.

- List the areas in your own words, one per line (or separated by `|`), for example `the SQL read-only guard` or `the kubectl read-only and
  secret-access checks`. Leave it empty and nothing is deep-checked.
- One area is checked each run, in turn. The code agent finds that area's guard, writes throwaway tests that run many
  inputs through it, and reports only the ways past it that an input actually proved. It opens no pull request and changes
  nothing; its tests are thrown away.
- What it finds becomes a flaw like any other: it is listed, gets a ticket if you chose a project, and gets a fix pull
  request if you turned those on.
- Point it at real boundaries (a read-only check, a tenant filter, a secret guard), not a whole service. The narrower the
  area, the deeper it goes. Each check costs model tokens on top of the run's own budget.
- A deep check is a second layer, not the fix. When it keeps finding ways past a guard, the lasting fix is usually a
  narrower permission at the real resource (a read-only database user, a role that can't read secrets), with the guard
  behind it.

## Your own rules
Put them in `.nudgebee/review/security.md` on the default branch: where your permission checks live, what counts as a
tenant, which routes are public on purpose. It is read as it was before each change, so a pull request can't loosen the
rules for its own review. Code Review reads the same file.

## Limits in this version
- It reviews what is merged from the day it is installed (and the day before), not the code you already had.
- Busy repositories merge more than it reads: 4 reviews a run is at most 32 a day. At most 20 changes wait for
  the next run, the riskiest first and the oldest first among equals. One that finds no place, or waited 3 days, is counted under "Not reviewed" on the dashboard.
- It doesn't find everything, and two reviews of the same change can differ. An empty list doesn't mean the code is safe.
- Pull requests from forks are counted, not reviewed.
- The list holds 10 open flaws, not counting dismissed ones. At 10 it stops reviewing until some are fixed.
- GitHub only. Outdated dependencies are the Dependency PR Reviewer's work, and image CVEs Image CVE Fix's.
