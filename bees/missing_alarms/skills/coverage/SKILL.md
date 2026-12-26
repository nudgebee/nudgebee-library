---
name: coverage
description: The daily check - run find_gaps for each chosen namespace, decide which of the failures it lists are gaps, and measure an alert rule for the clearest ones with measure_rule. Use for every check.
---
# From a reported failure to a gap

## 1. List the failures
Run `find_gaps` for every chosen namespace, all in the same turn. Give each run all the namespaces you check
as `chosen`, and, each as one JSON object in a string, `[]` for any when there are none:
- `open` and `created`: every entry of the plan's lists of that name, of whatever namespace, whole, as it is;
- `not_needed`: `{"t": "<target>", "c": "<check>"}` of every finding under DISMISSED in the run message.
In the JSON of its `answer`:
- `about.status`: `not_supported` means the account's metrics store has no PromQL alert rules. Stop:
  answer `verdict: not_supported`, with `about.reason` in the summary, the `copy` rows, and no findings.
  Any other than `ok` (`query_refused`, `too_early`, `no_history`): the namespace's failures were not
  judged. Never say it has no gaps;
- `about.history_days`: how many days there are to judge from; say it in the summary when under 14;
- `about.no_app_metrics`: true when Nudgebee receives no application metric from the namespace. Its
  workloads may still send them to a store Nudgebee does not read: never say they report none;
- `about.rules`: `complete` false means not every alert rule could be read, and `missing` says which;
  `notes` are limits to repeat in evidence; `can_create_rule` false means Nudgebee cannot write a rule
  this cluster would load, and `cannot_create_cause` says why;
- `copy`: `checked` and `skipped` rows to copy as they are into the answer's fields of the same name;
- `earlier`: what becomes of each open finding you gave; `created`: whether each created rule is there
  and loaded. The write-up skill says what to do with both;
- `findings`: the findings of the answer, all of them (`about.findings` of them), each one ready to copy.
  The write-up skill says what you add to them;
- `gaps`: the failures behind those findings that are a gap, each with its `target`, `check`, `metric`,
  `workload`, `days` (oldest first), `total`, `highest`, `shape`, the `alerts` received on the workload,
  `made_of` (its largest parts by reason), `rules_status`, the alert rule that decided it (`rule`) and
  `key`. `known` is true when an open finding goes on in it. `same_as` are other names the application has for the same
  failure, `broker_counts` the message broker's own counters of it: one failure, one finding;
- `watched`: failures an alert rule covers. `not_known`: failures of which that can't be said, as not
  every rule could be read. Neither is a gap: no new finding of its own, no rule measured for one, and
  never called unwatched;
- `measure`: see below;
- `cut` (keys) and `names_not_read` (metrics): failures there was no room to list or to read. They are
  still failures: say how many in the summary;
- `results`: a sentence per finding, by `key`.
Never look for more failures or rules yourself, also when `find_gaps` judged nothing: 0 findings and
the reason is the right answer then. A `find_gaps` run that failed: run it once more; failing again, put
the namespace in `skipped` with check `find_gaps` and the error, keep its open findings, and go on.

## 2. Decide
What a gap means, by `rules_status`:
- `not_loaded`: an alert rule is there, and no rule evaluator has it loaded, so it cannot fire.
- `skips_namespace`: alert rules use it, and every one is for other namespaces.
- `unwatched`, `shape` `standing`: it happens every day, so an alert on it would fire all the time:
  never write a rule for it.
- `unwatched`, `shape` `new` or `bursts`: no alert rule covers it. With a `rule`, that one uses the
  metric for other series only.
Two findings are about the namespace itself: `alert_rules`, one for all the `not_known` failures
together, and `no_app_metrics`.
**Every row of `findings` is in your answer**, measured or not, however small its numbers. Leave one out
only when its gap is new (`known` false) and not a failure someone would act on, by what its name, labels
and `made_of` say: the caller's own mistake (bad login, invalid request), or a record of a failure already
listed. Then put it in `checked` and name it in evidence with the reason.
When `made_of` mixes a harmless part with one that matters, the finding is about the part that
matters: name it in the title.

A finding a person dismissed is reported like any other: the platform keeps their decision, and until when.

## 3. Measure a rule
`measure` lists the gaps a rule is to be measured for in this run. Measure every one of them, in every daily
check: the run is not done before that. No other gap is measured. Run `measure_rule` with the entry's
`namespace`, `metric`, `workload`, `for`, `severity` and `expr` as they are, and
- `alert`: PascalCase, what fails, e.g. `PaymentsQueueDropping`; not a name `get_event_rules` shows.
Change `expr` before the first try only to add a matcher for the part of the gap's `made_of` that matters.
By the answer's `verdict`:
- `usable`: the finding offers this rule;
- `too_noisy`: raise the threshold or `for`. `day_peaks` are the highest values the expression reached on
  each day, oldest first: take a threshold most days stay under, just under the few highest. A reason that
  says it fires while nothing fails or stays on too long usually means `expr` reads the counter's value:
  compare its `increase` over a window instead;
- `missed_worst_day` or `never_fired`: lower them, by the same `day_peaks`;
- any other verdict, or a run that failed: no more tries.
At most 3 bodies. None usable, whatever the verdicts: the finding stays, without a rule, says in `evidence`
which were tried, and its plan entry gets `tried`, today's day, so the next run takes another gap.
