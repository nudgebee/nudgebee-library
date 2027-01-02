"""This version of On-Call Responder only practises: nothing in the pack can open a channel, tag a person or change a system."""

import glob
import os
import unittest

import yaml

PACK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bees", "on_call_responder")
ALLOWED = {"events.get_analysis", "notifications.im", "notifications.read_thread"}


def tasks():
    for path in glob.glob(os.path.join(PACK, "automations", "*.yaml")):
        with open(path) as f:
            yield from yaml.safe_load(f)["definition"]["tasks"]


class PracticeOnly(unittest.TestCase):
    def test_only_reads_and_posts(self):
        self.assertEqual(ALLOWED, {t["type"] for t in tasks()})

    def test_what_the_agent_writes_is_escaped(self):
        posts = [t["params"]["message"] for t in tasks() if "Inputs.text" in str(t["params"])]
        self.assertEqual(2, len(posts))
        for message in posts:
            self.assertIn("replace('<', '&lt;')", message)


class Triggers(unittest.TestCase):
    def test_every_alert_trigger_shares_the_rank_and_the_key(self):
        """A raised alert is caught later, and an alert already decided on is not run again."""
        with open(os.path.join(PACK, "triggers", "triggers.yaml")) as f:
            events = [t for t in yaml.safe_load(f)["triggers"] if t["type"] == "event"]
        self.assertEqual(
            ["event.created", "investigation.completed", "investigation.failed"], [t["params"]["on"] for t in events]
        )
        self.assertEqual(1, len({t["params"]["filter"] for t in events}))
        self.assertEqual(1, len({t["dedupe"] for t in events}))


if __name__ == "__main__":
    unittest.main()
