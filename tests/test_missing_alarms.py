"""create_rule measures a rule with measure_rule's own steps before it creates it: they must not drift."""

import json
import os
import shutil
import subprocess
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTOMATIONS = os.path.join(ROOT, "bees", "missing_alarms", "automations")


def load(name):
    with open(os.path.join(AUTOMATIONS, name + ".yaml")) as f:
        return yaml.safe_load(f)


class MissingAlarmsProofTest(unittest.TestCase):
    def test_create_rule_measures_with_measure_rules_steps(self):
        prove = load("measure_rule")["definition"]
        create = load("create_rule")["definition"]
        prove_ids = [t["id"] for t in prove["tasks"]]
        self.assertEqual(create["tasks"][: len(prove_ids)], prove["tasks"])
        rest = create["tasks"][len(prove_ids):]
        self.assertEqual([t["type"] for t in rest], ["data.transform", "alerts.create_rule"])
        # What ships is what was measured.
        for key in ("alert", "expr", "for", "severity"):
            self.assertIn("Tasks.decide.output.data.body.", rest[1]["params"][key], key)

    def test_create_rule_takes_every_input_measure_rule_reads(self):
        prove = {i["id"]: i for i in load("measure_rule")["definition"]["inputs"]}
        create = {i["id"]: i for i in load("create_rule")["definition"]["inputs"]}
        for name, spec in prove.items():
            self.assertIn(name, create)
            # create_rule may require an input measure_rule leaves optional, never default it differently.
            if not create[name].get("required"):
                self.assertEqual(create[name].get("default"), spec.get("default"), name)

    def test_scan_and_measure_use_the_same_days_and_workload(self):
        # A rule is judged on the days find_gaps listed: both end at the last full hour, and both name
        # a workload by the same labels in the same order.
        texts = [open(os.path.join(AUTOMATIONS, n + ".yaml")).read() for n in ("find_gaps", "measure_rule")]
        labels = '["k8s_deployment_name", "deployment", "app", "service_name", "service", "job"]'
        for text in texts:
            self.assertIn("Math.floor(Date.now() / 3600000) * 3600", text)
            self.assertIn("var LABELS = " + labels, text)
            self.assertIn("sum by (" + labels[1:-1].replace('"', "") + ")", text)

    def test_an_earlier_install_can_update(self):
        # A new required setting blocks the update of an install that has no value for it.
        with open(os.path.join(ROOT, "bees", "missing_alarms", ".bee", "bee.yaml")) as f:
            settings = yaml.safe_load(f)["settings"]
        self.assertEqual([k for k, v in settings.items() if v.get("required")], [])

    def test_changes_ask_everywhere(self):
        for name in ("create_rule", "remove_rule"):
            self.assertEqual(load(name)["mode"], {"prod": "ask", "non_prod": "ask"}, name)

    def test_the_verdict_step_always_runs(self):
        # An empty for-each is skipped, and a skipped step skips every later step without an if.
        decide = [t for t in load("measure_rule")["definition"]["tasks"] if t["id"] == "decide"][0]
        self.assertEqual(decide.get("if"), "true")


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class FindGapsDecideTest(unittest.TestCase):
    """What find_gaps says of a namespace whose failures it could or could not judge."""

    NS = "payments"
    END = 1767225600

    def decide(self, now, values=(), names=(), not_read=(), alerts_read=True, alerts=None):
        step = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "decide"][0]
        data = {
            "window": {"ns": self.NS, "end_unix": self.END},
            "pick": {"names": list(names), "not_read": list(not_read) or None},
            "names_status": "COMPLETED", "values_status": "COMPLETED", "now_status": "COMPLETED",
            "names_error": "", "values_error": "", "now_error": "",
            # The platform's to_json writes an empty list as null.
            "values": list(values), "alerts_read": alerts_read, "alerts": alerts,
            "now": [{"query_key": k, "payload": [{"metric": {}, "values": [v]}] if v else []} for k, v in now.items()],
        }
        script = "var data = %s; console.log(JSON.stringify(%s));" % (json.dumps(data), step["params"]["expression"].strip().rstrip(";"))
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def test_every_workload_kind_counts_as_running(self):
        for kind in ("deployments", "statefulsets", "daemonsets"):
            got = self.decide({kind: 1})
            self.assertEqual((got["status"], got["no_app_metrics"], got["running_workloads"]), ("no_history", True, 1), kind)
            self.assertIn("for its 1 running workload,", got["results"][0]["sentence"])
            # Not judged, so never listed as checked: its open findings stay.
            self.assertEqual(got["checked"], [], kind)
            self.assertEqual([(r["target"], r["check"]) for r in got["skipped"]], [(self.NS, "find_gaps")], kind)

    def test_no_metrics_here_does_not_say_no_alert_covers_it(self):
        # The namespace may report to a store Nudgebee does not read, with alerts of its own there.
        sentence = self.decide({"statefulsets": 1})["results"][0]["sentence"]
        self.assertNotIn("no alert", sentence.lower())
        self.assertIn("Alerts that read another store may still cover them.", sentence)

    def test_window_asks_for_every_workload_kind(self):
        window = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "window"][0]["params"]["expression"]
        for metric in ("kube_deployment_status_replicas_available", "kube_statefulset_status_replicas_ready", "kube_daemonset_status_number_ready"):
            self.assertIn("count(" + metric + "{namespace=", window)

    def test_nothing_running_is_not_a_clean_namespace(self):
        got = self.decide({})
        self.assertEqual((got["status"], got["no_app_metrics"], got["results"], got["checked"]), ("no_history", False, [], []))
        self.assertEqual(got["skipped"][0]["check"], "find_gaps")

    def test_metrics_that_arrive_close_the_no_metrics_finding(self):
        arrives = {"target": self.NS, "check": "no_app_metrics"}
        early = self.decide({"own": 9, "deployments": 2, "h00": 5, "h01": 5})
        self.assertEqual(early["status"], "too_early")
        self.assertEqual(early["checked"], [arrives])
        self.assertEqual(early["skipped"][0]["check"], "find_gaps")
        judged = self.decide({"own": 9, "deployments": 2, "h00": 5, "h01": 5, "h02": 5})
        self.assertEqual((judged["status"], judged["skipped"]), ("ok", []))
        self.assertEqual(judged["checked"], [arrives, {"target": self.NS, "check": "find_gaps"}])
        # Days are kept, but nothing arrives now: judged on them, and not said to arrive.
        stopped = self.decide({"deployments": 2, "h01": 5, "h02": 5})
        self.assertEqual((stopped["status"], stopped["checked"]), ("ok", [{"target": self.NS, "check": "find_gaps"}]))
        # Metrics without a counter: they arrive, and there is nothing to judge.
        gauges = self.decide({"own": 9, "deployments": 2})
        self.assertEqual((gauges["status"], gauges["no_app_metrics"], gauges["checked"]), ("no_history", False, [arrives]))

    def test_a_refused_query_says_nothing_of_the_namespace(self):
        step = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "decide"][0]
        data = {"window": {"ns": self.NS, "end_unix": self.END}, "names_status": "FAILED", "names_error": "too big"}
        script = "var data = %s; console.log(JSON.stringify(%s));" % (json.dumps(data), step["params"]["expression"].strip().rstrip(";"))
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual((got["status"], got["checked"]), ("query_refused", []))
        self.assertEqual(got["skipped"], [{"target": self.NS, "check": "find_gaps", "reason": got["reason"]}])

    def test_a_judged_failure_is_still_listed(self):
        day = 86400
        ts = [self.END - i * day for i in (2, 1, 0)]
        values = [{"query_key": "m00", "payload": [{"metric": {"app": "api"}, "timestamps": ts, "values": [0, 40, 2]}]}]
        got = self.decide({"own": 9, "h00": 5, "h01": 5, "h02": 5}, values, ["payments_dropped_total"])
        self.assertEqual([(g["key"], g["total"], g["days"]) for g in got["gaps"]], [("api|payments_dropped_total", 42, [0, 40, 2])])

    def failures(self, count):
        ts = [self.END - i * 86400 for i in (2, 1, 0)]
        names = ["payments_step%d_dropped_total" % i for i in range(count)]
        values = [{"query_key": "m%02d" % i, "payload": [{"metric": {"app": "api"}, "timestamps": ts, "values": [0, 40 * (i + 1), 2]}]} for i in range(count)]
        return {"now": {"own": 9, "h00": 5, "h01": 5, "h02": 5}, "values": values, "names": names}

    def test_no_alerts_is_not_alerts_that_could_not_be_read(self):
        none = self.decide(**self.failures(1))["gaps"][0]
        self.assertEqual(none["alerts_status"], "not_matched")
        self.assertIn("No alert received in that time names this workload.", none["sentence"])
        failed = self.decide(**self.failures(1), alerts_read=False)["gaps"][0]
        self.assertEqual(failed["alerts_status"], "not_read")
        self.assertIn("could not be read", failed["sentence"])
        named = self.decide(**self.failures(1), alerts=[{"key": ["api", "ApiDown"], "events": 4, "buckets_active": 2}])["gaps"][0]
        self.assertIn("ApiDown (4)", named["sentence"])

    def test_alerts_read_comes_from_the_step_not_from_its_list(self):
        step = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "decide"][0]
        self.assertIn('"alerts_read": {% if Tasks.alerts.status == \'COMPLETED\'', step["params"]["input"])

    def test_what_was_not_listed_is_said_in_one_sentence(self):
        everything = self.decide(**self.failures(2))
        self.assertEqual((everything["not_listed"], everything["names_not_read"]), ("", []))
        got = self.decide(**self.failures(11), not_read=["payments_x_failed_total"])
        self.assertEqual((len(got["gaps"]), len(got["cut"])), (8, 3))
        self.assertEqual(got["not_listed"], "In payments, there was no room for everything: 3 more failures found but not listed, 1 failure metric not read.")
        self.assertEqual(self.decide(**self.failures(9))["not_listed"], "In payments, there was no room for everything: 1 more failure found but not listed.")


