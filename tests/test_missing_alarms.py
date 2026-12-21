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
        self.assertEqual([t["type"] for t in create["tasks"][len(prove_ids):]], ["alerts.create_rule"])

    def test_create_rule_takes_every_input_prove_rule_reads(self):
        prove = {i["id"]: i for i in load("prove_rule")["definition"]["inputs"]}
        create = {i["id"]: i for i in load("create_rule")["definition"]["inputs"]}
        for name, spec in prove.items():
            self.assertIn(name, create)
            # create_rule may require an input prove_rule leaves optional, never default it differently.
            if not create[name].get("required"):
                self.assertEqual(create[name].get("default"), spec.get("default"), name)

    def test_create_rule_asks_everywhere(self):
        self.assertEqual(load("create_rule")["mode"], {"prod": "ask", "non_prod": "ask"})


if __name__ == "__main__":
    unittest.main()
