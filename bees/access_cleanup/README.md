# Access Cleanup

Once a week, takes the AWS users and access keys that nobody has used for 90 days, finds out who owns each one, and
opens a ticket for it. A person makes the change; the task agent never changes anything in AWS.

1. Nudgebee's daily scan of the account lists the users and keys nobody uses on the Security page. This task agent takes
   up to 7 users a week from there, the longest listed first, and goes on where it stopped the week before.
2. For each it looks for the owner: tags, the repositories you list, and who made it according to the audit log. It also
   looks at what the access was last used for and what it may touch.
3. It opens a ticket with the proof, the owner and where the name comes from, what could stop working, and the commands to
   switch the access off and to switch it on again. Users that belong together can share one ticket.
4. The recommendation goes to In progress and closes with the ticket. If the access is still there after that, the next
   scan opens it again.

Each week it also lists the tickets a person should look at: closed although the access is still there, ready to be closed
because the user is no longer listed (switched off, or in use again), and open for more than 30 days.

You can ask it about one user or access key, for example "who owns report-export?", or "how many unused users do we have?".
It opens a ticket only when you ask for one. Asked to switch a user off, it says no: a person does that, with the commands
in the ticket.

A user who has or had a ticket gets no second one from it, also not when a person opened the first. It looks for those
among the oldest 400 recommendations that left the list, and says so when an account has more. A week with nothing to hand
over costs no AI tokens: plain code reads the list and writes the answer.

Its number is **identities with unused access**, counted by the weekly run. It goes down when access is really gone, not when
a ticket is opened. Dismissed ones and the users you tell it to leave alone don't count.

## Before installing
- **A ticket tool is required.** Choose a private project: a ticket names an account, a user and its access key IDs.
- **To find who made a user, the CloudTrail trail has to be sent to CloudWatch Logs**, and that log has to go back to the
  day the user was made. Without that, owners come only from tags and code, and more tickets say "Owner not found".
  The proof and the commands are in the ticket all the same.
- The scan needs to read IAM. Where a permission is missing, the Security page says which one.
- List your break-glass users in **Users to leave alone**.

## What it doesn't do
- Only users and access keys on AWS. Unused roles are on the Security page, and not handed over yet.
- A user with a Git, SSH or Bedrock credential is never called unused, because AWS doesn't tell when those were used.
- It looks at the oldest 300 unused users and keys of an account. With more, the answer says so and gives no number.
- It is installed on accounts, not on a whole environment.
- It can't see a job that runs less often than every 90 days. The ticket says so when something points to one.

## Automations
| Automation | What it does | Tier |
| --- | --- | --- |
| `find_candidates` | Picks the users to look at and lists the tickets that need a person | read |
| `audit_log_queries` | Writes the queries that ask the audit log who made each user | read (reads nothing itself) |
| `open_ticket` | Checks each recommendation again and opens the ticket | read (writes to the tracker, and moves the recommendations) |
