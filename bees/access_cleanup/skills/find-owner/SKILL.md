---
name: find-owner
description: Who owns an unused AWS user or access key, and what could stop working when it is switched off - tags, code, the audit log, attached rights - and how sure each answer is. Use for every candidate.
---
# Who owns it, and what could break

Read for all candidates together: a run has turns for about 15 reads, not for 7 reads each. `aws_execute` takes several
`aws` commands with `; ` between them, and nothing else: no loops, no `echo`. One of them failing doesn't stop the rest.

## 1. The first reads
`reads` of `find_candidates` has them written out for all candidates. Run each one as it is, in this order:
1. The users: path, when made, tags, groups and policies.
2. Their access keys, and what each unused key was last used for. `N/A` means never. An unused user can have keys too.
3. Where the audit log is.

A read that was refused is "could not look", for `not_looked_at`. A user AWS says it can't find (`NoSuchEntity`, and not in
the first answer) is gone already: look nothing more up for it, no ticket, `left_out` with "no longer in AWS".

## 2. What somebody wrote down
- The tags whose key is about an owner: `owner`, `team`, `contact`, `created-by`, `cost-center` and the like. A sentence in
  any other tag (`note`, `description`) names no owner, also when it has a name in it.
- A tag that names a tool (`managed-by=terraform`) says where to look, not who owns it: `defined_in` is then "Terraform (tag
  managed-by), file not found". A path such as `/platform/` can name a team.
- With `code_repos` set, look for the name in each: `gh search code '"<user>"' --repo <repo> --json path,repository`
  through `github_execute`. A file that defines the user: `defined_in` is `<repo>: <path>`, and
  `gh api 'repos/<repo>/commits?path=<path>&per_page=1' --jq '.[0].commit.author | {name, date}'` says who changed it
  last. That person knows the file; call them the owner only when nothing better is there, and say why.
- Without `code_repos`, or when the connection can't search: leave `defined_in` empty unless a tag names the tool, never
  "none found", and put "the code was not searched" in `not_looked_at`.

## 3. Who made it, from the audit log
For every candidate, also with a tag: who made it helps when the team doesn't know it.
- Which trail: first leave out each one without a `group`, and each one whose `group` ARN has another account's number than
  the users' ARNs: that log is in another account and can't be read from here. Of the rest take one with `all_regions` true,
  else one whose `home` is `us-east-1`, the only region that logs changes to users. Any other has nothing about them.
- No trail left: the audit log says nothing about any of them. Say which it was: not in CloudWatch Logs, or in another
  account. Don't look in the trail's S3 bucket: reading it is not allowed, on purpose.
- Else take region and name from the ARN (`arn:aws:logs:<region>:<account>:log-group:<group>:*`) and see how far back it
  goes: `aws logs describe-log-groups --region <region> --log-group-name-prefix <group> --query 'logGroups[].{name:logGroupName,made:to_string(creationTime),keeps_days:to_string(retentionInDays)}'`.

Then run `audit_log_queries`. It works out the times and writes the queries; never write one yourself, a wrong time looks
just like "nobody is in the log". Give it `log_group_arn` (the trail's `group`), `log_made` and `keeps_days` (of the log group),
and `created_events`: a line `CreateUser` with the user's `created` for **every** candidate, and one more line
`CreateAccessKey` with the key's `created` for each unused key:
```
CreateUser backup-job 2025-02-11T09:31:00+00:00
CreateUser report-export 2023-03-02T10:12:00+00:00
CreateAccessKey report-export 2024-07-02T10:12:00+00:00
```
Run its `command` as it is. `not_read` says what it could not use: put that right and run it once more. `not_in_log` says
for whom the log has no answer, and why: copy that into `owner_source`. No entry in the answer for somebody: "the audit
log has no entry for it". That is all it says, not that nobody made it. In an entry, `requestParameters.userName` is the
user it is about, and `userIdentity` says who did it:
- `IAMUser`: `userName`. `AssumedRole`: the last part of `arn` is the session, often a person's address, and
  `sessionContext.sessionIssuer.userName` the role.
- A pipeline (a role or session named after CI, or `userAgent` with Terraform, Pulumi or CloudFormation): the pipeline
  made it, so its code has the answer. Look for the user in `code_repos`; else name the pipeline as the lead.
- `Root`: nobody can be named.

## 4. What could stop working
Say what it was last used for and when, and what it may touch: "Its key was last used for S3 in eu-west-1 on
2025-11-03; it may write to every bucket." AWS tells the service, not what was done there. An unused user with an active
key had that key's last use more than 90 days ago: name it the same way. Only for a user without any active key: "Nobody
signs in as it and it has no key, so nothing we can see depends on it." Then name what you can't rule out: a job that runs
less than every 90 days, such as a yearly report or a restore, when its name or rights point to one. Don't make up a job
from the name alone.

The rights say what it may touch: don't look into the services themselves (no `aws s3 ls`).

For an access key of a user who is still active, the user keeps working and only the listed keys stop.

## How sure
Say in `owner_source` what the answer rests on:
- a tag, a file or a log entry: name it with its date, "made by dana@example.com on 2025-02-11 (audit log)";
- a person's name in the user's name (`dana-test`), or a team in its path: "a guess from the name";
- nothing: leave `owner` empty and say what you looked at and why it has no answer.

Who made a user is not always who owns it today. Say "made by", not "owned by", when that is what you have.
