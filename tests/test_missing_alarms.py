"""create_rule measures a rule with measure_rule's own steps before it creates it: they must not drift."""

import glob
import json
import os
import re
import shutil
import subprocess
import time
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTOMATIONS = os.path.join(ROOT, "bees", "missing_alarms", "automations")


def source(name):
    with open(os.path.join(AUTOMATIONS, name + ".yaml")) as f:
        return f.read()


def load(name):
    return yaml.safe_load(source(name))


class MissingAlarmsProofTest(unittest.TestCase):
    def test_create_rule_measures_with_measure_rules_steps(self):
        prove = load("measure_rule")["definition"]
        create = load("create_rule")["definition"]
        prove_ids = [t["id"] for t in prove["tasks"]]
        self.assertEqual(create["tasks"][: len(prove_ids)], prove["tasks"])
        rest = create["tasks"][len(prove_ids):]
        self.assertEqual([t["type"] for t in rest], ["data.transform", "alerts.create_rule", "alerts.rules_for_metrics"])
        # What ships is what was measured.
        for key in ("alert", "expr", "for", "severity"):
            self.assertIn("Tasks.decide.output.data.body.", rest[1]["params"][key], key)
        # And what is looked for afterwards is what shipped. A rule that was created stays created,
        # whatever that look says; the step's own timeout outlasts the wait.
        self.assertEqual({k: rest[2]["params"][k] for k in ("alert", "expr")}, {k: rest[1]["params"][k] for k in ("alert", "expr")})
        self.assertEqual(rest[2]["failure_policy"], {"action": "continue"})
        self.assertEqual((rest[2]["params"]["wait_seconds"], rest[2]["timeout"]), (300, "9m"))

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
        texts = [source(n) for n in ("find_gaps", "measure_rule")]
        labels = '["k8s_deployment_name", "deployment", "app", "service_name", "service", "job", "pod_workload"]'
        pod = re.search(r'"pod_workload", "\$1", "pod", "[^"]+"', texts[0]).group(0)
        for text in texts:
            self.assertIn("Math.floor(Date.now() / 3600000) * 3600", text)
            self.assertIn("var LABELS = " + labels, text)
            self.assertIn("sum by (" + labels[1:-1].replace('"', "") + ")", text)
            self.assertIn(pod, text)

    def test_the_workload_of_a_pod(self):
        text = source("find_gaps")
        pattern = re.compile(re.search(r'"\$1", "pod", "([^"]+)"', text).group(1))
        for pod, workload in {
            "payments-api-7d9f8b6c5-x2x4z": "payments-api",      # Deployment
            "node-logger-x2x4z": "node-logger",                  # DaemonSet
            "orders-db-0": "orders-db",                          # StatefulSet
            "standalone": None,                                  # a pod of its own has no such label
        }.items():
            found = pattern.fullmatch(pod)
            self.assertEqual(found and found.group(1), workload, pod)

    def test_an_earlier_install_can_update(self):
        # A new required setting blocks the update of an install that has no value for it.
        with open(os.path.join(ROOT, "bees", "missing_alarms", ".bee", "bee.yaml")) as f:
            settings = yaml.safe_load(f)["settings"]
        self.assertEqual([k for k, v in settings.items() if v.get("required")], [])

    def test_changes_ask_everywhere(self):
        for name in ("create_rule", "remove_rule"):
            self.assertEqual(load(name)["mode"], {"prod": "ask", "non_prod": "ask"}, name)

    def test_the_answer_is_what_the_last_step_says(self):
        # detail_from finds a finding's sentence in the step's own output, under data.results.
        for name in ("find_gaps", "measure_rule"):
            definition = load(name)["definition"]
            self.assertEqual(definition["output"], {"answer": "{{ Tasks.decide.output.data | to_json }}"}, name)
            self.assertEqual((definition["tasks"][-1]["id"], definition["tasks"][-1]["type"]), ("decide", "data.transform"), name)

    def test_the_verdict_step_always_runs(self):
        # An empty for-each is skipped, and a skipped step skips every later step without an if.
        decide = [t for t in load("measure_rule")["definition"]["tasks"] if t["id"] == "decide"][0]
        self.assertEqual(decide.get("if"), "true")


