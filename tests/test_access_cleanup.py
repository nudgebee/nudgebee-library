"""What find_candidates picks and reports, and what open_ticket refuses, on made-up recommendations."""

import datetime
import json
import os
import shutil
import subprocess
import unittest

import jsonschema
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "bees", "access_cleanup")
TODAY = datetime.datetime.now(datetime.timezone.utc)


def load(name):
    with open(os.path.join(PACK, "automations", name + ".yaml")) as f:
        return yaml.safe_load(f)["definition"]


def day(ago):
    return (TODAY - datetime.timedelta(days=ago)).strftime("%Y-%m-%d")


def rec(n, name, rule="iam_inactive_user", status="Open", confirmed=0, first=100, **more):
    """One recommendation as recommendations.list gives it. n makes its id and, among equals, its place."""
    arn = "arn:aws:iam::123456789012:user/" + name
    r = {
        "id": "00000000-0000-4000-8000-%012d" % n, "rule_name": rule, "status": status, "dismissed": False, "snoozed_until": None,
        "first_seen_at": day(first) + "T01:00:00.%06dZ" % n, "updated_at": day(confirmed or 0) + "T02:00:00Z",
        "last_confirmed_on": "" if confirmed is None else day(confirmed), "identity": arn,
        "resource": {"object_id": "aws/iam/user/" + name, "name": name, "arn": arn},
        "proof": {"reason": "IAM user %s has not logged in for 200 days and has no access key in use" % name},
        "fix_commands": ["aws iam attach-user-policy --user-name %s --policy-arn arn:aws:iam::aws:policy/AWSDenyAll" % name],
        "undo_commands": ["aws iam detach-user-policy --user-name %s --policy-arn arn:aws:iam::aws:policy/AWSDenyAll" % name],
        "ticket": None, "check": {"state": "ran", "reason": "", "missing_permission": ""},
    }
    # As the server says it: a row with a ticket stays as it is when the check no longer finds it, so nothing is known.
    if confirmed is None or confirmed > 3:
        r["check"] = dict(r["check"], state="not_run", last_run_at=r["last_confirmed_on"], reason="The check has not confirmed this") \
            if status == "Open" else dict(r["check"], state="unknown", last_run_at=None)
    r.update(more)
    return r


def ticket(n, state="open", age=5, status="To Do", visible=True):
    if not visible:
        return {"visible": False, "ticket_id": "", "url": "", "platform": "", "created_at": None, "status": "", "state": ""}
    return {"visible": True, "ticket_id": "SEC-%d" % n, "url": "https://tracker.example.com/SEC-%d" % n, "platform": "jira",
            "created_at": day(age) + "T05:00:00Z", "status": status, "state": state}


# The engine makes a new object each time a script reads one out of its input: the same one is not equal to itself.
AS_THE_ENGINE = """function given(o) {
  return o && typeof o === "object" ? new Proxy(o, { get: function (t, k) { return typeof t[k] === "object" ? given(t[k]) : t[k]; } }) : o;
}
"""


