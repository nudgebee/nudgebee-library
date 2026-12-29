"""DORA Metrics: the filters that pick a deploy's pull request, and the image test its queries share."""

import json
import os
import re
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, "bees", "dora_metrics", "skills")
SHA = "ca25bb489480ad022bdf85f94e6b2716279597f1"
DEPLOYED = 1797832800  # 2026-12-21T06:00:00Z


def skill(name):
    with open(os.path.join(SKILLS, name, "SKILL.md")) as f:
        return f.read()


def pick(program, answer, sha=SHA):
    program = program.replace("<sha>", sha).replace("<first_ran>", str(DEPLOYED))
    out = subprocess.run(["jq", "-r", program], input=json.dumps(answer), capture_output=True, text=True, check=True)
    return out.stdout.strip()


@unittest.skipUnless(shutil.which("jq"), "jq is not installed")
class PullRequestOfADeployTest(unittest.TestCase):
    def filters(self):
        text = skill("lead-time")
        github = re.search(r"commits/<sha>/pulls --jq '([^']+)'", text).group(1)
        gitlab = re.search(r"commits/<sha>/merge_requests\" \| jq -r '([^']+)'", text).group(1)
        return [(github, "number", ""), (gitlab, "iid", ".123")]

    def test_only_one_merged_before_the_deploy_that_made_the_commit(self):
        for program, key, fraction in self.filters():
            def pr(n, merged, commit="0" * 40):
                return {key: n, "merged_at": merged and merged + fraction + "Z", "merge_commit_sha": commit}

            still_open = pr(1, None)
            later = pr(2, "2026-12-22T08:32:07", SHA)
            other = pr(3, "2026-12-20T01:00:00")
            own = pr(4, "2026-12-21T03:23:53", SHA)
            self.assertEqual(pick(program, [still_open, later, other, own]), "4", key)
            self.assertEqual(pick(program, [still_open, later, other, own], SHA[:9]), "4", key)
            self.assertEqual(pick(program, [still_open, other]), "3", key)
            self.assertEqual(pick(program, [still_open, later]), "", key)
            self.assertEqual(pick(program, []), "", key)


class ImageChangeQueriesTest(unittest.TestCase):
    def test_every_query_tests_the_image_the_same_way(self):
        # Lead time reads the deploys count-deploys counted.
        test = '@.path like_regex "^spec[.]template[.]spec[.]containers.*[.]image$" && @.old != @.new'
        self.assertEqual(skill("count-deploys").count(test), 2)
        self.assertEqual(skill("lead-time").count(test), 2)

    def test_queries_have_no_backslash(self):
        # events_execute strips backslashes from a query.
        for name in ("count-deploys", "lead-time"):
            for query in re.findall(r"```\n(SELECT.*?)```", skill(name), re.S):
                self.assertNotIn("\\", query, name)


if __name__ == "__main__":
    unittest.main()
