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


if __name__ == "__main__":
    unittest.main()
