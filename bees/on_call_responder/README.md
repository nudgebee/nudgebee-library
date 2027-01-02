# On-Call Responder

Takes each critical or high alert before a person does, checks whether something is really broken, and
decides to close it, watch it or escalate it, with the proof.

**This version only practises.** It posts what it would have done, so a team can compare that with what
people did before it is trusted with more.

Example: `orders-api` fires an error-log alert. The task agent reads the investigation the platform already
made, then looks itself: both pods are ready, there are no restarts, and the errors are requests the caller
cancelled. It posts "Would close" with those facts. Had the pods been failing, or had it not been able to
read them, it would have posted "Would escalate".

**What starts it:** every alert Nudgebee ranks P0 or P1 (a score of 60 and up), and a handover each day at
09:00 IST, which can be set to another time. The same alert on the same workload starts one run in 30 minutes.
An alert that is raised to P0 or P1 after it arrived starts a run when its investigation ends.

**What it posts:** one Slack thread per shift. The first decision opens it, later ones reply in it, and the
handover ends it with what is still open. People mark a decision with :white_check_mark: (right) or :x:
(wrong), and the handover counts the marks. A shift without an alert gets no thread.

**What it may change:** nothing. It has no step that opens a channel, tags a person or touches the cluster.
A Slack post is a change for the platform, so it goes out without asking only on an account that is entirely
in non-production environments and set to act on its own. Anywhere else a person approves each post, and with
"Suggest only" nothing is posted. When it is set to ask, reading the stored investigation waits for approval too.

Needs: the Nudgebee agent in the cluster, and the Nudgebee Slack app in the channel.

Limits in this version:
- Kubernetes accounts only.
- "Would watch" is not followed up until the handover.
- Two alerts at the same moment at the start of a shift can open two threads. The handover then reads only the last.
- If an alert gets worse within 30 minutes under the same title, that repeat doesn't start another run.
- The first alert of a new kind gets its real rank a few seconds after it arrives. If that raises it to P0 or P1,
  the run starts only when the investigation ends, and not at all when the alert isn't investigated.
- Keep the automation that opens your incident channels running: this task agent does not replace it yet.
