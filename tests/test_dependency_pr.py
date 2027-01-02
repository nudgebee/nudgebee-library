"""Dependency PR Reviewer: post_verdict posts on the commit the agent judged, and says why when it doesn't (#51018).

The agent types head_sha and pr_number itself, copied from its listing. On prod it once passed PR #3's head with a
made-up middle (GARBLED below) and the verdict was skipped as "moved on". A copy cut short or wrong after the 7th
character still names the same commit, so it must not be skipped.

Rendered with jinja2. The server renders with gonja, so the custom filters the body uses are copied below and numbers
come in as floats, as JSON reaches the server (a pull request number 2 arrives as 2.0).
"""

import json
import os
import re
import unittest

import yaml

try:
    import jinja2
except ImportError:  # CI installs it; without it the test is skipped, like the node-based tests without node
    jinja2 = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "bees", "dependency_pr", "automations", "post_verdict.yaml")) as f:
    DEFINITION = yaml.safe_load(f)["definition"]
TASKS = {t["id"]: t for t in DEFINITION["tasks"]}

REPO = "acme/api"
HEAD = "bf16fcbc844d958c3c18797e95752d9e157ba723"  # PR #3 in the ticket: its only commit
GARBLED = "bf16fcbc844d958c3c8994c8550e9d9e157ba723"  # what the 11:30 run passed: 40 characters, the middle made up
OTHER = "8e95ad3d2da85b08197c06e9724ac94835a59d85"  # PR #2's head after Dependabot rebased it
MARKER = re.compile(r"<!-- nudgebee-dependency-pr v1 head=(\S*) ")


def _go_replacement(repl):
    # Go's $1 / ${1} group references, in Python's syntax.
    return re.sub(r"\$\{?(\d+)\}?", r"\\g<\1>", repl)


def _environment():
    env = jinja2.Environment(undefined=jinja2.Undefined)
    env.filters["regex_replace"] = lambda s, pattern, repl: re.sub(pattern, _go_replacement(repl), str(s))
    env.filters["regex_search"] = lambda s, pattern: (re.search(pattern, str(s)) or [""])[0]
    env.filters["from_json"] = json.loads
    return env


def post_verdict(head_sha, pr_number=3.0, pr_head=HEAD, author="dependabot[bot]"):
    """One run: the pull step read the pull request; returns what the post step got, or None, and the output."""
    env = _environment()
    inputs = {i["id"]: i.get("default") for i in DEFINITION["inputs"]}
    inputs.update({
        "repo": REPO, "pr_number": pr_number, "head_sha": head_sha, "verdict": "safe",
        "updates": [json.dumps({"name": "certifi", "from": "2023.7.22", "to": "2026.11.20", "type": "major",
                                "notes_url": "https://github.com/certifi/python-certifi/releases", "uses": []})],
    })
    tasks = {"pull": {"status": "COMPLETED",
                      "output": {"number": pr_number, "author": author, "head_sha": pr_head, "title": "Bump certifi"}}}
    ctx = {"Inputs": inputs, "Tasks": tasks, "Install": {"integrations": {"repos": {"id": "gh-1"}}}}

    def render(template):
        return env.from_string(template).render(ctx)

    post = TASKS["post"]
    posted = None
    # The engine runs a step when its "if" renders to true, in any case.
    if render(post["if"]).strip().lower() == "true":
        posted = {k: render(post["params"][k]) for k in ("repo", "pr_number", "commit_id", "body")}
        tasks["post"] = {"status": "COMPLETED", "output": {
            "review_id": 7.0, "review_url": "https://github.com/acme/api/pull/3#pullrequestreview-7",
            "posted": 0.0, "moved_to_body": 0.0}}
    else:
        tasks["post"] = {"status": "SKIPPED"}
    output = {k: render(v) for k, v in DEFINITION["output"].items()}
    return posted, output


@unittest.skipUnless(jinja2, "needs jinja2 to render the automation's templates")
class PostedOnTheJudgedCommitTest(unittest.TestCase):
    def assert_posted_on_head(self, head_sha):
        posted, output = post_verdict(head_sha)
        self.assertIsNotNone(posted, f"not posted for head_sha {head_sha!r}: {output['skipped_because']}")
        self.assertEqual(posted["commit_id"], HEAD)
        self.assertEqual(MARKER.search(posted["body"]).group(1), HEAD)
        self.assertEqual(output["result"], "commented")
        self.assertEqual(output["posted"], "True")
        self.assertEqual(output["skipped_because"], "")

    def test_the_copy_the_prod_run_passed(self):
        self.assert_posted_on_head(GARBLED)

    def test_the_full_sha(self):
        self.assert_posted_on_head(HEAD)

    def test_a_copy_cut_to_seven_characters(self):
        self.assert_posted_on_head("bf16fcb")

    def test_a_copy_cut_to_twelve_characters(self):
        self.assert_posted_on_head("bf16fcbc844d")

    def test_a_copy_wrong_after_the_seventh_character(self):
        self.assert_posted_on_head(HEAD[:-2] + "32")

    def test_a_copy_in_upper_case(self):
        self.assert_posted_on_head(HEAD.upper())

    def test_a_copy_with_a_trailing_newline(self):
        self.assert_posted_on_head(HEAD + "\n")


@unittest.skipUnless(jinja2, "needs jinja2 to render the automation's templates")
class SkippedWithTheRightReasonTest(unittest.TestCase):
    def test_a_pull_request_that_moved_on(self):
        posted, output = post_verdict(HEAD, pr_head=OTHER)
        self.assertIsNone(posted)
        self.assertEqual(output["result"], "skipped")
        self.assertEqual(output["posted"], "False")
        self.assertEqual(output["skipped_because"],
                         "acme/api#3 is at 8e95ad3, not bf16fcb: it moved on, or pr_number or head_sha is wrong")

    def test_the_wrong_pull_request_number(self):
        # The agent judged #3 and passed its head with pr_number 2, which arrives as 2.0.
        posted, output = post_verdict(HEAD, pr_number=2.0, pr_head=OTHER)
        self.assertIsNone(posted)
        self.assertEqual(output["skipped_because"],
                         "acme/api#2 is at 8e95ad3, not bf16fcb: it moved on, or pr_number or head_sha is wrong")

    def test_a_copy_shorter_than_seven_characters(self):
        posted, output = post_verdict("bf16")
        self.assertIsNone(posted)
        self.assertEqual(output["skipped_because"], 'head_sha "bf16" is too short to name a commit')

    def test_a_pull_request_someone_else_opened(self):
        posted, output = post_verdict(HEAD, author="alice")
        self.assertIsNone(posted)
        self.assertEqual(output["skipped_because"], "not a Dependabot pull request")


if __name__ == "__main__":
    unittest.main()
