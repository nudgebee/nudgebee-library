"""create_rule measures a rule with measure_rule's own steps before it creates it: they must not drift."""

import os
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


if __name__ == "__main__":
    unittest.main()