@unittest.skipUnless(shutil.which("node"), "needs node to run the steps' scripts")
class RuleVerdictTest(unittest.TestCase):
    """What the measurement says of a rule, from its steps' own scripts and made-up firings. create_rule's
    steps are run: they are measure_rule's (see above), and its gate is what lets a rule be created."""

    RISES = [0, 0, 0, 0, 0, 0, 0, 0, 0, 140, 0, 0, 95, 0]
    API = {"namespace": "payments", "k8s_deployment_name": "payments-api"}
    WORKER = {"namespace": "payments", "k8s_deployment_name": "payments-worker"}

    # firings: [labels, first minute, minutes] from the start of the 14 days; counters: [labels, rises].
    SCRIPT = """
      var c = %s, step = 30;
      function run(id, data) { return new Function("data", "return " + c.steps[id])(data); }
      var plan = run("plan", { alert: "PaymentsDropping", expr: "payments_dropped_total > 0", "for": "5m", severity: "warning",
                               ns: "payments", metric: "payments_dropped_total", workload: "payments-api" });
      if (plan.body.step !== step) throw new Error("the default step is " + plan.body.step);
      var end = plan.end_unix, begin = end - 14 * 86400;
      function points(f, from, to) {
        var out = [], first = begin + f[1] * 60;
        for (var t = from; t <= to; t += step) if (t >= first && t < first + f[2] * 60) out.push(t);
        return out;
      }
      function key(p, i) { return p + (i < 10 ? "0" : "") + i; }
      var noise = [], history = [];
      for (var k = 0; k < 14; k++) {
        var to = end - k * 86400;
        noise.push({ query_key: key("d", k), payload: c.firings.map(function (f) { return { metric: f[0], values: [points(f, to - 86400 + step, to).length] }; })
          .filter(function (r) { return r.values[0] > 0; }) });
        history.push({ query_key: key("h", k), payload: k < c.history ? [{ metric: {}, values: [5] }] : [] });
      }
      var days = run("days", { end: end, status: "COMPLETED", metrics: noise });
      var episodes = days.list.map(function (d) {
        var payload = c.firings.map(function (f) {
          var ts = points(f, Date.parse(d.start) / 1000, Date.parse(d.end) / 1000);
          return { metric: f[0], timestamps: ts, values: ts.map(function () { return 6; }) };
        });
        return { key: d.key, status: "COMPLETED", runs: JSON.stringify(run("runs", { step: step, status: "COMPLETED", metrics: [{ payload: payload }] })) };
      });
      var counter = [{ payload: c.counters.map(function (s) {
        return { metric: s[0], timestamps: s[1].map(function (_, i) { return end - (13 - i) * 86400; }), values: s[1] };
      }) }];
      var got = run("decide", { plan: plan, noise_status: "COMPLETED", noise_error: "", fired: days.fired, history_status: "COMPLETED",
                                history: history, counter_status: "COMPLETED", counter: counter, episodes: episodes });
      try { run("gate", got); got.created = true; } catch (e) { got.created = false; }
      console.log(JSON.stringify(got));
    """

    def measure(self, firings, counters=None, history=14):
        steps = {}
        for task in load("create_rule")["definition"]["tasks"]:
            for t in [task] + (task["params"].get("tasks") or []):
                if t["type"] == "data.transform":
                    steps[t["id"]] = t["params"]["expression"].strip()
        case = {"steps": steps, "firings": firings, "history": history,
                "counters": counters or [[{"k8s_deployment_name": "payments-api"}, self.RISES]]}
        out = subprocess.run(["node", "-"], input=self.SCRIPT % json.dumps(case), capture_output=True, text=True, check=True)
        got = json.loads(out.stdout)
        self.assertEqual(got["created"], got["verdict"] == "usable")
        return got

    @staticmethod
    def at(day, hour=0):
        return (day * 24 + hour) * 60

    def test_a_rule_that_fires_on_the_failure_is_usable(self):
        got = self.measure([[self.API, self.at(9, 5), 20], [self.API, self.at(12, 5), 10]])
        self.assertEqual((got["verdict"], got["firings"]), ("usable", 2))
        self.assertIn("(the counter rose by 140 there that day)", got["results"][0]["sentence"])

    def test_the_measurement_says_which_days_it_read(self):
        # The plan keeps the rule and its sentence for days: "the last 14 days" would soon be wrong.
        for firings, verdict in (([[self.API, self.at(9, 5), 20]], "usable"), ([], "never_fired")):
            got = self.measure(firings)
            self.assertEqual(got["verdict"], verdict)
            self.assertRegex(got["on"], r"^\d{4}-\d\d-\d\d$")
            self.assertIn("in the 14 days to " + got["on"][5:], got["results"][0]["sentence"])
            self.assertNotIn("in the last", got["results"][0]["sentence"])

    def test_a_rule_that_never_clears_is_not_usable(self):
        # One firing however long it lasts, so the number of firings alone lets it through.
        for name, start, minutes in (("always on", 0, self.at(14)), ("on since the failure", self.at(9, 5), self.at(5)),
                                     ("days before the failure", self.at(7), self.at(3))):
            got = self.measure([[self.API, start, minutes]])
            self.assertEqual((got["verdict"], got["firings"]), ("too_noisy", 1), name)
            self.assertIn("Fires while nothing fails", got["reason"], name)

    def test_always_on_is_not_usable_when_the_counter_rises_every_day(self):
        rises = [[{"k8s_deployment_name": "payments-api"}, [10] * 13 + [400]]]
        got = self.measure([[self.API, 0, self.at(14)]], rises)
        self.assertEqual(got["verdict"], "too_noisy")
        self.assertIn("Stays on too long", got["reason"])

    def test_a_failure_that_lasts_may_fire_for_as_long(self):
        rises = [[{"k8s_deployment_name": "payments-api"}, [0] * 8 + [300, 900, 200, 0, 0, 0]]]
        # Two days and a half, and the hour its window needs to clear after midnight (the half minute is one evaluation).
        got = self.measure([[self.API, self.at(8, 13), self.at(2, 12) + 0.5]], rises)
        self.assertEqual((got["verdict"], got["quiet_day_minutes"]), ("usable", 60))

    def test_another_workloads_firing_is_not_this_ones(self):
        got = self.measure([[self.WORKER, self.at(9, 5), 20]])
        self.assertEqual(got["verdict"], "missed_worst_day")
        # Both fire: usable, and each firing is told with its own counter's rise.
        both = [[{"k8s_deployment_name": "payments-api"}, self.RISES], [{"k8s_deployment_name": "payments-worker"}, [0] * 5 + [70] + [0] * 8]]
        got = self.measure([[self.WORKER, self.at(5, 5), 20], [self.API, self.at(9, 5), 20]], both)
        self.assertEqual((got["verdict"], got["quiet_day_minutes"]), ("usable", 0))
        self.assertIn('payments-worker"} (the counter rose by 70 there that day)', got["results"][0]["sentence"])

    def test_a_rule_without_a_workload_label_is_judged_on_all_of_them(self):
        for labels in ({"namespace": "payments"}, {}):
            self.assertEqual(self.measure([[labels, self.at(9, 5), 20]])["verdict"], "usable", labels)
        self.assertEqual(self.measure([[{"namespace": "shop"}, self.at(9, 5), 20]])["verdict"], "missed_worst_day")


if __name__ == "__main__":
    unittest.main()