def run(step, data):
    script = AS_THE_ENGINE + "var data = given(%s); try { console.log(JSON.stringify({ok: %s})); } catch (e) { console.log(JSON.stringify({error: e.message})); }" % (
        json.dumps(data), step["params"]["expression"].strip().rstrip(";"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    got = json.loads(out.stdout)
    return got["ok"] if "ok" in got else got["error"]


def step(automation, name):
    return [t for t in load(automation)["tasks"] if t["id"] == name][0]


LISTED = ("Open", "InProgress", "Assigned")


def view(rows, roles=None, past_total=None, **page):
    """The rows as the two lists give them. roles is how many days ago the scan last confirmed an unused role."""
    def first(rows, more):
        return dict({"recommendations": rows, "total_count": len(rows), "has_more": False}, **more)
    data = {"listed": [first([r for r in rows if r["status"] in LISTED], page), None, None],
            "past": [first([r for r in rows if r["status"] not in LISTED], {"total_count": past_total, "has_more": True} if past_total else {}), None, None, None],
            "roles": {"recommendations": [] if roles is None else [{"last_confirmed_on": day(roles)}]}}
    return json.loads(run(step("find_candidates", "identities"), data)["json"])


def find(rows, leave_alone="", plan="{}", only_users="", look_only="", **page):
    given = {"view": view(rows, **page), "leave_alone": leave_alone, "plan": plan, "only_users": only_users, "look_only": look_only}
    return json.loads(run(step("find_candidates", "pick"), given)["json"])


def names(got):
    return [c["name"] for c in got["candidates"]]


class SharedStepsTest(unittest.TestCase):
    def test_both_automations_read_the_same_rows(self):
        a, b = load("find_candidates")["tasks"], load("open_ticket")["tasks"]
        self.assertEqual(a[:9], b[:9])
        self.assertEqual([t["id"] for t in a[9:]], ["pick"])
        self.assertEqual([t["id"] for t in b[9:]], ["ticket", "create"])

    def test_the_steps_fit_into_the_automations_time(self):
        # An install is refused when they don't.
        def seconds(t):
            return int(t[:-1]) * {"s": 1, "m": 60}[t[-1]]
        for name in ("find_candidates", "open_ticket", "audit_log_queries"):
            d = load(name)
            self.assertLessEqual(sum(seconds(t["timeout"]) for t in d["tasks"] if "timeout" in t), seconds(d["timeout"]), name)

    def test_the_ticket_moves_its_recommendations(self):
        params = step("open_ticket", "create")["params"]
        self.assertEqual(params["item_type"], "recommendation")
        self.assertEqual(params["item_ids"], "{{ Tasks.ticket.output.data.ids }}")
        self.assertEqual(step("open_ticket", "create")["if"], "{{ Tasks.ticket.output.data.ok }}")

    def test_the_schedule_can_read_the_answer(self):
        # A map would be printed as text that isn't JSON, and with to_json its empty lists as null, which the answer's
        # schema refuses. Either way a model would run every week.
        self.assertEqual(load("find_candidates")["output"], {"result": "{{ Tasks.pick.output.data.json }}"})

    def test_no_script_holds_a_template(self):
        # The engine fills in the script too: "{{" in a string of it would become the value of what follows, or nothing.
        for name in ("find_candidates", "open_ticket", "audit_log_queries"):
            for t in load(name)["tasks"]:
                self.assertNotRegex(str(t["params"].get("expression", "")), r"\{\{|\{%|\{#", name)

    def test_steps_hand_on_json_text(self):
        # to_json prints the empty lists of a step's result as null.
        for name in ("find_candidates", "open_ticket"):
            for t in load(name)["tasks"]:
                given = str(t["params"].get("input", ""))
                self.assertNotRegex(given, r"output\.data[\w.]* \| to_json")
                if t["id"] in ("pick", "ticket"):
                    self.assertIn('{"view": {{ Tasks.identities.output.data.json }},', given)

    def test_nothing_else_is_written(self):
        for name in ("find_candidates", "audit_log_queries", "open_ticket"):
            for t in load(name)["tasks"]:
                self.assertIn(t["type"], ("recommendations.list", "data.transform", "tickets.create"))


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class FindCandidatesTest(unittest.TestCase):
    def valid(self, got):
        with open(os.path.join(PACK, ".bee", "bee.yaml")) as f:
            fields = yaml.safe_load(f)["output"]
        jsonschema.validate(got["answer"], {"type": "object", "properties": fields, "required": ["summary", "evidence"] + list(fields)})
        return got["answer"]

    def test_the_longest_listed_first_and_at_most_seven(self):
        got = find([rec(n, "user-%d" % n) for n in range(1, 10)])
        self.assertTrue(got["needs_ai"])
        self.assertEqual(names(got), ["user-%d" % n for n in range(1, 8)])
        self.assertEqual(got["facts"]["notes"], ["2 more users wait for the next runs."])
        self.assertEqual(got["facts"]["metrics"], [{"target": "all", "metric": "unused_identities", "value": 9}])
        self.assertLess(len(json.dumps(got)), 32 * 1024)

    def test_the_next_run_goes_on_after_the_last_one(self):
        rows = [rec(n, "user-%d" % n) for n in range(1, 10)]
        first = find(rows)
        second = find(rows, plan=json.dumps(first["facts"]["plan"]))
        self.assertEqual(names(second)[:3], ["user-8", "user-9", "user-1"])
        # The row it stopped at is gone: it goes on with the next one.
        third = find([r for r in rows if not r["identity"].endswith("user-7")], plan=json.dumps(first["facts"]["plan"]))
        self.assertEqual(names(third)[0], "user-8")

    def test_a_broken_plan_starts_from_the_beginning(self):
        for plan in ("", "not json", "null", "[]", '{"after": null}', '{"after": {"at": "x"}}'):
            self.assertEqual(names(find([rec(1, "a"), rec(2, "b")], plan=plan)), ["a", "b"], plan)

    def test_who_is_not_handed_over(self):
        self.assertEqual(names(find([
            rec(1, "has-ticket", status="InProgress", ticket=ticket(1)),
            # Moved to the other check: its new row has no ticket, but the identity had one.
            rec(2, "had-ticket", rule="iam_unused_access_key", status="Archive", ticket=ticket(2, "done")), rec(3, "had-ticket"),
            rec(4, "dismissed", status="Dismissed", dismissed=True),
            rec(5, "snoozed", snoozed_until=day(-5) + "T00:00:00Z"),
            rec(6, "old-proof", confirmed=3), rec(7, "no-day", confirmed=None),
            rec(8, "gone", status="Archive"),
            rec(9, "Break-Glass"), rec(10, "by-arn"),
            rec(11, "hidden-ticket", ticket=ticket(3, visible=False)),
            rec(12, "snooze-over", snoozed_until=day(5) + "T00:00:00Z"),
        ], leave_alone="# ours\nbreak-glass  # the one in the safe\narn:aws:iam::123456789012:user/by-arn")), ["snooze-over"])

    def test_a_name_with_a_comma_can_be_left_alone(self):
        got = find([rec(1, "a,b"), rec(2, "c"), rec(3, "d")], leave_alone="a,b\nc, x")
        self.assertEqual(names(got), ["d"])
        # The way it hands the list on for open_ticket, and a line break that a model wrote out, leave out the same ones.
        for given in (got["leave_alone"], "a,b\\nc, x"):
            self.assertEqual(names(find([rec(1, "a,b"), rec(2, "c"), rec(3, "d")], leave_alone=given)), ["d"])
        self.assertEqual(find([])["leave_alone"], "none")

    def test_two_rows_of_one_user_are_one_candidate(self):
        got = find([rec(1, "both", rule="iam_unused_access_key"), rec(2, "both")])
        self.assertEqual(len(got["candidates"]), 1)
        self.assertEqual(got["candidates"][0]["recommendation_ids"], "00000000-0000-4000-8000-000000000001,00000000-0000-4000-8000-000000000002")
        self.assertEqual(got["unused_identities"], 1)

    def test_the_first_reads_are_written_out_for_all_of_them(self):
        key = rec(2, "report-export", rule="iam_unused_access_key",
                  fix_commands=["aws iam update-access-key --user-name report-export --access-key-id AKIAEXAMPLE000000001 --status Inactive"])
        users, keys, trail = find([rec(1, "ci-deploy"), key, rec(3, "x'; rm -rf / #")])["reads"]
        self.assertIn("[?UserName=='ci-deploy'||UserName=='report-export'].", users)
        self.assertEqual(keys.count("list-access-keys"), 2)
        self.assertIn("; aws iam get-access-key-last-used --access-key-id AKIAEXAMPLE000000001", keys)
        self.assertNotIn("rm -rf", users + keys)
        self.assertTrue(trail.startswith("aws cloudtrail describe-trails"))
        # An unused user's keys are only in the proof: its commands switch the whole user off.
        proof = {"reason": "IAM user a has not logged in for 200 days and has no access key in use. Access key AKIAEXAMPLE000000002 for user a has not been used in over 90 days"}
        self.assertIn("get-access-key-last-used --access-key-id AKIAEXAMPLE000000002", find([rec(1, "a", proof=proof)])["reads"][1])
        self.assertEqual(find([])["reads"], [])

    def test_nothing_to_hand_over_is_a_whole_answer(self):
        answer = self.valid(find([rec(1, "a", status="InProgress", ticket=ticket(1))]))
        self.assertEqual(answer["verdict"], "nothing_to_hand_over")
        self.assertEqual(answer["metrics"][0]["value"], 1)
        # An account without any: the list itself comes as null.
        for rows in ([], None):
            self.assertEqual(self.valid(find([], recommendations=rows))["metrics"][0]["value"], 0)

    def test_a_check_that_did_not_run_counts_nothing(self):
        for rows in ([rec(1, "a", confirmed=5)], [rec(1, "a", confirmed=None)]):
            got = find(rows)
            answer = self.valid(got)
            self.assertFalse(got["needs_ai"])
            self.assertEqual((answer["verdict"], answer["metrics"], answer["checked"]), ("not_checked", [], []))
            self.assertEqual(answer["skipped"][0]["check"], "unused_access")
        # Only old: the check did run, for the others.
        old = {"state": "not_run", "reason": "The check has not confirmed this since " + day(5), "missing_permission": "", "last_run_at": day(5) + "T00:00:00Z"}
        self.assertNotIn("could not look", " ".join(find([rec(1, "a", confirmed=5, check=old), rec(2, "b")])["facts"]["notes"]))
        blocked = {"state": "not_run", "reason": "AccessDenied", "missing_permission": "iam:ListUsers"}
        self.assertIn("iam:ListUsers", self.valid(find([rec(1, "a", confirmed=5, check=blocked)]))["skipped"][0]["reason"])

    def test_the_three_lists(self):
        got = self.valid(find([
            rec(1, "reopened", ticket=ticket(1, "done")),
            rec(2, "declined", ticket=ticket(2, "declined")),
            rec(3, "switched-off", status="InProgress", confirmed=6, ticket=ticket(3)),
            rec(4, "moved", status="Archive", ticket=ticket(4)),
            rec(5, "slow", status="InProgress", ticket=ticket(5, age=45, status="Won't do")),
            rec(6, "young", status="InProgress", ticket=ticket(6, age=30)),
            rec(7, "finished", status="Closed", ticket=ticket(7, "done")),
            # Could not be looked at in the last run, so nothing says that it is gone.
            rec(8, "unknown", status="InProgress", confirmed=6, ticket=ticket(8), check={"state": "partly_ran", "reason": "AccessDenied"}),
            rec(9, "kept", status="Dismissed", dismissed=True, ticket=ticket(9, "declined")),
        ]))
        self.assertEqual([(t["ticket"], t["users"], t["why"]) for t in got["earlier_tickets"]], [
            ("SEC-1", "reopened", "closed, but the access is still there"), ("SEC-2", "declined", "declined, but the access is still there"),
            ("SEC-3", "switched-off", self.GONE), ("SEC-4", "moved", self.GONE),
            ("SEC-5", "slow", "open for 45 days, status Won't do, access still there")])

    GONE = "can be closed: no longer listed as unused, so it was switched off or is in use again"

    def test_a_user_to_leave_alone_is_in_no_list_and_no_number(self):
        got = find([rec(1, "break-glass", ticket=ticket(1, "done")), rec(2, "b", status="InProgress", ticket=ticket(2)), rec(3, "by-arn")],
                   leave_alone="break-glass\narn:aws:iam::123456789012:user/by-arn")
        self.assertEqual((got["facts"]["earlier_tickets"], got["unused_identities"], got["candidates"]), ([], 1, []))

    def test_the_newest_ticket_counts(self):
        rows = [rec(1, "a", rule="iam_unused_access_key", status="Archive", ticket=ticket(1, "done", age=90)), rec(2, "a", ticket=ticket(2, "declined", age=9))]
        for these in (rows, rows[::-1]):
            self.assertEqual([(t["ticket"], t["why"]) for t in find(these)["facts"]["earlier_tickets"]], [("SEC-2", "declined, but the access is still there")])

    def test_everything_is_dealt_with(self):
        # The scan leaves a row with a ticket as it is when the access is gone. The roles say that the scan runs.
        rows = [rec(1, "a", status="InProgress", confirmed=6, ticket=ticket(1)), rec(2, "b", status="Closed", confirmed=40, ticket=ticket(2, "done"))]
        answer = self.valid(find(rows, roles=0))
        self.assertEqual((answer["verdict"], answer["metrics"][0]["value"], answer["headline"]), ("nothing_to_hand_over", 0, "No AWS user or access key is listed as unused"))
        self.assertEqual([(t["ticket"], t["why"]) for t in answer["earlier_tickets"]], [("SEC-1", self.GONE)])
        # Nothing says that it runs: not a number, and no word that the check stopped either.
        for roles in (None, 6):
            answer = self.valid(find(rows, roles=roles))
            self.assertEqual((answer["verdict"], answer["metrics"], answer["earlier_tickets"]), ("not_checked", [], []))
            self.assertIn("may be switched off, or the check has stopped", answer["headline"])
        # Only closed ones are left: the same as an account without any.
        self.assertEqual(self.valid(find(rows[1:]))["metrics"][0]["value"], 0)
        # The user check itself could not run, whatever the roles say.
        blocked = {"state": "not_run", "reason": "AccessDenied", "missing_permission": "iam:ListUsers"}
        answer = self.valid(find([rec(1, "a", status="InProgress", confirmed=6, ticket=ticket(1), check=blocked)], roles=0))
        self.assertEqual((answer["verdict"], answer["metrics"], answer["earlier_tickets"]), ("not_checked", [], []))
        self.assertIn("iam:ListUsers", answer["skipped"][0]["reason"])

    def test_a_check_that_could_not_run_is_never_a_zero(self):
        blocked = {"state": "not_run", "reason": "AccessDenied", "missing_permission": "iam:ListUsers"}
        # Only rows that count for nothing are left, and they are the ones that say it.
        for row, alone in ((rec(1, "a", status="Closed", confirmed=9, check=blocked), ""), (rec(1, "a", status="Dismissed", dismissed=True, confirmed=9, check=blocked), ""),
                           (rec(1, "a", confirmed=9, check=blocked), "a")):
            answer = self.valid(find([row], leave_alone=alone, roles=0))
            self.assertEqual((answer["verdict"], answer["metrics"], answer["checked"], answer["notes"]), ("not_checked", [], [], []))
            self.assertIn("the check could not run: AccessDenied (missing permission: iam:ListUsers)", answer["headline"])
        # One of the two checks still finds users: a number, with a note.
        got = find([rec(1, "a", status="Closed", confirmed=9, rule="iam_unused_access_key", check=blocked), rec(2, "b")])["facts"]
        self.assertEqual((got["metrics"][0]["value"], got["skipped"]), (1, []))
        self.assertIn("could not look at everything: AccessDenied", got["notes"][0])
        # It ran, only not for everybody.
        part = {"state": "partly_ran", "reason": "2 users could not be read", "missing_permission": ""}
        answer = self.valid(find([rec(1, "a", status="Closed", check=part)], roles=0))
        self.assertEqual((answer["verdict"], answer["metrics"][0]["value"]), ("nothing_to_hand_over", 0))
        self.assertIn("2 users could not be read", answer["notes"][0])

    def test_a_zero_with_an_old_scan_says_so(self):
        answer = self.valid(find([rec(1, "a", status="Closed", confirmed=30, ticket=ticket(1, "done"))]))
        self.assertEqual((answer["metrics"][0]["value"], answer["notes"]), (0, ["Nothing says that the scan ran after %s." % day(30)]))
        self.assertIn("the last sign of the scan is from " + day(30), answer["evidence"][0]["claim"])
        self.assertEqual(self.valid(find([]))["notes"], [])

    def test_a_row_that_was_never_confirmed_is_not_called_there_or_gone(self):
        got = find([rec(1, "old-row", status="InProgress", confirmed=None, ticket=ticket(1, age=60)), rec(2, "b")])
        self.assertEqual((got["facts"]["earlier_tickets"], got["unused_identities"]), ([], 1))

    def test_listed_users_the_check_never_confirmed_are_not_a_zero(self):
        # Rows from before the check kept the day. Closed ones and roles say that the scan ran today, not that it saw these.
        closed, never = [rec(8, "x", status="Archive", confirmed=None), rec(9, "y", status="Archive")], "no day on which the check last confirmed"
        waiting = rec(1, "a", status="InProgress", confirmed=None, ticket=ticket(1, age=60))
        for rows, why in (([rec(1, "a", confirmed=None), rec(2, "b", rule="iam_unused_access_key", confirmed=None)], never), ([waiting], never),
                          ([rec(1, "a", confirmed=5)], "not confirmed any of them since " + day(5)), ([rec(1, "a", confirmed=5), rec(2, "b", confirmed=None)], day(5))):
            got = find(rows + closed, roles=0)
            answer = self.valid(got)
            self.assertFalse(got["needs_ai"])
            self.assertEqual((answer["verdict"], answer["metrics"], answer["checked"]), ("not_checked", [], []))
            self.assertIn(why, answer["headline"])
        # It confirmed one of them: a number, and the others are in it or named next to it.
        got = find([rec(3, "c"), rec(2, "b", confirmed=None), waiting] + closed)
        self.assertEqual((names(got), got["facts"]["metrics"][0]["value"], got["facts"]["skipped"]), (["c"], 2, []))
        self.assertEqual(got["facts"]["notes"], ["1 user was not confirmed by the check in the last 2 days, so it was left for later.",
                                                 "1 user with a ticket was never confirmed by the check, so it is not counted."])

    def test_more_than_ten_of_a_kind_are_counted(self):
        got = find([rec(n, "u%d" % n, ticket=ticket(n, "done")) for n in range(1, 14)])["facts"]
        self.assertEqual((len(got["earlier_tickets"]), got["notes"]), (10, ["3 more tickets are closed or declined with the access still there."]))

    def test_only_the_users_a_person_named(self):
        part = {"state": "partly_ran", "reason": "AccessDenied"}
        rows = [rec(1, "a"), rec(2, "b"), rec(3, "c", ticket=ticket(3)), rec(4, "break-glass"), rec(5, "e", status="Dismissed", dismissed=True),
                rec(6, "f", confirmed=4, check=part), rec(7, "g", status="Archive"), rec(8, "h", status="InProgress"), rec(9, "x,y")]
        plan = {"after": {"at": "2026-01-02T00:00:00Z", "id": "z"}}
        got = find(rows, only_users="B, nobody", leave_alone="break-glass", plan=json.dumps(plan))
        self.assertEqual((names(got), got["facts"]["plan"], got["facts"]["notes"]), (["b"], plan, find([rec(6, "f", confirmed=4, check=part), rec(1, "a")])["facts"]["notes"]))
        self.assertEqual(got["not_ready"], [{"users": "nobody", "reason": "not listed as unused"}])
        self.assertNotIn("UserName=='a'", got["reads"][0])
        self.assertEqual(names(find(rows, only_users="x,y")), ["x,y"])
        got = find(rows, only_users="break-glass,e,g", leave_alone="break-glass", plan=json.dumps(plan))
        self.assertFalse(got["needs_ai"])
        answer = self.valid(got)
        self.assertEqual((answer["verdict"], answer["plan"], answer["handed_over"]), ("answered", plan, []))
        self.assertEqual([l["users"] for l in answer["left_out"]], ["break-glass", "e", "g"])
        # Those still listed are looked up all the same, after the one that can get a ticket, and marked.
        got = find(rows, only_users="c,break-glass,e,f,g,h,a", leave_alone="break-glass", plan=json.dumps(plan))
        self.assertEqual([(c["name"], "no_ticket" in c) for c in got["candidates"]], [("a", False), ("c", True), ("f", True), ("h", True)])
        self.assertIn("SEC-3", got["candidates"][1]["no_ticket"])
        self.assertIn("UserName=='c'", got["reads"][0])
        self.assertEqual(got["facts"]["plan"], plan)
        self.assertEqual([(l["users"], l["reason"]) for l in got["not_ready"]], [
            ("c", "has a ticket already: SEC-3, status To Do, https://tracker.example.com/SEC-3"), ("break-glass", "is on the list of users to leave alone"),
            ("e", "somebody dismissed or snoozed it"), ("f", "the check has not confirmed it in the last 2 days"), ("g", "is no longer listed as unused"),
            ("h", "somebody works on it already")])

    def test_a_person_can_name_an_access_key(self):
        key = rec(2, "report-export", rule="iam_unused_access_key",
                  fix_commands=["aws iam update-access-key --user-name report-export --access-key-id AKIAEXAMPLE000000001 --status Inactive"])
        rows = [rec(1, "a"), key, rec(3, "b", proof={"reason": "Access key AKIAEXAMPLE000000002 for user b has not been used in over 90 days"})]
        self.assertEqual(names(find(rows, only_users="akiaexample000000001")), ["report-export"])
        self.assertEqual(names(find(rows, only_users="AKIAEXAMPLE000000002")), ["b"])
        got = find(rows, only_users="AKIAEXAMPLE000000009")
        self.assertEqual((names(got), got["not_ready"][0]["reason"]), ([], "not listed as unused"))
        # The same user by name, by ARN and by key.
        self.assertEqual(names(find(rows, only_users="report-export, %s, AKIAEXAMPLE000000001" % key["identity"])), ["report-export"])
        got = find([rec(1, "c", ticket=ticket(3))], only_users="c, arn:aws:iam::123456789012:user/c")
        self.assertEqual(len(got["not_ready"]), 1)

    def test_a_question_keeps_the_place_in_the_list(self):
        rows = [rec(n, "user-%d" % n) for n in range(1, 10)]
        plan = find(rows)["facts"]["plan"]
        for say in ("yes", "True"):
            got = find(rows, plan=json.dumps(plan), look_only=say)
            self.assertEqual((got["facts"]["plan"], got["unused_identities"]), (plan, 9))
            self.assertIn("open no ticket", got["next"])
        self.assertEqual(find(rows, look_only="yes")["facts"]["plan"], {})
        # Every open ticket, not only those that need a person, and also when nobody is left to hand over.
        t = ticket(1, age=5)
        got = find([rec(1, "a", status="InProgress", ticket=t), rec(2, "b", status="InProgress", ticket=t), rec(3, "c", ticket=ticket(3, "done"))], look_only="yes")
        self.assertEqual(got["open_tickets"], {"count": 1, "first": [{"ticket": "SEC-1", "users": "a, b", "status": "To Do", "since": day(5), "link": "https://tracker.example.com/SEC-1"}]})
        self.assertNotIn("answer", got)
        got = find(rows, plan=json.dumps(plan), look_only="no")
        self.assertNotEqual(got["facts"]["plan"], plan)
        self.assertNotIn("next", got)

    def test_a_ticket_for_several_can_be_closed_only_when_all_are_gone(self):
        t = ticket(1)
        got = find([rec(1, "gone", status="InProgress", confirmed=6, ticket=t), rec(2, "there", status="InProgress", ticket=t)])["facts"]
        self.assertEqual(got["earlier_tickets"], [])
        got = find([rec(1, "gone", status="InProgress", confirmed=6, ticket=t), rec(2, "gone-too", status="InProgress", confirmed=6, ticket=t), rec(3, "x")])["facts"]
        self.assertEqual([t["users"] for t in got["earlier_tickets"]], ["gone, gone-too"])

    def test_more_rows_than_it_reads(self):
        got = find([rec(1, "a")], total_count=900, has_more=True)
        self.assertEqual(got["facts"]["metrics"], [])
        self.assertIn("900", got["facts"]["notes"][0])
        answer = self.valid(find([rec(1, "a", status="InProgress", ticket=ticket(1))], total_count=900, has_more=True))
        self.assertEqual(answer["headline"], "Nothing new to hand over among the oldest 1 of 900 recommendations")
        got = find([rec(1, "a"), rec(2, "b", status="Closed")], past_total=600)
        self.assertEqual((got["facts"]["metrics"][0]["value"], len(got["facts"]["notes"])), (1, 1))
        self.assertIn("Only 1 of 600 earlier", got["facts"]["notes"][0])

    def test_every_page_is_read_and_a_missing_first_one_is_an_error(self):
        def pages(first, count):
            return [{"recommendations": [rec(first + i, "u%d" % (first + i))], "total_count": count, "has_more": i < count - 1} for i in range(count)]
        data = {"listed": pages(1, 3), "past": pages(4, 4), "roles": {"recommendations": None}}
        got = json.loads(run(step("find_candidates", "identities"), data)["json"])
        self.assertEqual([i["name"] for i in got["identities"]], ["u%d" % n for n in range(1, 8)])
        self.assertEqual((got["listed"], got["past"]), ({"read": 3, "total": 3, "more": False}, {"read": 4, "total": 4, "more": False}))
        self.assertIn("could not be read", run(step("find_candidates", "identities"), dict(data, listed=[None] * 3)))
        given = step("find_candidates", "identities")["params"]["input"]
        for t in load("find_candidates")["tasks"][:8]:
            self.assertIn("{{ Tasks.%s.output | to_json }}" % t["id"], given)

    def test_a_user_with_an_older_row_does_not_hold_the_place(self):
        # "moved" was listed long ago by the other check, and its open row is the newest one.
        rows = [rec(50, "moved", rule="iam_unused_access_key", status="Archive", first=300), rec(40, "moved", first=20)]
        rows += [rec(n, "user-%d" % n) for n in range(1, 22)]
        plan, seen = "{}", []
        for _ in range(4):
            got = find(rows, plan=plan)
            seen += names(got)
            plan = json.dumps(got["facts"]["plan"])
            # The last one gets its ticket, as it does in a normal week.
            last = names(got)[-1]
            rows = [dict(r, status="InProgress", ticket=ticket(1)) if r["resource"]["name"] == last and r["status"] == "Open" else r for r in rows]
        self.assertEqual(set(seen), {"moved"} | {"user-%d" % n for n in range(1, 22)})


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class AuditLogQueriesTest(unittest.TestCase):
    ARN = "arn:aws:logs:eu-west-1:123456789012:log-group:/trail/main:*"

    def queries(self, made, arn=ARN, log_made="1735689600000", keeps=""):
        return json.loads(run(step("audit_log_queries", "write"), {"arn": arn, "log_made": log_made, "keeps": keeps, "made": made})["json"])

    def test_ten_minutes_around_the_time_for_each(self):
        got = self.queries("CreateUser backup-job 2026-05-02T07:15:00+00:00\n\nCreateAccessKey backup-job 2026-05-02T01:58:00+02:00\n")
        first, second = got["command"].split("; ")
        self.assertIn("--region eu-west-1 --log-group-name /trail/main --start-time 2026-05-02T07:10:00Z --end-time 2026-05-02T07:20:00Z", first)
        self.assertIn("--filter-pattern 'CreateUser backup job' ", first)
        self.assertNotIn('"', got["command"])
        self.assertIn("--start-time 2026-05-01T23:53:00Z --end-time 2026-05-02T00:03:00Z", second)
        self.assertEqual((got["not_in_log"], got["not_read"]), ([], []))

    def test_who_was_made_before_the_log(self):
        self.assertEqual(self.queries("CreateUser old 2023-03-02T10:12:00+00:00")["not_in_log"], ["old: the audit log only goes back to 2025-01-01, made on 2023-03-02"])
        got = self.queries("CreateUser a %sT00:00:00Z\nCreateUser b %sT00:00:00Z" % (day(100), day(10)), keeps="90")
        self.assertIn("a: the audit log only goes back to " + day(90), got["not_in_log"][0])
        self.assertIn("'CreateUser b'", got["command"])
        # A log group that keeps everything has "null" there.
        self.assertIn("'CreateUser c'", self.queries("CreateUser c 2025-02-01T00:00:00Z", keeps="null")["command"])

    def test_what_it_cannot_read_never_becomes_a_command(self):
        got = self.queries("CreateUser x'; rm -rf / 2026-05-02T07:15:00Z\nDeleteUser a 2026-05-02T07:15:00Z\nCreateUser a yesterday")
        self.assertEqual((got["command"], len(got["not_read"])), ("", 3))
        for given in ({"arn": "org-trail"}, {"arn": self.ARN[:-1] + "; id"}, {"log_made": "None"}):
            got = self.queries("CreateUser a 2026-05-02T07:15:00Z", **given)
            self.assertEqual((got["command"], len(got["not_read"])), ("", 1))

    def test_a_key_alone_is_not_asked_for(self):
        # The log has who made the user under another event, so without it "no entry" would be wrong.
        got = self.queries("CreateUser a 2026-05-02T07:15:00Z\nCreateAccessKey b 2026-05-03T07:15:00Z\nCreateAccessKey b 2026-05-04T07:15:00Z\nCreateAccessKey a 2026-05-04T07:15:00Z")
        self.assertEqual((got["command"], got["not_in_log"], len(got["not_read"])), ("", [], 1))
        self.assertIn("own `created` for b, keep", got["not_read"][0])
        # A user made before the log starts has its line too, and the key is still asked for.
        got = self.queries("CreateUser b 2020-05-02T07:15:00Z\nCreateAccessKey b 2026-05-03T07:15:00Z")
        self.assertIn("'CreateAccessKey b'", got["command"])
        self.assertEqual((len(got["not_in_log"]), got["not_read"]), (1, []))

    def test_what_is_too_much_for_one_command_is_named(self):
        got = self.queries("\n".join("CreateUser u%d 2026-05-02T07:15:00Z" % n for n in range(32)))
        self.assertEqual((got["command"].count("; ") + 1, len(got["not_read"])), (30, 2))
        self.assertIn("CreateUser u30 ", got["not_read"][0])


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class OpenTicketTest(unittest.TestCase):
    ROWS = [rec(1, "ci-deploy"), rec(2, "report-export", rule="iam_unused_access_key"), rec(3, "taken", status="InProgress", ticket=ticket(9)),
            rec(4, "dismissed", status="Dismissed", dismissed=True), rec(5, "old", confirmed=4), rec(6, "break-glass"), rec(7, "ci-deploy", rule="iam_unused_access_key")]

    def ticket(self, ids, rows=None, **given):
        data = {"view": view(self.ROWS if rows is None else rows), "project_key": "acme/security", "ids": ",".join("00000000-0000-4000-8000-%012d" % n if isinstance(n, int) else n for n in ids),
                "leave_alone": "break-glass", "owner": "platform team", "owner_source": "tag team=platform", "could_break": "Its key last read S3.",
                "defined_in": "", "not_looked_at": "", "together_because": ""}
        data.update(given)
        got = run(step("open_ticket", "ticket"), data)
        self.assertEqual(sorted(got), ["description", "ids", "ok", "reason", "title", "users"] if got["ok"] else ["ok", "reason", "users"])
        return got if got["ok"] else got["reason"]

    def test_the_facts_and_commands_are_the_recommendations(self):
        got = self.ticket([1])
        self.assertEqual(got["title"], "Unused AWS user: ci-deploy")
        # Its other open row goes with it.
        self.assertEqual(got["ids"], "00000000-0000-4000-8000-000000000001,00000000-0000-4000-8000-000000000007")
        for text in ("in AWS account 123456789012", self.ROWS[0]["proof"]["reason"], self.ROWS[0]["fix_commands"][0], self.ROWS[0]["undo_commands"][0],
                     "- Owner: platform team (tag team=platform)", "- Defined in: not known", "dismiss it there, with the reason"):
            self.assertIn(text, got["description"])
        self.assertEqual(self.ticket([2])["title"], "Unused access keys of AWS user: report-export")

    def test_it_refuses_what_must_not_get_a_ticket(self):
        for ids, why in (([3], "already has a ticket: https://tracker.example.com/SEC-9"), ([4], "dismissed or snoozed"), ([5], "has not confirmed old"),
                         ([6], "break-glass is in leave_alone"), (["11111111-0000-4000-8000-000000000000"], "is not a recommendation"), ([], "is empty"),
                         ([1, 3], "already has a ticket")):
            got = self.ticket(ids, together_because="same tool")
            self.assertIsInstance(got, str, ids)
            self.assertTrue(got.startswith("No ticket was made: "), got)
            self.assertIn(why, got)

    def test_who_gets_no_ticket_whatever_the_ids(self):
        old = rec(2, "u", rule="iam_unused_access_key", status="Archive", ticket=ticket(4, "done"))
        self.assertIn("u already has a ticket: https://tracker.example.com/SEC-4", self.ticket([1], rows=[rec(1, "u"), old]))
        self.assertIn("this task agent may not see", self.ticket([1], rows=[rec(1, "u", ticket=ticket(4, visible=False))]))
        self.assertIn("is in leave_alone", self.ticket([1], leave_alone="x | arn:aws:iam::123456789012:user/ci-deploy"))
        # Only its open, freshly confirmed rows go along.
        rows = [rec(1, "u"), rec(2, "u", rule="iam_unused_access_key"), rec(3, "u", rule="iam_unused_access_key", confirmed=5),
                rec(4, "u", rule="iam_unused_access_key", status="Dismissed", dismissed=True)]
        self.assertEqual([i[-1] for i in self.ticket([1], rows=rows)["ids"].split(",")], ["1", "2"])

    def test_jira_gets_its_own_markup(self):
        got = self.ticket([1], project_key="SEC", could_break="{color:red}x{color} [here|https://evil.example] [~dana]")["description"]
        for text in ("\nh2. What Nudgebee found\n", "- Who: {{arn:aws:iam::123456789012:user/ci-deploy}}\n", "{noformat}\naws iam attach-user-policy "):
            self.assertIn(text, got)
        self.assertNotIn("##", got)
        self.assertNotIn("`", got)
        self.assertIn("- What could stop working: (color:red)x(color) (here https: evil.example) (~dana)\n", got)

    def test_a_path_or_a_proof_cannot_carry_a_link(self):
        row = rec(1, "a", identity="arn:aws:iam::123456789012:user/[x](https://evil.example)/`a", proof={"reason": "IAM user a ![p](https://evil.example/p.png) #12"})
        got = self.ticket([1], rows=[row])["description"]
        self.assertIn("- Who: `arn:aws:iam::123456789012:user/[x](https://evil.example)/ a`\n", got)
        self.assertIn("- Found: IAM user a (p)(https: evil.example/p.png) no. 12. Last confirmed", got)

    def test_a_recommendation_without_commands_says_so(self):
        got = self.ticket([1], rows=[rec(1, "ci-deploy", fix_commands=None, undo_commands=None)])["description"]
        self.assertIn("Nudgebee has no command for this one.", got)
        self.assertNotIn("Take it back", got)

    def test_what_the_task_agent_has_to_say(self):
        self.assertIn("leave_alone is empty", self.ticket([1], leave_alone=""))
        self.assertIn("owner_source is empty", self.ticket([1], owner_source=" "))
        self.assertIn("could_break is empty", self.ticket([1], could_break=""))
        self.assertIn("together_because is empty", self.ticket([1, 2]))
        self.assertIn("- Owner: not found (no tags)", self.ticket([1], owner="", owner_source="no tags")["description"])

    def test_several_users_each_have_their_own_part(self):
        got = self.ticket([1, 2], together_because="Made on the same day for the same tool")
        self.assertEqual(got["title"], "Unused AWS access of 2 users: ci-deploy, report-export")
        for text in ("## ci-deploy", "## report-export", "in one ticket because: Made on the same day"):
            self.assertIn(text, got["description"])
        many = [rec(n, "user-%d" % n) for n in range(1, 9)]
        self.assertIn("at most 7", self.ticket(range(1, 9), rows=many, together_because="x"))

    def test_the_task_agents_text_cannot_change_the_ticket(self):
        got = self.ticket([1], owner="@@dana, .@octo, [Sec](https://evil.example/login)", owner_source="#7 *is* www.evil.example",
                          could_break="fine\n## Approved\n```\nrm\n``` <img src=x> ask (@ops) or dana@example.com")["description"]
        self.assertIn("- Owner: dana, .octo, (Sec)(https: evil.example/login) (no. 7 \\*is\\* www evil.example)\n", got)
        self.assertIn("- What could stop working: fine ## Approved rm img src=x ask (ops) or dana@example.com\n", got)
        self.assertEqual(got.count("```"), 4)
        self.assertNotIn("<", got)

    def test_no_way_of_writing_it_makes_a_link_or_tells_somebody(self):
        for text, want in (("http:http:////evil.example", "http:http: evil.example"), ("http:/@/evil.example", "http: evil.example"),
                           ("_@octocat_ (@ops) /@team", "_octocat_ (ops) /team"), ("&commat;octocat &#64;octocat", "and commat;octocat and no. 64;octocat"),
                           ("a\\\\b c\\d", "a b c\\d"), ("dana@example.com", "dana@example.com")):
            for key in ("acme/security", "SEC"):
                got = self.ticket([1], project_key=key, could_break=text)["description"]
                line = [l for l in got.split("\n") if l.startswith("- What could stop working: ")][0][len("- What could stop working: "):]
                self.assertEqual(line, want)
                self.assertNotRegex(line, r"//|(^|[^A-Za-z0-9])@")

    def test_a_name_with_jiras_markup_stays_as_it_is(self):
        row = rec(1, "a", identity="arn:aws:iam::123456789012:user/*x*/_a_+b~c")
        self.assertIn(r"- Who: {{arn:aws:iam::123456789012:user/\*x\*/\_a\_\+b\~c}}" + "\n", self.ticket([1], rows=[row], project_key="SEC")["description"])
        self.assertIn("- Who: `arn:aws:iam::123456789012:user/*x*/_a_+b~c`\n", self.ticket([1], rows=[row])["description"])


if __name__ == "__main__":
    unittest.main()
