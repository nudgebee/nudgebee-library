"""create_rule measures a rule with prove_rule's own steps before it creates it: they must not drift."""

import os
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTOMATIONS = os.path.join(ROOT, "bees", "missing_alarms", "automations")


def load(name):
    with open(os.path.join(AUTOMATIONS, name + ".yaml")) as f:
        return yaml.safe_load(f)


class MissingAlarmsProofTest(unittest.TestCase):
    def test_create_rule_measures_with_prove_rules_steps(self):
        prove = load("prove_rule")["definition"]
        create = load("create_rule")["definition"]
        prove_ids = [t["id"] for t in prove["tasks"]]
        self.assertEqual(create["tasks"][: len(prove_ids)], prove["tasks"])
        rest = create["tasks"][len(prove_ids):]
        self.assertEqual([t["type"] for t in rest], ["data.transform", "alerts.create_rule"])
        # What ships is what was measured.
        for key in ("alert", "expr", "for", "severity"):
            self.assertIn("Tasks.decide.output.data.body.", rest[1]["params"][key], key)

    def test_create_rule_takes_every_input_prove_rule_reads(self):
        prove = {i["id"]: i for i in load("prove_rule")["definition"]["inputs"]}
        create = {i["id"]: i for i in load("create_rule")["definition"]["inputs"]}
        for name, spec in prove.items():
            self.assertIn(name, create)
            # create_rule may require an input prove_rule leaves optional, never default it differently.
            if not create[name].get("required"):
                self.assertEqual(create[name].get("default"), spec.get("default"), name)

    def test_the_case_is_read_from_a_received_alert(self):
        # The alert is looked up by its id and its workload and time come from that lookup: none can
        # be typed, and an id that is not an alert of the account fails the run.
        for name in ("prove_rule", "create_rule"):
            definition = load(name)["definition"]
            inputs = {i["id"]: i for i in definition["inputs"]}
            self.assertTrue(inputs["case_event_id"]["required"], name)
            for typed in ("alert_time", "case_workload", "case_namespace"):
                self.assertNotIn(typed, inputs, name)
            case = definition["tasks"][0]
            self.assertEqual(case["type"], "events.get_analysis", name)
            self.assertNotIn("failure_policy", case, name)

    def test_changes_ask_everywhere(self):
        for name in ("create_rule", "remove_rule"):
            self.assertEqual(load(name)["mode"], {"prod": "ask", "non_prod": "ask"}, name)

    def test_the_verdict_step_always_runs(self):
        # An empty for-each is skipped, and a skipped step skips every later step without an if.
        decide = [t for t in load("prove_rule")["definition"]["tasks"] if t["id"] == "decide"][0]
        self.assertEqual(decide.get("if"), "true")


if __name__ == "__main__":
    unittest.main()
