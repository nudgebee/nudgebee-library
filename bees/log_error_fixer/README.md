# Log Error Fixer

Finds the error messages that started appearing in your logs, and writes each one up, ready to
become a ticket:

1. Once a day, counts yesterday's error log lines in the namespaces you choose, per app and per
   message. A message is the same once ids, numbers, timestamps and addresses are taken out.
2. A message logged at least 20 times yesterday and never three days earlier is a candidate. The
   task agent then counts its lines on each of the last 9 days: one that was logged a few days
   earlier too (a job that fails every few days) is not new and is left out.
3. Skips a message whose app is no longer running (a one-off or test pod), or whose app name
   carries a UUID (a pod named per run, such as a script run), and works out the cause
   of each other new message: its log lines, the workload's state, and, when you
   list the repository that builds the app, the code where the error is logged. At most 5
   messages a run; the rest wait for the next runs. A message whose cause was not found is looked at
   again on later runs, up to 3 times in all, while it is still logged.
4. Lists each new message on its page with what happens, why, the evidence, one proposed fix and
   how to confirm it is fixed. **Create ticket** on a finding opens the ticket with that text.
5. With a repository listed for the app and the cause in its code, asks the code agent for a fix
   pull request (at most 2 a day; it never merges, never changes CI configuration, and never
   reopens a pull request a person closed). It asks for none when the default branch already has the
   fix, or when the error is a check refusing something on purpose and what it refuses comes from
   elsewhere; the finding then says what to do instead. A request with no pull request yet (the day's
   limit was reached, or the code agent failed or needed longer) is asked for again on a later day,
   up to 3 times.
6. Keeps each finding while its message is still logged, and clears it after 3 quiet days.

Spikes in errors that already existed are left to your error-log alerts.

Before installing:
- Set `namespaces` (at most 2).
- The account's logs must be in Loki or in ClickHouse (OTel logs). With 9 days of logs kept, an error that comes back every few
  days is told apart from a new one; with 2 to 8 days, it may be reported as new, and the run says so.
- Optional: a GitHub integration for fix pull requests. The repository that builds an app is taken
  from the `repos` setting (e.g. `payments/checkout=acme/checkout`), or else from the workload's
  `workloads.nudgebee.com/git.repo` annotation.

Limits in this version: Loki and ClickHouse only. On Loki, error lines must be JSON with a `msg` or
`message` field (plain text error lines are counted per app and listed, not split into messages).
On ClickHouse, error lines are the ones whose level is error, fatal or critical, and a message is
the line's first 300 characters.