@unittest.skipUnless(shutil.which("node"), "needs node to run the step's script")
class FindGapsDecideTest(unittest.TestCase):
    """What find_gaps says of a namespace whose failures it could or could not judge."""

    NS = "payments"
    END = 1767225600

    COMPLETE = {"complete": True, "missing": [], "notes": [], "setup": {"kind": "cluster", "can_create_rule": True}, "metrics": []}

    # The engine hands a step's input over as Go values: every read of a list gives a new copy, so what
    # a script pushes onto a list of its input is lost.
    ENGINE = """function wrap(v) {
        if (Array.isArray(v)) return v.map(wrap);
        if (!v || typeof v !== "object") return v;
        return new Proxy(v, { get: function (o, k) { return wrap(o[k]); } });
    }"""

    def null_empties(self, value):
        """The engine's to_json writes an empty list as null: every step's input goes through it."""
        if isinstance(value, dict):
            return {k: self.null_empties(v) for k, v in value.items()}
        return [self.null_empties(v) for v in value] or None if isinstance(value, list) else value

    def script(self, step_id, data, automation="find_gaps"):
        data = self.null_empties(data)
        step = [t for t in load(automation)["definition"]["tasks"] if t["id"] == step_id][0]
        script = "var data = (%s)(%s); console.log(JSON.stringify(%s));" % (self.ENGINE, json.dumps(data), step["params"]["expression"].strip().rstrip(";"))
        out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True, check=True)
        return json.loads(out.stdout)

    def entries(self, open_=(), created=(), not_needed=(), chosen=""):
        """The plan's entries as the window step hands them on."""
        texts = lambda entries: [json.dumps(e) for e in entries]
        got = self.script("window", {"ns": self.NS, "chosen": chosen, "open": texts(open_), "created": texts(created), "not_needed": texts(not_needed)})
        return {"ns": self.NS, "end_unix": self.END, **{k: got[k] for k in ("open", "created", "not_needed", "left", "namespaces", "unread")}}

    def rows(self, *args, **more):
        return self.script("rows", self.given(*args, **more))

    def given(self, now, values=(), names=(), alerts=(), plan=()):
        return {
            "window": self.entries(*plan),
            "pick": {"names": list(names), "not_read": []},
            "names_status": "COMPLETED", "values_status": "COMPLETED", "now_status": "COMPLETED",
            "names_error": "", "values_error": "", "now_error": "",
            "values": list(values), "alerts": list(alerts or []), "alerts_status": "FAILED" if alerts is None else "COMPLETED",
            "now": [{"query_key": k, "payload": [{"metric": {}, "values": [v]}] if v else []} for k, v in now.items()],
        }

    def answer(self, rules, rows):
        """alerts.rules_for_metrics' answer to the series asked, from answers by metric name. A rule
        without covers_series covers what it covers of the namespace; labels limit it to some series."""
        if rules is None:
            return None
        by, metrics = {m["metric"]: m for m in rules["metrics"]}, []
        for series in rows.get("series") or []:
            known = by.get(series["metric"], {"status": "unused" if rules["complete"] else "not_known", "rules": []})
            uses = []
            for rule in known["rules"]:
                fits = all(re.fullmatch(v, series["labels"][k]) for k, v in rule.get("labels", {}).items() if k in series["labels"])
                uses.append(dict(rule, covers_series=rule["covers_namespace"] and fits))
            status = known["status"]
            if status in ("used", "not_loaded") and not any(u["covers_series"] for u in uses):
                status = "unused" if rules["complete"] else "not_known"
            metrics.append({"metric": series["metric"], "labels": series["labels"], "status": status, "rule_count": known.get("rule_count", len(uses)), "rules": uses})
        return dict(rules, metrics=metrics)

    def decide(self, now, values=(), names=(), rules=COMPLETE, parts=(), rules_error="", plan=(), alerts=(), unread=None):
        rows = self.rows(now, values, names, alerts, plan)
        given = self.entries(*plan)
        got = self.script("decide", {"rows": rows, "rules": self.answer(rules, rows), "rules_error": rules_error, "parts": list(parts),
                                     "not_needed": given["not_needed"], "left": given["left"], "namespaces": given["namespaces"], "unread": unread or given["unread"]})
        # Whatever the namespace is like: one finding per gap and per open one that stays, each with its
        # sentence, and none that is closed in the same answer.
        found = [(f["target"], f["check"]) for f in got["findings"]]
        self.assertLessEqual(len(found), 10)
        self.assertEqual(len(set(found)), len(found))
        self.assertLessEqual({(g["target"], g["check"]) for g in got["gaps"]}, set(found))
        self.assertLessEqual({(e["t"], e["c"]) for e in got["earlier"] if e.get("why", "not_judged") != "not_judged"}, set(found))
        self.assertLessEqual({f["detail_from"]["key"] for f in got["findings"]}, {r["key"] for r in got["results"]})
        self.assertEqual(got["about"]["findings"], len(found))
        # What was not judged is said to be, so its finding stays as it was.
        not_judged = {(e["t"], e["c"]) for e in got["earlier"] if e.get("why") == "not_judged"}
        self.assertLessEqual(not_judged, {(s["target"], s["check"]) for s in got["copy"]["skipped"] if s["reason"]})
        self.assertFalse(not_judged & set(found))
        for f in got["findings"]:
            self.assertTrue(f["title"] and f["fix"], f)
            self.assertNotIn("undefined", json.dumps(f))
            # Only a failure a rule may be measured for says how that rule is created.
            self.assertEqual("fix_with_rule" in f or "fix_code" in f, f["check"] in [g["check"] for g in got["gaps"] if g["target"] == f["target"] and g["rules_status"] == "unwatched" and g["shape"] != "standing"], f)
        self.assertFalse(set(found) & {(c["target"], c["check"]) for c in got["copy"]["checked"]})
        return got

    def failing(self, series, rules=COMPLETE, **more):
        """Three days of counters: [(metric, labels, values)]."""
        ts = [self.END - i * 86400 for i in (2, 1, 0)]
        values = [{"query_key": "m%02d" % i, "payload": [{"metric": labels, "timestamps": ts, "values": v}]} for i, (_, labels, v) in enumerate(series)]
        return self.decide({"own": 9, "h00": 5, "h01": 5, "h02": 5}, values, [m for m, _, _ in series], rules, **more)

    def using(self, metric, status, *rules):
        base = {"kind": "PrometheusRule", "namespace": "mon", "name": "own", "group": "g", "expr": metric + " > 0", "selector": metric, "covers_namespace": True, "loaded": "yes"}
        return dict(self.COMPLETE, metrics=[{"metric": metric, "status": status, "rules": [dict(base, **r) for r in rules]}])

    def sentence(self, got, key):
        return [r["sentence"] for r in got["results"] if r["key"] == key][0]

    def test_every_workload_kind_counts_as_running(self):
        for kind in ("deployments", "statefulsets", "daemonsets"):
            got = self.decide({kind: 1})
            self.assertEqual((got["about"]["status"], got["about"]["no_app_metrics"], got["about"]["running_workloads"]), ("no_history", True, 1), kind)
            self.assertIn("for its 1 running workload,", self.sentence(got, "no_app_metrics"))
            # Not judged, so never listed as checked: its open findings stay.
            self.assertEqual(got["copy"]["checked"], [], kind)
            self.assertEqual([(r["target"], r["check"]) for r in got["copy"]["skipped"]], [(self.NS, "find_gaps")], kind)

    def test_window_asks_for_every_workload_kind(self):
        window = [t for t in load("find_gaps")["definition"]["tasks"] if t["id"] == "window"][0]["params"]["expression"]
        for metric in ("kube_deployment_status_replicas_available", "kube_statefulset_status_replicas_ready", "kube_daemonset_status_number_ready"):
            self.assertIn("count(" + metric + "{namespace=", window)

    def test_nothing_running_is_not_a_clean_namespace(self):
        got = self.decide({})
        self.assertEqual((got["about"]["status"], got["about"]["no_app_metrics"], got["results"], got["copy"]["checked"]), ("no_history", False, [], []))
        self.assertEqual(got["copy"]["skipped"][0]["check"], "find_gaps")

    def test_metrics_that_arrive_close_the_no_metrics_finding(self):
        arrives = {"target": self.NS, "check": "no_app_metrics"}
        early = self.decide({"own": 9, "deployments": 2, "h00": 5, "h01": 5})
        self.assertEqual(early["about"]["status"], "too_early")
        self.assertEqual(early["copy"]["checked"], [arrives])
        self.assertEqual(early["copy"]["skipped"][0]["check"], "find_gaps")
        judged = self.decide({"own": 9, "deployments": 2, "h00": 5, "h01": 5, "h02": 5})
        self.assertEqual((judged["about"]["status"], judged["copy"]["skipped"]), ("ok", []))
        self.assertEqual(judged["copy"]["checked"], [arrives, {"target": self.NS, "check": "find_gaps"}, {"target": self.NS, "check": "alert_rules"}])
        # Days are kept, but nothing arrives now: judged on them, and not said to arrive.
        stopped = self.decide({"deployments": 2, "h01": 5, "h02": 5})
        self.assertEqual((stopped["about"]["status"], stopped["copy"]["checked"]), ("ok", [{"target": self.NS, "check": "find_gaps"}, {"target": self.NS, "check": "alert_rules"}]))
        # Metrics without a counter: they arrive, and there is nothing to judge.
        gauges = self.decide({"own": 9, "deployments": 2})
        self.assertEqual((gauges["about"]["status"], gauges["about"]["no_app_metrics"], gauges["copy"]["checked"]), ("no_history", False, [arrives]))

    def test_a_refused_query_says_nothing_of_the_namespace(self):
        rows = self.script("rows", {"window": {"ns": self.NS, "end_unix": self.END}, "names_status": "FAILED", "names_error": "too big"})
        self.assertTrue(rows["queries"], "the next step needs a query")
        got = self.script("decide", {"rows": rows, "rules": self.COMPLETE, "rules_error": "", "parts": []})
        self.assertEqual((got["about"]["status"], got["copy"]["checked"]), ("query_refused", []))
        self.assertEqual(got["copy"]["skipped"], [{"target": self.NS, "check": "find_gaps", "reason": got["about"]["reason"]}])

    def test_a_judged_failure_is_still_listed(self):
        got = self.failing([("payments_dropped_total", {"app": "api"}, [0, 40, 2])], self.using("payments_dropped_total", "unused"))
        self.assertEqual([(g["key"], g["total"], g["days"], g["check"]) for g in got["gaps"]], [("api|payments_dropped_total", 42, [0, 40, 2], "unwatched:payments_dropped_total")])
        self.assertIn("No alert rule of the cluster uses it.", got["results"][0]["sentence"])
        self.assertEqual(got["gaps"][0]["rule_expr"], 'sum by (namespace, app) (increase(payments_dropped_total{namespace="payments",app="api"}[WINDOW])) > N')

    def test_no_alerts_received_is_not_alerts_not_read(self):
        ts = [self.END - i * 86400 for i in (2, 1, 0)]
        values = [{"query_key": "m00", "payload": [{"metric": {"app": "api"}, "timestamps": ts, "values": [0, 40, 2]}]}]
        for alerts, want in (((), "not_matched"), (None, "not_read"), ([{"key": ["api", "HighErrors"], "events": 3, "buckets_active": 1}], "matched")):
            rows = self.rows({"own": 9, "h00": 5, "h01": 5, "h02": 5}, values, ["payments_dropped_total"], alerts)
            self.assertEqual(rows["failures"][0]["alerts_status"], want)

    def test_a_counter_that_hardly_rose_is_only_counted(self):
        got = self.failing([("payments_dropped_total", {"app": "api"}, [0, 9, 0])])
        self.assertEqual((got["gaps"], got["about"]["minor"]), ([], 1))

    def test_what_the_rules_say_decides_the_check(self):
        metric, target = "payments_dropped_total", {"target": "payments/api", "check": "unwatched:payments_dropped_total"}
        here = {"alert": "Dropped"}
        cases = [
            ("used", [here], "watched", "", ""),
            ("not_loaded", [dict(here, loaded="no", loaded_reason="namespace mon is left out")], "not_loaded", "not_loaded:" + metric, "is not loaded, so it cannot fire: namespace mon is left out."),
            ("unused", [dict(here, covers_namespace=False, selector=metric + '{namespace="web"}')], "skips_namespace", "skips_namespace:" + metric, 'only for other namespaces: payments_dropped_total{namespace="web"}.'),
            ("unused", [], "unwatched", "unwatched:" + metric, "No alert rule of the cluster uses it."),
        ]
        for status, rules, want, check, sentence in cases:
            got = self.failing([(metric, {"app": "api"}, [0, 40, 2])], self.using(metric, status, *rules))
            self.assertEqual([(g["rules_status"], g["check"], g["known"]) for g in got["gaps"]], [] if want == "watched" else [(want, check, False)])
            self.assertEqual([(w["key"], w["rule"]["loaded"]) for w in got["watched"]], [("api|" + metric, "yes")] if want == "watched" else [])
            if want != "watched":
                self.assertIn(sentence, self.sentence(got, "api|" + metric))
            # A rule is written only for a failure no rule covers.
            self.assertEqual(["rule_expr" in g for g in got["gaps"]], [] if want == "watched" else [want == "unwatched"])
            # A rule that watches it closes the finding; nothing else does.
            self.assertEqual(target in got["copy"]["checked"], want == "watched", want)

    def test_each_kind_of_gap_gets_a_place(self):
        metric = "payments_%s_%02d_failed_total"
        days = {"new": [0] * 9 + [500, 0, 0, 90, 0], "bursts": [500, 0, 0, 90, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0], "standing": [40] * 14}
        ts = [self.END - i * 86400 for i in range(13, -1, -1)]
        names = [metric % (k, i) for k in days for i in range(12)]
        values = [{"query_key": "m%02d" % i, "payload": [{"metric": {"app": "w%02d" % i}, "timestamps": ts, "values": days[n.split("_")[1]]}]} for i, n in enumerate(names)]
        now = dict({"own": 9}, **{"h%02d" % i: 5 for i in range(14)})
        dead = lambda n: self.using(n, "not_loaded", {"alert": "Dead", "loaded": "no", "loaded_reason": "left out"})["metrics"][0]
        got = self.decide(now, values, names, dict(self.COMPLETE, metrics=[dead(n) for n in names[:3]]))
        kinds = [g["shape"] if g["rules_status"] == "unwatched" else g["rules_status"] for g in got["gaps"]]
        self.assertEqual([(k, kinds.count(k)) for k in ("not_loaded", "new", "bursts", "standing")], [("not_loaded", 3), ("new", 3), ("bursts", 3), ("standing", 1)])
        self.assertEqual(len(got["cut"]), 26)
        self.assertEqual([(f["title"], f["next"]) for f in (got["findings"][0], got["findings"][-1])],
                         [("Alert rule Dead is not loaded, so it cannot fire", "ticket"), ("payments_standing_00_failed_total on w24 rises every day, and no alert rule covers it", "ticket")])

    def test_a_rule_for_other_series_of_the_namespace_does_not_watch(self):
        metric = "payments_dropped_total"
        rules = self.using(metric, "used", {"alert": "WebDropped", "labels": {"app": "web"}, "selector": metric + '{app="web"}'})
        got = self.failing([(metric, {"app": "api"}, [0, 40, 2])], rules)
        self.assertEqual([(g["check"], g["rule"]["alert"]) for g in got["gaps"]], [("unwatched:" + metric, "WebDropped")])
        self.assertIn('No alert rule of the cluster covers it: WebDropped in PrometheusRule mon/own uses the metric only for other series, payments_dropped_total{app="web"}.', self.sentence(got, "api|" + metric))
        # That one is loaded, and says nothing of the one that is for this series.
        own = dict(rules["metrics"][0]["rules"][0], alert="ApiDropped", labels={"app": "api"}, loaded="not_known", loaded_reason="no metrics")
        both = dict(rules, metrics=[dict(rules["metrics"][0], rules=[own] + rules["metrics"][0]["rules"])])
        got = self.opened(("not_loaded:" + metric, "api|" + metric, "payments/api"), rules=both)
        self.assertEqual((self.fate(got), got["watched"][0]["rule"]["alert"]), (["not_known"], "ApiDropped"))
        # Next to a rule for another namespace, the one here says more.
        rules["metrics"][0]["rules"].insert(0, dict(rules["metrics"][0]["rules"][0], alert="Elsewhere", covers_namespace=False))
        self.assertEqual([g["check"] for g in self.failing([(metric, {"app": "api"}, [0, 40, 2])], rules)["gaps"]], ["unwatched:" + metric])

    def test_a_rule_on_pods_is_matched_by_how_their_names_look(self):
        metric = "payments_dropped_total"
        for pattern, want in (("web-.*", "unwatched"), ("api-.*", "watched"), ("api-[a-z0-9]+-[a-z0-9]{5}", "watched"), ("api-[0-9]+", "watched"), ("api-gateway-.*", "unwatched")):
            rules = self.using(metric, "used", {"alert": "PodDropped", "labels": {"pod": pattern}})
            got = self.failing([(metric, {"pod_workload": "api"}, [0, 40, 2])], rules)
            self.assertEqual("watched" if got["watched"] else got["gaps"][0]["rules_status"], want, pattern)

    def test_every_day_failure_is_standing(self):
        got = self.failing([("payments_dropped_total", {"app": "api"}, [40, 41, 39])], self.using("payments_dropped_total", "unused"))
        self.assertEqual(got["gaps"][0]["check"], "standing:payments_dropped_total")

    def test_rules_that_were_not_all_read_name_no_gap(self):
        metric = "payments_dropped_total"
        part = dict(self.using(metric, "not_known"), complete=False, missing=["2 loaded rule groups come from files."])
        # Rules for other namespaces do not settle it either: an unread one could cover this one.
        elsewhere = dict(self.using(metric, "not_known", {"alert": "Dropped", "covers_namespace": False}), complete=False, missing=["2 loaded rule groups come from files."])
        for rules, error, why in ((part, "", "come from files"), (elsewhere, "", "come from files"), (None, "forbidden", "could not be read: forbidden")):
            got = self.failing([(metric, {"app": "api"}, [0, 40, 2])], rules, rules_error=error)
            # Nothing that reads as a gap, and nothing a rule could be written from.
            self.assertEqual((got["gaps"], got["watched"]), ([], []))
            self.assertEqual(got["not_known"], [{"target": "payments/api", "metric": metric, "same_as": [], "key": "api|" + metric}])
            self.assertEqual([r["check"] for r in got["copy"]["skipped"]], ["alert_rules"])
            self.assertIn(why, got["copy"]["skipped"][0]["reason"])
            self.assertNotIn({"target": self.NS, "check": "alert_rules"}, got["copy"]["checked"])
            # One result of the namespace names every failure that could not be judged, and why.
            self.assertEqual([r["key"] for r in got["results"]], ["alert_rules"])
            self.assertIn("not known whether one watches this failure of payments: `payments_dropped_total` on api (42 in 3 days).", got["results"][0]["sentence"])
            self.assertIn(why, got["results"][0]["sentence"])
        self.assertFalse(got["about"]["rules"]["can_create_rule"])

    def test_rules_not_all_read_and_nothing_left_unjudged(self):
        metric = "payments_dropped_total"
        rules = dict(self.using(metric, "used", {"alert": "Dropped"}), complete=False, missing=["2 loaded rule groups come from files."])
        got = self.failing([(metric, {"app": "api"}, [0, 40, 2])], rules)
        self.assertEqual((got["results"], got["not_known"], len(got["watched"])), ([], [], 1))
        self.assertEqual([r["check"] for r in got["copy"]["skipped"]], ["alert_rules"])

    def test_a_rule_under_another_name_of_the_same_failure_watches_it(self):
        rules = self.using("payments_dropped_messages_total", "unused")
        rules["metrics"] += self.using("payments_dropped_total", "used", {"alert": "Dropped"})["metrics"]
        got = self.failing([("payments_dropped_total", {"app": "api"}, [0, 40, 2]), ("payments_dropped_messages_total", {"app": "api"}, [0, 40, 2])], rules)
        self.assertEqual([w["same_as"] for w in got["watched"]], [["payments_dropped_total"]])
        # The row that closes a finding names the target the finding was opened with.
        self.assertEqual(got["watched"][0]["target"], "payments/api")
        # Under any of its names: the finding may be older than the name the failure is listed by now.
        for name in ("payments_dropped_messages_total", "payments_dropped_total"):
            self.assertIn({"target": "payments/api", "check": "unwatched:" + name}, got["copy"]["checked"])

    def test_the_brokers_count_of_the_same_loss_is_not_a_second_gap(self):
        got = self.failing([("payments_dropped_total", {"app": "api"}, [400, 90, 210]), ("rabbitmq_dead_lettered_rejected_total", {"service": "mq"}, [404, 88, 205])])
        self.assertEqual([g["metric"] for g in got["gaps"]], ["payments_dropped_total"])
        self.assertIn("counts the same loss as rabbitmq_dead_lettered_rejected_total on mq", got["results"][0]["sentence"])
        # Other days: another failure. One day alike: chance.
        for app, broker in (([400, 90, 210], [90, 400, 210]), ([0, 400, 0], [0, 404, 0])):
            got = self.failing([("payments_dropped_total", {"app": "api"}, app), ("rabbitmq_dead_lettered_rejected_total", {"service": "mq"}, broker)])
            self.assertEqual(len(got["gaps"]), 2)

    def test_a_rule_on_the_brokers_count_watches_the_loss(self):
        series = [("payments_dropped_total", {"app": "api"}, [400, 90, 210]), ("rabbitmq_dead_lettered_rejected_total", {"service": "mq"}, [404, 88, 205])]
        broker = lambda **more: self.using("rabbitmq_dead_lettered_rejected_total", more.pop("status", "used"), dict({"alert": "DeadLettered"}, **more))
        got = self.failing(series, broker())
        self.assertEqual([(w["metric"], w["rule"]["alert"]) for w in got["watched"]], [("payments_dropped_total", "DeadLettered")])
        self.assertEqual(len(self.failing(series, broker(labels={"service": "other"}))["gaps"]), 1)
        # One that is not loaded is what to change, and no second rule is written; one that was not read, not known.
        got = self.failing(series, broker(status="not_loaded", loaded="no", loaded_reason="left out"))
        self.assertEqual([(f["target"], f["check"], f["title"]) for f in got["findings"]],
                         [("payments/api", "not_loaded:rabbitmq_dead_lettered_rejected_total", "Alert rule DeadLettered is not loaded, so it cannot fire")])
        self.assertEqual(got["measure"], [])
        part = dict(broker(), complete=False, metrics=[{"metric": "payments_dropped_total", "status": "unused", "rules": []}])
        self.assertEqual([n["metric"] for n in self.failing(series, part)["not_known"]], ["payments_dropped_total"])

    def test_a_finding_names_what_the_counter_is_made_of(self):
        parts = [{"query_key": "g0", "payload": [
            {"metric": {"reason": "over_limit"}, "values": [300]}, {"metric": {"reason": "late"}, "values": [1200]}, {"metric": {}, "values": [3]}]}]
        got = self.failing([("payments_dropped_total", {"app": "api"}, [1000, 600, 17])], parts=parts)
        self.assertIn("Largest parts: reason=late (1,200); reason=over_limit (300).", got["results"][0]["sentence"])
        self.assertEqual([p["count"] for p in got["gaps"][0]["made_of"]], [1200, 300])

    def test_a_counter_without_a_workload_label_takes_the_pods(self):
        rows = self.rows({"own": 9, "h00": 5, "h01": 5, "h02": 5},
                         [{"query_key": "m00", "payload": [{"metric": {"pod_workload": "api"}, "timestamps": [self.END], "values": [40]}]}], ["payments_dropped_total"])
        gap = rows["failures"][0]
        self.assertEqual((gap["workload"], gap["label"]), ("api", "pod_workload"))
        pattern = re.search(r'pod=~"([^"]+)"', gap["rule_expr"]).group(1)
        self.assertEqual(gap["rule_expr"], 'sum by (namespace) (increase(payments_dropped_total{namespace="payments",pod=~"%s"}[WINDOW])) > N' % pattern)
        self.assertIn('payments_dropped_total{namespace="payments",pod=~"%s"}[3d]' % pattern, rows["queries"]["g0"])
        for pod, own in {"api-7d9f8b6c5-x2x4z": True, "api-x2x4z": True, "api-0": True, "api-gateway-7d9f8b6c5-x2x4z": False, "api-cache-0": False}.items():
            self.assertEqual(bool(re.fullmatch(pattern, pod)), own, pod)
        # The pods its rules are looked up for are pods of its own.
        self.assertTrue(all(re.fullmatch(pattern, s["labels"]["pod"]) for s in rows["series"]), rows["series"])
        # measure_rule reads the days' peaks from a rule written from it.
        self.assertTrue(self.measured(gap["rule_expr"].replace("WINDOW", "15m").replace("> N", "> 4"))["peaks"]["peak"])

    def test_parts_are_not_asked_when_the_series_cannot_be_told_apart(self):
        rows = self.rows({"own": 9, "h00": 5, "h01": 5, "h02": 5},
                         [{"query_key": "m00", "payload": [{"metric": {}, "timestamps": [self.END], "values": [40]}]}], ["payments_dropped_total"])
        self.assertEqual((list(rows["queries"]), rows["series"]), (["none"], [{"metric": "payments_dropped_total", "labels": {}}]))

    def test_a_store_without_promql_rules_is_not_supported(self):
        rules = dict(self.COMPLETE, complete=False, missing=["x"], setup={"kind": "not_supported", "reason": "This account's metrics are in datadog."})
        entry = {"t": "payments/api", "c": "unwatched:payments_dropped_total", "k": "api|payments_dropped_total"}
        rows = self.script("rows", {"window": self.entries([entry]), "names_status": "FAILED", "names_error": "not PromQL"})
        got = self.script("decide", {"rows": rows, "rules": rules, "rules_error": "", "parts": None})
        self.assertEqual((got["about"]["status"], got["about"]["reason"], got["copy"]["checked"]), ("not_supported", "This account's metrics are in datadog.", []))
        self.assertEqual([(e["stays"], e["why"]) for e in got["earlier"]], [(True, "not_judged")])
        # Also when the store answered the queries: there is nothing to compare the failures with.
        got = self.failing([("payments_dropped_total", {"app": "api"}, [0, 40, 2])], rules, plan=([entry],))
        self.assertEqual((got["about"]["status"], got["findings"], got["not_known"], self.fate(got)), ("not_supported", [], [], ["not_judged"]))

    # --- open findings and created rules

    METRIC = "payments_dropped_total"

    def opened(self, *entries, **more):
        """What becomes of open findings [(check, key or None, target)] when payments_dropped_total rises on api."""
        plan = [dict({"t": target, "c": check}, **({"k": key} if key else {})) for check, key, target in entries]
        series = more.pop("series", [(self.METRIC, {"app": "api"}, [0, 40, 2])])
        got = self.failing(series, more.pop("rules", self.COMPLETE), plan=(plan,), **more)
        self.assertEqual([(e["t"], e["c"]) for e in got["earlier"]], [(e["t"], e["c"]) for e in plan], "every open finding gets an answer, in order")
        for e in got["earlier"]:
            # What does not stay is closed by a row; what stays has none, and is a finding again.
            self.assertEqual({"target": e["t"], "check": e["c"]} in got["copy"]["checked"], not e["stays"], e)
            if e["stays"] and e["why"] != "not_judged":
                self.about(got, e)
        return got

    def about(self, got, entry):
        """The sentence of the finding an open entry goes on as."""
        return self.sentence(got, [f["detail_from"]["key"] for f in got["findings"] if (f["target"], f["check"]) == (entry["t"], entry["c"])][0])

    def fate(self, got):
        return [e.get("why") or e["outcome"] for e in got["earlier"]]

    def test_an_open_finding_goes_on_under_its_own_target_and_check(self):
        key, own = "api|" + self.METRIC, "payments/api"
        # The shape changed, or the finding was opened without a workload. An older plan has a key, right or wrong.
        for check, k, target in (("unwatched:" + self.METRIC, None, own), ("standing:" + self.METRIC, None, own), ("unwatched:" + self.METRIC, None, "payments"),
                                 ("unwatched:" + self.METRIC, key, own), ("unwatched:" + self.METRIC, "proof", own)):
            got = self.opened((check, k, target))
            self.assertEqual((self.fate(got), [(g["target"], g["check"], g["known"]) for g in got["gaps"]]), (["gap"], [(target, check, True)]))
        # One without a workload is first of all the counter without one.
        got = self.opened(("unwatched:" + self.METRIC, None, "payments"), series=[(self.METRIC, {"app": "api"}, [0, 40, 2]), (self.METRIC, {}, [0, 12, 0])])
        self.assertEqual([(g["workload"], g["known"]) for g in got["gaps"]], [("api", False), ("", True)])
        twin = [(self.METRIC, {"app": "api"}, [0, 40, 2]), ("payments_dropped_messages_total", {"app": "api"}, [0, 40, 2])]
        got = self.opened(("unwatched:" + self.METRIC, None, own), series=twin)
        self.assertEqual([(g["metric"], g["check"]) for g in got["gaps"]], [("payments_dropped_messages_total", "unwatched:" + self.METRIC)])
        # Two findings of what is one failure now: one goes on.
        got = self.opened(("unwatched:" + self.METRIC, None, own), ("unwatched:payments_dropped_messages_total", None, own), series=twin)
        self.assertEqual((self.fate(got), len(got["gaps"])), (["gone", "gap"], 1))

    def test_every_finding_goes_on_while_nothing_changes(self):
        # What a run lists is the next run's plan. A finding that does not find its own failure again closes
        # and opens every day.
        first, second, broker = self.METRIC, "payments_dropped_messages_total", "rabbitmq_dead_lettered_rejected_total"
        one, days = [(first, {"app": "api"}, [0, 40, 2])], [400, 90, 210]
        twin = one + [(second, {"app": "api"}, [0, 40, 2])]
        both = [(first, {"app": "api"}, days), (broker, {"service": "mq"}, days)]
        dead = {"alert": "Dropped", "loaded": "no", "loaded_reason": "left out"}
        part = dict(self.COMPLETE, complete=False, missing=["not all read"])
        for name, series, rules, want in (
            ("unwatched", one, self.COMPLETE, "unwatched:" + first),
            ("two names", twin, self.COMPLETE, "unwatched:" + second),
            ("no workload", [(first, {}, [0, 40, 2])], self.COMPLETE, "unwatched:" + first),
            ("pod", [(first, {"pod_workload": "api"}, [0, 40, 2])], self.COMPLETE, "unwatched:" + first),
            ("standing", [(first, {"app": "api"}, [40, 40, 40])], self.COMPLETE, "standing:" + first),
            ("other namespaces", one, self.using(first, "unused", {"alert": "Dropped", "covers_namespace": False}), "skips_namespace:" + first),
            ("not loaded", one, self.using(first, "not_loaded", dead), "not_loaded:" + first),
            ("not loaded, second name", twin, self.using(first, "not_loaded", dead), "not_loaded:" + first),
            ("not loaded, broker's count", both, self.using(broker, "not_loaded", dead), "not_loaded:" + broker),
            ("not known", one, part, "alert_rules"),
        ):
            got = self.failing(series, rules)
            self.assertEqual([f["check"] for f in got["findings"]], [want], name)
            again = self.failing(series, rules, plan=([{"t": f["target"], "c": f["check"]} for f in got["findings"]],))
            self.assertEqual((again["findings"], self.fate(again)), (got["findings"], ["gap"]), name)
            self.assertTrue(all(g["known"] for g in again["gaps"]), name)

    def test_what_closes_an_open_finding(self):
        key, own = "api|" + self.METRIC, "payments/api"
        unwatched, not_loaded = ("unwatched:" + self.METRIC, key, own), ("not_loaded:" + self.METRIC, key, own)
        rule = lambda status, **more: self.using(self.METRIC, status, dict({"alert": "Dropped"}, **more))
        dead = dict(loaded="no", loaded_reason="left out")
        part = dict(self.COMPLETE, complete=False, missing=["not all read"])
        for entry, rules, fate, gaps in (
            (unwatched, rule("used"), ["watched"], []),
            # A rule that exists watches, also when nobody can tell whether it is loaded ...
            (unwatched, rule("used", loaded="not_known", loaded_reason="no metrics"), ["watched"], []),
            # ... and that is no sign that one which was not loaded is loaded now.
            (not_loaded, rule("used", loaded="not_known", loaded_reason="no metrics"), ["not_known"], []),
            (not_loaded, rule("used"), ["watched"], []),
            (not_loaded, rule("not_loaded", **dead), ["gap"], ["not_loaded:"]),
            # Another kind of gap is another finding.
            (not_loaded, self.COMPLETE, ["gone"], ["unwatched:"]),
            (unwatched, rule("not_loaded", **dead), ["gone"], ["not_loaded:"]),
            (unwatched, part, ["not_known"], []),
            (unwatched, None, ["not_known"], []),
        ):
            got = self.opened(entry, rules=rules)
            self.assertEqual((self.fate(got), [g["check"] for g in got["gaps"]]), (fate, [c + self.METRIC for c in gaps]))
        got = self.opened(not_loaded, rules=rule("used", loaded="not_known", loaded_reason="no metrics"))
        self.assertIn("covers it; whether it is loaded cannot be told: no metrics.", self.sentence(got, key))

    def test_a_failure_that_went_quiet(self):
        own, quiet = "payments/api", [("payments_other_failed_total", {"app": "api"}, [0, 40, 2])]
        rule = lambda status, **more: self.using(self.METRIC, status, dict({"alert": "Dropped"}, **more))
        self.assertEqual(self.fate(self.opened(("unwatched:" + self.METRIC, None, own), series=quiet)), ["gone"])
        entry = ("not_loaded:" + self.METRIC, None, own)
        got = self.opened(entry, series=quiet, rules=rule("not_loaded", loaded="no", loaded_reason="left out"))
        self.assertEqual(self.fate(got), ["quiet"], "the rule still cannot fire")
        self.assertIn("is not loaded, so it cannot fire: left out. The counter hardly rose in the last 3 days.", self.about(got, got["earlier"][0]))
        self.assertEqual(self.fate(self.opened(entry, series=quiet, rules=rule("used"))), ["watched"])
        self.assertEqual(self.fate(self.opened(entry, series=quiet)), ["gone"], "the rule was removed")
        self.assertEqual(self.fate(self.opened(entry, series=quiet, rules=None)), ["quiet"])

    def test_nothing_closes_when_nothing_was_judged(self):
        entries = [{"t": "payments/api", "c": "unwatched:" + self.METRIC, "k": "api|" + self.METRIC}, {"t": self.NS, "c": "alert_rules", "k": "alert_rules"}]
        got = self.decide({"own": 9, "h00": 5}, plan=(entries,))
        self.assertEqual((got["about"]["status"], self.fate(got)), ("too_early", ["not_judged"] * 2))

    def test_the_namespaces_own_findings(self):
        rules, metrics = (("alert_rules", "alert_rules", self.NS), ("no_app_metrics", "no_app_metrics", self.NS))
        got = self.opened(rules)
        self.assertEqual(self.fate(got), ["gone"])
        part = dict(self.COMPLETE, complete=False, missing=["not all read"])
        self.assertEqual(self.fate(self.opened(rules, rules=part)), ["gap"])
        # Still not every rule was read, though no failure is left to name for it: it is not closed.
        got = self.opened(rules, rules=dict(self.using(self.METRIC, "used", {"alert": "Dropped"}), complete=False, missing=["not all read"]))
        self.assertEqual((self.fate(got), got["findings"], got["copy"]["skipped"]), (["not_judged"], [], [{"target": self.NS, "check": "alert_rules", "reason": "not all read"}]))
        self.assertEqual(self.fate(self.opened(metrics)), ["gone"], "metrics arrive")
        entry = [{"t": self.NS, "c": "no_app_metrics", "k": "no_app_metrics"}]
        self.assertEqual(self.fate(self.decide({"deployments": 1}, plan=(entry,))), ["gap"])
        self.assertEqual(self.fate(self.decide({}, plan=(entry,))), ["not_judged"])

    def test_created_rules_say_whether_they_are_there(self):
        created = [{"t": "payments/api", "c": "unwatched:" + self.METRIC, "alert": "Dropped"}, {"t": "web/shop", "c": "unwatched:x_total", "alert": "OfAnotherNamespace"}]
        rule = lambda status, **more: self.using(self.METRIC, status, dict({"alert": "Dropped"}, **more))
        cut = rule("used", alert="Other")
        cut["metrics"][0]["rule_count"] = 9
        for rules, want in ((rule("used"), ("yes", "yes")), (rule("not_loaded", loaded="no", loaded_reason="left out"), ("yes", "no")), (self.COMPLETE, ("no", "no")),
                            (dict(self.COMPLETE, complete=False, missing=["x"]), ("not_known", "not_known")), (cut, ("not_known", "not_known"))):
            got = self.failing([(self.METRIC, {"app": "api"}, [0, 40, 2])], rules, plan=((), created))
            self.assertEqual([(c["alert"], c["found"], c["loaded"]) for c in got["created"]], [("Dropped",) + want])
            self.assertEqual({"target": "payments/api", "check": "created:Dropped"} in got["copy"]["checked"], want[0] == "no")

    def test_the_plan_may_come_as_text(self):
        entry = {"t": "payments/api", "c": "unwatched:x_total", "k": "api|x_total"}
        for given in ([entry], json.dumps([entry]), [json.dumps(entry)]):
            self.assertEqual([e["metric"] for e in self.script("window", {"ns": self.NS, "open": given, "created": ""})["open"]], ["x_total"])
        for wrong in ("x", "{}"):
            with self.assertRaises(subprocess.CalledProcessError):
                self.script("window", {"ns": self.NS, "open": wrong, "created": []})

    def test_what_is_open_is_never_left_out_for_room(self):
        names = ["payments_%02d_failed_total" % i for i in range(60)]
        last = names[-1]
        pick = self.script("pick", {"ns": self.NS, "open": [{"metric": last}], "status": "COMPLETED", "metrics": [{"payload": [{"metric": {"__name__": n}} for n in names]}]})
        self.assertEqual((pick["names"][0], len(pick["names"]), len(pick["not_read"])), (last, 40, 20))
        # More failures than there is room for, and the smallest is the open one; watched ones take no room.
        series = [(n, {"app": "w%02d" % i}, [0, 1000 - 20 * i, 3]) for i, n in enumerate(names[:30])]
        rules = dict(self.COMPLETE, metrics=[self.using(n, "used", {"alert": "Watch"})["metrics"][0] for n in names[:5]])
        got = self.failing(series, rules, plan=([{"t": "payments/w29", "c": "unwatched:" + names[29], "k": "w29|" + names[29]}],))
        self.assertEqual((self.fate(got), len(got["watched"]), len(got["cut"])), (["gap"], 5, 30 - 5 - 10))
        self.assertEqual([g["metric"] for g in got["gaps"]], names[5:14] + [names[29]])
        # The rules are asked for the open one first: there is a limit to how much is asked.
        ts = [self.END - i * 86400 for i in (2, 1, 0)]
        values = [{"query_key": "m%02d" % i, "payload": [{"metric": labels, "timestamps": ts, "values": v}]} for i, (_, labels, v) in enumerate(series)]
        rows = self.rows({"own": 9, "h00": 5, "h01": 5, "h02": 5}, values, names[:30], (), ([{"t": "payments/w29", "c": "unwatched:" + names[29], "k": "w29|" + names[29]}],))
        self.assertEqual(rows["series"][0]["metric"], names[29])

    def test_the_start_of_the_longest_answer_holds_every_gap(self):
        # The model gets the first 32 KB of a long answer, and its end: keys in order of name.
        names = ["payments_service_%02d_messages_failed_total" % i for i in range(40)]
        workloads = ["payments-service-worker-%02d" % i for i in range(40)]
        many = lambda n: self.using(n, "unused", *[{"alert": "PaymentsAlert%d" % i, "covers_namespace": False, "expr": "x" * 900, "selector": n + "a" * 300, "loaded_reason": "y" * 400} for i in range(3)])["metrics"][0]
        series = [(n, {"app": w}, [90000 + i, 1000, 80000 * (i % 2)]) for i, (n, w) in enumerate(zip(names, workloads))]
        parts = [{"query_key": "g%d" % i, "payload": [{"metric": {"reason": "a_long_reason_%d" % j, "status": "500"}, "values": [1000 + j]} for j in range(3)]} for i in range(20)]
        alerts = [{"key": [w, "PaymentsAlert%d" % j], "events": 3, "buckets_active": 1} for w in workloads for j in range(8)]
        plan = [{"t": "payments/" + w, "c": "unwatched:" + n, "k": w + "|" + n} for w, n in list(zip(workloads, names))[30:]]
        got = self.failing(series, dict(self.COMPLETE, metrics=[many(n) for n in names]), parts=parts, alerts=alerts, plan=(plan,))
        # Every open one, also as another kind of gap.
        self.assertEqual(self.fate(got), ["gone"] * 10)
        self.assertEqual({g["workload"] for g in got["gaps"]}, set(workloads[30:]))
        text = json.dumps(got, sort_keys=True)
        self.assertLess(text.index('"names_not_read"'), 32 * 1024)

    def test_no_rule_is_measured_for_what_a_person_said_is_not_needed(self):
        burst = [("payments_dropped_total", {"deployment": "api"}, [0, 40, 2]), ("payments_dropped_messages_total", {"deployment": "api"}, [0, 40, 2])]
        no = lambda check, target="payments/api": ((), (), [{"t": target, "c": check}])
        want = self.failing(burst)
        self.assertEqual(len(want["measure"]), 1)
        # The platform keeps the decision, and ends it: the finding is reported as any other, whatever its name.
        for check in ("unwatched:payments_dropped_total", "standing:payments_dropped_total", "unwatched:payments_dropped_messages_total"):
            got = self.failing(burst, plan=no(check))
            self.assertEqual((got["findings"], got["gaps"], got["measure"]), (want["findings"], want["gaps"], []), check)
        # It is about that failure of that workload.
        for plan in (no("unwatched:payments_dropped_total", "payments/web"), no("unwatched:payments_failed_total")):
            self.assertEqual(self.failing(burst, plan=plan)["measure"], want["measure"])
        # The namespace's own findings too.
        self.assertEqual([f["check"] for f in self.decide({"deployments": 1}, plan=no("no_app_metrics", "payments"))["findings"]], ["no_app_metrics"])
        part = dict(self.COMPLETE, complete=False, missing=["not all read"])
        self.assertEqual([f["check"] for f in self.failing(burst, part, plan=no("alert_rules", "payments"))["findings"]], ["alert_rules"])

    def test_a_namespace_that_is_not_chosen_any_more(self):
        opened = [{"t": "shop/cart", "c": "unwatched:cart_failed_total"}, {"t": "web/ui", "c": "unwatched:ui_failed_total"}]
        now = {"own": 9, "h00": 5, "h01": 5, "h02": 5}
        got = self.decide(now, plan=(opened, (), (), "payments, web"))
        # shop leaves the plan; web is another run's. Nothing says shop was looked at.
        self.assertEqual(got["earlier"], [{"t": "shop/cart", "c": "unwatched:cart_failed_total", "stays": False, "outcome": "not_chosen"}])
        self.assertNotIn("shop", json.dumps(got["copy"]))
        # Not told which are chosen: nothing leaves for it.
        self.assertEqual(self.decide(now, plan=(opened,))["earlier"], [])
        # Only the first three are checked, so a fourth is not chosen either.
        got = self.decide(now, plan=(opened, (), (), "payments,a,b,web"))
        self.assertEqual([e["t"] for e in got["earlier"]], ["shop/cart", "web/ui"])

    def test_several_plan_entries_may_come_in_one_text(self):
        rule = {"alert": "XFails", "expr": 'sum by (app) (increase(x_total{app="a"}[15m])) > 5'}
        plan = [{"t": "payments/" + w, "c": "unwatched:x_total", "rule": rule} for w in "abc"]
        for sep in (", ", "\n", ",\n", ""):
            for text in (sep.join(json.dumps(e) for e in plan), json.dumps(plan)):
                got = self.script("window", {"ns": self.NS, "open": [text]})
                self.assertEqual(([(e["workload"], e["rule"]["expr"]) for e in got["open"]], got["unread"]), ([(w, rule["expr"]) for w in "abc"], 0), sep)

    def test_a_plan_entry_that_cannot_be_read_stops_nothing(self):
        good = {"t": "payments/api", "c": "unwatched:x_total", "k": "api|x_total"}
        given = [json.dumps(good), "{", json.dumps({"c": "unwatched:x_total"}), json.dumps(good), "null"]
        got = self.script("window", {"ns": self.NS, "open": given, "created": [json.dumps({"t": "payments/api", "alert": "Dropped", "m": "x_total"})]})
        self.assertEqual(([e["metric"] for e in got["open"]], got["unread"]), (["x_total"], 3))
        self.assertEqual([(e["alert"], e["uses"]) for e in got["created"]], [("Dropped", "x_total")])
        self.assertEqual(self.decide({"own": 9, "h00": 5, "h01": 5, "h02": 5}, unread=2)["about"]["plan_entries_not_read"], 2)

    def test_a_rule_is_found_by_the_name_it_uses(self):
        # One failure, two names: listed under the first, and the rule uses the second.
        first, second = "payments_dropped_messages_total", "payments_dropped_total"
        twin = [(n, {"app": "api"}, [0, 40, 2]) for n in (first, second)]
        quiet = [("payments_other_failed_total", {"app": "api"}, [0, 40, 2])]
        dead = self.using(second, "not_loaded", {"alert": "Dropped", "loaded": "no", "loaded_reason": "left out"})
        row = self.failing(twin, dead)["findings"][0]
        self.assertEqual((row["check"], row["detail_from"]["key"]), ("not_loaded:" + second, "api|" + first))
        opened = [{"t": "payments/api", "c": row["check"]}]
        self.assertEqual(self.fate(self.failing(twin, dead, plan=(opened,))), ["gap"])
        # Also when it hardly rose, and nothing says any more that both names are one failure.
        got = self.failing(quiet, dead, plan=(opened,))
        self.assertEqual(self.fate(got), ["quiet"])
        self.assertIn("is for `%s` and is not loaded" % second, self.about(got, opened[0]))
        # Found under the other name in an older plan.
        self.assertEqual(self.fate(self.failing(quiet, dead, plan=([{"t": "payments/api", "c": "not_loaded:" + second, "k": "api|" + first}],))), ["quiet"])
        self.assertEqual(self.fate(self.failing(quiet, self.using(second, "used", {"alert": "Dropped"}), plan=(opened,))), ["watched"])
        # A created rule: by the metric it uses, and by the other names of that failure.
        there = self.using(second, "used", {"alert": "Dropped"})
        for entry in ({"m": second}, {"m": first}, {"k": "api|" + first}, {}):
            created = [dict({"t": "payments/api", "c": "unwatched:" + first, "alert": "Dropped"}, **entry)]
            self.assertEqual([c["found"] for c in self.failing(twin, there, plan=((), created))["created"]], ["yes"], entry)
        self.assertEqual([c["found"] for c in self.failing(quiet, there, plan=((), [{"t": "payments/api", "c": "unwatched:" + first, "m": second, "alert": "Dropped"}]))["created"]], ["yes"])

    def test_fewer_findings_of_each_when_more_namespaces_are_checked(self):
        series = [("payments_%02d_failed_total" % i, {"app": "w%02d" % i}, [0, 1000 - 20 * i, 3] if i % 2 else [500 - i] * 3) for i in range(20)]
        for chosen, most in (("payments", 10), ("payments,web", 6), ("payments,web,shop", 5), ("", 10)):
            got = self.failing(series, plan=((), (), (), chosen))
            self.assertEqual((len(got["findings"]), len(got["cut"])), (most, 20 - most), chosen)
            self.assertEqual({g["shape"] for g in got["gaps"]}, {"bursts", "standing"})

    def test_a_failure_without_a_workload_is_not_measured(self):
        # A rule on it can't be judged by when this workload failed.
        got = self.failing([("payments_failed_total", {}, [0, 40, 2])])
        self.assertEqual((len(got["findings"]), got["measure"]), (1, []))

    def test_every_answer_of_a_step_has_what_later_steps_read(self):
        # A key that is missing in one state fails the next step there, or reads as nothing.
        read = set(re.findall(r"Tasks\.rows\.output\.data\.(\w+)", source("find_gaps")))
        self.assertEqual(read, {"series", "queries"})
        states = [self.given(now) for now in ({}, {"own": 9}, {"own": 9, "deployments": 1}, {"own": 9, "h00": 5}, {"own": 9, "h00": 5, "h01": 5, "h02": 5})]
        states += [dict(states[-1], **{k + "_status": "FAILED", k + "_error": "refused"}) for k in ("names", "values", "now")]
        answers = [self.script("rows", s) for s in states]
        self.assertEqual({a["status"] for a in answers}, {"ok", "too_early", "no_history", "query_refused"})
        for got in answers:
            self.assertLessEqual(read, set(got), got["status"])
            self.assertTrue(got["queries"])
        read = set(re.findall(r"Tasks\.window\.output\.data\.(\w+)", source("find_gaps")))
        self.assertLessEqual(read, set(self.script("window", {"ns": self.NS})))

    def test_a_failed_step_is_told_in_plain_words(self):
        told = "activity error (type: alerts.rules_for_metrics, scheduledEventID: 7, startedEventID: 9, identity: 3@host@): alerts.rules_for_metrics: the agent did not answer (type: Error, retryable: true)"
        got = self.failing([("a_failed_total", {"app": "a"}, [0, 47, 3])], None, rules_error=told)
        self.assertEqual(got["about"]["rules"]["missing"], ["The alert rules could not be read: the agent did not answer"])
        self.assertNotIn("activity error", json.dumps(got))

    def test_the_rules_are_asked_also_when_nothing_was_judged(self):
        # The step takes a list: a missing one would fail it, and the answer would say the rules can't be read.
        for now in ({}, {"own": 9, "deployments": 1}, {"own": 9, "h00": 5, "h01": 5}, {"own": 9, "h00": 5, "h01": 5, "h02": 5}):
            self.assertEqual(self.script("rows", self.given(now))["series"], [], now)

    def test_which_rules_are_measured_is_decided_here(self):
        series = [("a_failed_total", {"app": "a"}, [500, 0, 0]), ("b_failed_total", {"app": "b"}, [300, 0, 0]),
                  ("c_failed_total", {"app": "c"}, [0, 47, 3]), ("d_failed_total", {"app": "d"}, [60, 60, 60])]
        entry = lambda w, **more: dict({"t": "payments/" + w, "c": "unwatched:%s_failed_total" % w, "k": "%s|%s_failed_total" % (w, w)}, **more)
        which = lambda got: [m["metric"][0] for m in got["measure"]]
        got = self.failing(series)
        self.assertEqual(which(got), ["a", "b"])
        self.assertEqual({k: got["measure"][0][k] for k in ("finding", "namespace", "workload", "for", "severity", "expr")}, {
            "finding": "payments/a unwatched:a_failed_total", "namespace": "payments", "workload": "a", "for": "5m", "severity": "warning",
            "expr": 'sum by (namespace, app) (increase(a_failed_total{namespace="payments",app="a"}[15m])) > 50'})
        # Its first body is one measure_rule takes.
        self.script("plan", {"alert": "AFails", "expr": got["measure"][0]["expr"], "for": "5m", "severity": "warning", "step": 60, "ns": self.NS, "metric": "a_failed_total", "workload": "a"}, "measure_rule")
        # One each when there are more namespaces to look at.
        self.assertEqual(which(self.failing(series, plan=((), (), (), "payments,web"))), ["a"])
        # A gap no rule was usable for waits until the others had their turn.
        self.assertEqual(which(self.failing(series, plan=([entry("a", tried="2026-01-02"), entry("b", tried="2026-01-01")],))), ["c", "b"])
        # One with a rule already is not measured again, and its finding has that rule.
        rule = {"alert": "AFails", "expr": "increase(a_failed_total[15m]) > 70", "for": "10m", "sev": "critical", "on": "2026-01-02", "text": True}
        got = self.failing(series, plan=([entry("a", rule=rule)],))
        self.assertEqual(which(got), ["b", "c"])
        row = [f for f in got["findings"] if f["target"] == "payments/a"][0]
        self.assertEqual(yaml.safe_load(row["fix_code"]), [{"alert": "AFails", "expr": rule["expr"], "for": "10m", "labels": {"severity": "critical"}}])
        self.assertEqual((row["fix"], row["evidence"][0]["source"]), ("In chat: create payments/a unwatched:a_failed_total", "measure_rule on 2026-01-02"))
        # Nothing to measure for a failure of every day, a rule that is not loaded, or one that can't be told.
        self.assertEqual(which(self.failing(series[3:])), [])
        self.assertEqual(which(self.failing(series[:1], self.using("a_failed_total", "not_loaded", {"alert": "A", "loaded": "no"}))), [])
        self.assertEqual(which(self.failing(series[:1], dict(self.COMPLETE, complete=False, missing=["not all read"]))), [])

    def test_a_finding_is_ready_to_copy(self):
        burst = [("payments_dropped_total", {"deployment": "api"}, [0, 40, 2])]
        got = self.failing(burst)["findings"][0]
        day = time.strftime("%m-%d", time.gmtime(self.END - 86400))
        self.assertEqual((got["fix"], got["fix_with_rule"]), ("Look at what api logged on %s, the day it rose most." % day, "In chat: create payments/api unwatched:payments_dropped_total"))
        self.assertEqual(got["detail_from"], {"key": "api|payments_dropped_total", "key_field": "key", "field": "sentence"})
        # Without the copied sentence it still says how much.
        self.assertEqual((got["detail"], got["value"]), ("No alert rule covers payments_dropped_total on api. It rose by 42 in the last 3 days, on 2 of them.", 42))
        cannot = dict(self.COMPLETE, setup={"kind": "hosted", "can_create_rule": False, "cannot_create_cause": "The rules are kept in the store."})
        self.assertEqual(self.failing(burst, cannot)["findings"][0]["fix_with_rule"], "The rules are kept in the store. Add this rule by hand where your alert rules are kept.")
        dead = self.using("payments_dropped_total", "not_loaded", {"alert": "PaymentsDropping", "loaded": "no", "loaded_reason": "the evaluator loads only rules labelled a=b"})
        self.assertIn("give PrometheusRule mon/own the label or namespace", self.failing(burst, dead)["findings"][0]["fix"])
        skips = self.using("payments_dropped_total", "used", {"alert": "PaymentsDropping", "covers_namespace": False})
        self.assertEqual(self.failing(burst, skips)["findings"][0]["fix"], "Add payments to the rule's selector in PrometheusRule mon/own. A person changes it there.")

    def test_the_evals_answers_have_this_shape(self):
        # A task agent tested on findings the automation does not write is not tested.
        row = self.failing([("payments_dropped_total", {"deployment": "api"}, [0, 40, 2])])
        for path in sorted(glob.glob(os.path.join(os.path.dirname(AUTOMATIONS), "evals", "fixtures", "*.json"))):
            with open(path) as f:
                given = json.load(f).get("context", {}).get("find_gaps")
            if not given:
                continue
            self.assertEqual(set(given), set(row), os.path.basename(path))
            self.assertEqual(set(given["about"]), set(row["about"]), os.path.basename(path))
            self.assertEqual(given["about"]["findings"], len(given["findings"]), os.path.basename(path))
            skipped = {(s["target"], s["check"]) for s in given["copy"]["skipped"]}
            self.assertLessEqual({(e["t"], e["c"]) for e in given["earlier"] if e.get("why") == "not_judged"}, skipped, os.path.basename(path))
            for f in given["findings"]:
                self.assertLessEqual(set(f), set(row["findings"][0]), os.path.basename(path))
                self.assertLessEqual({"target", "check", "severity", "next", "title", "detail", "fix", "detail_from"}, set(f), os.path.basename(path))

    def test_quotes_escaped_once_more_are_read_as_quotes(self):
        want = 'sum by (namespace) (increase(dropped_total{namespace="payments",pod=~"api-\\\\d+"}[15m])) > 20'
        for name in ("measure_rule", "create_rule"):
            for sent in (want, json.dumps(want)[1:-1], json.dumps(json.dumps(want)[1:-1])[1:-1]):
                self.assertEqual(self.measured(sent, name)["body"]["expr"], want, name)
        # A quote escaped inside a string is part of it.
        inside = 'sum by (namespace) (increase(dropped_total{reason="said \\"no\\""}[15m])) > 20'
        self.assertEqual(self.measured(inside)["body"]["expr"], inside)

    def measured(self, expr, automation="measure_rule"):
        return self.script("plan", {"alert": "PaymentsDropping", "expr": expr, "for": "5m", "severity": "warning", "step": 60,
                                    "ns": self.NS, "metric": "dropped_total", "workload": "payments-api"}, automation)

    def test_the_peak_of_each_day_is_asked_for_the_left_side_of_the_rule(self):
        left = "sum by (namespace) (increase(dropped_total[15m]))"
        self.assertEqual(self.measured(left + " > 20")["peaks"], {"peak": "max(max_over_time((" + left + ")[1d:60s]))"})
        self.assertEqual(self.measured(left + ">=0.5")["peaks"], {"peak": "max(max_over_time((" + left + ")[1d:60s]))"})
        for expr in (left + " > 20 and " + left + " > 5", left + " > on(namespace) " + left, left):
            self.assertEqual(self.measured(expr)["peaks"], {"peak": ""}, expr)

    def test_a_measured_rule_says_how_high_each_day_went(self):
        plan = self.measured("sum by (namespace) (increase(dropped_total[15m])) > 20")
        ts = [plan["end_unix"] - i * 86400 for i in (2, 1, 0)]
        series = lambda key, labels, values: [{"query_key": key, "payload": [{"metric": labels, "timestamps": ts, "values": values}]}]
        data = {"plan": plan, "noise_status": "COMPLETED", "noise_error": "", "fired": {}, "episodes": [],
                "history_status": "COMPLETED", "history": [{"query_key": "h%02d" % i, "payload": [{"metric": {}, "values": [5]}]} for i in range(3)],
                "counter_status": "COMPLETED", "counter": series("counter", {"deployment": "payments-api"}, [1, 30, 2]),
                "peaks": series("peak", {}, [1, 12.3456, 2])}
        answer = self.script("decide", data, "measure_rule")
        self.assertEqual((answer["verdict"], answer["day_peaks"]), ("never_fired", [1, 12.35, 2]))
        self.assertNotIn("day_peaks", self.script("decide", dict(data, peaks=None), "measure_rule"))


