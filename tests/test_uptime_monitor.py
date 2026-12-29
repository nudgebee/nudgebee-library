"""Uptime Monitor: one slow answer is probed again before it becomes a latency warning."""

import json
import os
import shutil
import subprocess
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(ROOT, "bees", "uptime_monitor", "automations", "check_urls.yaml")) as f:
    TASKS = {t["id"]: t for t in yaml.safe_load(f)["definition"]["tasks"]}
PROBE = {t["id"]: t for t in TASKS["probe_each"]["params"]["tasks"]}
URL = "https://api.example.com/health"


def run(task, data):
    script = "const data = %s; process.stdout.write(JSON.stringify(%s));" % (
        json.dumps(data), task["params"]["expression"].strip().rstrip(";"))
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def http(ms, ok=True):
    return {"ok": ok, "status_code": 200 if ok else 503, "latency_ms": ms, "keyword_matched": True, "error": ""}


def sweep(first, second=None, urls=URL, warn=2000, plan=None):
    """One sweep of one endpoint. Returns the first evaluation and the automation's output."""
    parsed = run(TASKS["parse"], {"urls": urls, "timeout_seconds": 10, "retries": 2, "latency_warning_ms": warn})
    target = parsed["targets"][0]
    e1 = run(PROBE["eval_1"], {"target": target, "http_st": "COMPLETED", "http_err": "", "http": first})
    row = run(PROBE["summarize"], {
        "target": target, "e1_st": "COMPLETED", "e1": e1, "e2_st": "SKIPPED", "e2": None, "e3_st": "SKIPPED", "e3": None,
        "slow_st": "COMPLETED" if second else "SKIPPED", "slow": second, "ssl_st": "SKIPPED", "ssl": None,
        "dns_st": "SKIPPED", "dns": None, "tcp_st": "SKIPPED", "tcp": None})
    out = run(TASKS["aggregate"], {
        "checked_at": "2026-01-02T03:04:05Z", "invalid": [], "plan_json": json.dumps(plan or {}), "is_scheduled": True,
        "latency_warning_ms": warn, "ssl_expiry_warning_days": 14, "rows": [{"result": json.dumps(row)}]})
    return e1, json.loads(out)


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class SlowAnswerTest(unittest.TestCase):
    def test_slow_once_is_not_a_warning_and_the_reading_is_kept(self):
        e1, out = sweep(http(2055), http(54))
        self.assertTrue(e1["slow"])
        self.assertFalse(out["needs_ai"])
        answer = out["answer"]
        self.assertEqual(answer["verdict"], "all_up")
        self.assertEqual([f["check"] for f in answer["findings"]], ["status"])
        self.assertIn({"target": "api.example.com/health", "check": "latency"}, answer["checked"])
        self.assertIn({"target": "api.example.com/health", "metric": "response_time_ms", "value": 2055}, answer["metrics"])
        self.assertIn("in 54 ms; the first answer took 2055 ms", answer["evidence"][0]["claim"])
        self.assertEqual((out["results"][0]["latency_ms"], out["results"][0]["slow_first_ms"]), (54, 2055))
        self.assertNotIn("latency_warn", json.dumps(out["plan"]))

    def test_slow_twice_or_failing_the_second_probe_is_a_warning(self):
        for second in (http(2300), http(40, ok=False)):
            _, out = sweep(http(2055), second)
            self.assertEqual(out["needs_ai_reasons"], ["api.example.com/health: latency warning started"])
            self.assertEqual((out["results"][0]["latency_ms"], out["results"][0]["slow_first_ms"]), (2055, None))
            self.assertTrue(out["plan"]["endpoints"]["api.example.com/health"]["latency_warn"])

    def test_slow_and_not_probed_again_is_a_warning(self):
        _, out = sweep(http(2055))
        self.assertIsNone(out["results"][0]["slow_first_ms"])
        self.assertEqual(out["needs_ai_reasons"], ["api.example.com/health: latency warning started"])

    def test_an_open_warning_clears_on_a_normal_second_answer(self):
        _, first = sweep(http(2055), http(2300))
        _, out = sweep(http(2055), http(54), plan=first["plan"])
        self.assertEqual(out["needs_ai_reasons"], ["api.example.com/health: latency recovered"])

    def test_the_threshold_that_decides_a_second_probe(self):
        self.assertFalse(sweep(http(2000))[0]["slow"])
        self.assertFalse(sweep(http(9000), warn=0)[0]["slow"])
        self.assertFalse(sweep(http(9000, ok=False))[0]["slow"])
        self.assertTrue(sweep(http(600), http(700), urls="api=" + URL + "|latency_ms=500")[0]["slow"])
        self.assertFalse(sweep(http(9000), urls="api=" + URL + "|latency_ms=0")[0]["slow"])
        self.assertTrue(sweep(http(2055), http(54), warn=None)[0]["slow"])

    def test_the_second_probe_repeats_the_first(self):
        self.assertEqual(PROBE["http_slow"]["params"], PROBE["http_1"]["params"])
        self.assertEqual(PROBE["http_slow"]["if"], PROBE["slow_wait"]["if"])
        self.assertIn("LoopItem.target.retries > 1", PROBE["http_slow"]["if"])


if __name__ == "__main__":
    unittest.main()
