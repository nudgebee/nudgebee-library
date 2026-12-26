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

    def decide(self, now, values=(), names=()):
        step = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "decide"][0]
        data = {
            "window": {"ns": self.NS, "end_unix": self.END},
            "pick": {"names": list(names), "not_read": []},
            "names_status": "COMPLETED", "values_status": "COMPLETED", "now_status": "COMPLETED",
            "names_error": "", "values_error": "", "now_error": "",
            "values": list(values), "alerts": [],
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


if __name__ == "__main__":
    unittest.main()