@unittest.skipUnless(shutil.which("node"), "needs node to run the steps' scripts")
class RuleVerdictTest(unittest.TestCase):
    """What the measurement says of a rule, from its steps' own scripts and made-up firings. create_rule's
    steps are run: they are measure_rule's (see above), and its gate is what lets a rule be created."""

    RISES = [0, 0, 0, 0, 0, 0, 0, 0, 0, 140, 0, 0, 95, 0]
    API = {"namespace": "payments", "k8s_deployment_name": "payments-api"}
    WORKER = {"namespace": "payments", "k8s_deployment_name": "payments-worker"}

    # firings: [labels, first minute, minutes] from the start of the 14 days; counters: [labels, rises].
    SCRIPT = """
      var c = %s, step = 60;
      function run(id, data) { return new Function("data", "return " + c.steps[id])(data); }
      var plan = run("plan", { alert: "PaymentsDropping", expr: "payments_dropped_total > 0", "for": "5m", severity: "warning",
                               step: step, ns: "payments", metric: "payments_dropped_total", workload: "payments-api" });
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
        # What a finding and the plan take over, as text and as it was measured.
        self.assertEqual(yaml.safe_load(got["finding"]["fix_code"]),
                         [{"alert": "PaymentsDropping", "expr": "payments_dropped_total > 0", "for": "5m", "labels": {"severity": "warning"}}])
        self.assertEqual({k: got["plan_rule"][k] for k in ("alert", "expr", "for", "sev", "ns", "m", "w")},
                         {"alert": "PaymentsDropping", "expr": "payments_dropped_total > 0", "for": "5m", "sev": "warning", "ns": "payments", "m": "payments_dropped_total", "w": "payments-api"})
        self.assertRegex(got["plan_rule"]["on"], r"^\d{4}-\d\d-\d\d$")

    def test_a_rule_that_never_clears_is_not_usable(self):
        # One firing however long it lasts, so the number of firings alone lets it through.
        for name, start, minutes in (("always on", 0, self.at(14)), ("on since the failure", self.at(9, 5), self.at(5)),
                                     ("days before the failure", self.at(7), self.at(3))):
            got = self.measure([[self.API, start, minutes]])
            self.assertNotIn("finding", got, name)
            self.assertEqual((got["verdict"], got["firings"]), ("too_noisy", 1), name)
            self.assertIn("Fires while nothing fails", got["reason"], name)

    def test_always_on_is_not_usable_when_the_counter_rises_every_day(self):
        rises = [[{"k8s_deployment_name": "payments-api"}, [10] * 13 + [400]]]
        got = self.measure([[self.API, 0, self.at(14)]], rises)
        self.assertEqual(got["verdict"], "too_noisy")
        self.assertIn("Stays on too long", got["reason"])

    def test_a_failure_that_lasts_may_fire_for_as_long(self):
        rises = [[{"k8s_deployment_name": "payments-api"}, [0] * 8 + [300, 900, 200, 0, 0, 0]]]
        # Two days and a half, and the hour its window needs to clear after midnight.
        got = self.measure([[self.API, self.at(8, 13), self.at(2, 12) + 1]], rises)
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
