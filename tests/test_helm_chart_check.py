"""Helm Chart Check: the scripts of its daily check, from the listing to the answer."""

import json
import os
import re
import shutil
import subprocess
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACK = os.path.join(ROOT, "bees", "helm_chart_check")
with open(os.path.join(PACK, "automations", "check_releases.yaml")) as f:
    TASKS = {t["id"]: t for t in yaml.safe_load(f)["definition"]["tasks"]}
with open(os.path.join(PACK, ".bee", "bee.yaml")) as f:
    MANIFEST = yaml.safe_load(f)

BITNAMI = "https://charts.bitnami.com/bitnami"
GRAFANA = "https://grafana.github.io/helm-charts"
NOW = "2026-12-30T07:00:00Z"


def between_steps(value):
    """The platform hands an empty list to the next step as null."""
    if isinstance(value, dict):
        return {k: between_steps(v) for k, v in value.items()}
    if isinstance(value, list):
        return [between_steps(v) for v in value] or None
    return value


def run(step, data):
    params = TASKS[step]["params"]
    # The step's template has to give the script the fields this test gives it, and all the script reads.
    given = set(re.findall(r'"(\w+)": \{[{%]', params["input"]))
    if given != set(data) or not set(re.findall(r"\bdata\.(\w+)", params["expression"])) <= given:
        raise AssertionError("%s is given %s, not %s" % (step, sorted(given), sorted(data)))
    data = between_steps(data)
    script = "const data = %s; process.stdout.write(JSON.stringify(%s));" % (
        json.dumps(data), TASKS[step]["params"]["expression"].strip().rstrip(";"))
    out = subprocess.run(["node", "-"], input=script, capture_output=True, text=True)
    if out.returncode:
        raise AssertionError(out.stderr)
    return json.loads(out.stdout)


def release(name, chart, version="1.0.0", **more):
    return {"namespace": "apps", "name": name, "status": "deployed", "chart": chart, "chart_version": version,
            "app_version": "1", "home": "https://%s.example" % chart, "sources": [], "deprecated": False,
            "images": [], "images_total": 0, **more}


def found(repository=GRAFANA, publisher="grafana"):
    return {"match": "found", "repository": repository, "publisher": publisher, "suggestions": [], "suggestions_total": 1}


def choice(match, *suggestions, repository=""):
    return {"match": match, "repository": repository, "suggestions_total": len(suggestions), "suggestions": [
        {"repository": r, "publisher": p, "official": o, "verified": o} for r, p, o in suggestions]}


def fact(latest="1.0.0", behind=0, **more):
    return {"status": "read", "latest_version": latest, "latest_app_version": "", "major_versions_behind": behind,
            "deprecated": False, "version_listed": True, "notices": [], **more}


def check(releases, directory=None, facts=None, choices=None, scans=None, flux="none", limited=False, settings="",
          plan=None, only="", scheduled=True, listing_error=None):
    """One run of the automation. directory is by chart, facts by chart or (repository, chart), choices by sentence.
    A None in facts is a repository whose pod gave nothing."""
    seen = {"lookups": [], "reads": [], "judged": []}
    plan_json = json.dumps(plan or {})
    if listing_error is not None:
        out = run("report", {"now": NOW, "listing_error": listing_error, "known": None, "resolve": None, "compared": None,
                             "judged": [], "scans": None, "plan_json": plan_json})
        return json.loads(out["json"]), seen
    known = run("known", {"listing": {"releases": releases, "total": len(releases), "flux": flux, "limited": limited},
                          "chart_sources": settings, "only": only, "plan_json": plan_json})
    seen["lookups"] = [c["chart"] for c in known["lookups"]]
    looked_up = None if directory is None else {
        "charts": [{"chart": c["chart"], **directory.get(c["chart"], {"match": "not_public"})} for c in known["lookups"]]}
    resolved = run("resolve", {"known": known, "directory": looked_up})
    read = []
    for source in resolved["repositories"]:
        seen["reads"].append(source["repository"])
        charts = []
        for c in source["charts"]:
            f = (facts or {}).get((source["repository"], c["chart"]), (facts or {}).get(c["chart"], fact()))
            if f is not None:
                charts.append({**c, **f})
        read.append({"result": json.dumps({"repository": source["repository"], "charts": charts}) if charts else "{}"})
    compared = run("compare", {"rows": resolved["rows"], "read": read, "plan_json": plan_json, "asked": known["asked"],
                               "is_scheduled": scheduled})
    seen["judged"] = [j["chart"] for j in compared["judge"]]
    judged = [{"key": j["key"], "choice": (choices or {}).get(j["chart"], "")} for j in compared["judge"]]
    images = None if scans is None else [
        {"namespace": i["namespace"], "image": i["image"], "running": True, "status": "not_scanned", **scans.get(i["image"], {})}
        for i in compared["images"]]
    out = run("report", {"now": NOW, "listing_error": "", "known": known, "resolve": resolved, "compared": compared,
                         "judged": judged, "scans": images, "plan_json": plan_json})
    return json.loads(out["json"]), seen


def of(answer, name, target=None):
    return [f for f in answer["findings"] if f["check"] == name and (target is None or f["target"] == target)]


def reason(answer, target, name="helm_version_behind"):
    return next(s["reason"] for s in answer["skipped"] if s["target"] == target and s["check"] == name)


@unittest.skipUnless(shutil.which("node"), "needs node to run the steps' scripts")
class HelmChartCheckTest(unittest.TestCase):
    def assert_complete(self, answer, releases):
        """Every release is checked or skipped, once, for both checks, and the answer fits the manifest."""
        for name in ("helm_version_behind", "helm_source_deprecated"):
            told = [r["target"] for r in answer["checked"] + answer["skipped"] if r["check"] == name]
            self.assertEqual(sorted(told), sorted("helm:apps/" + r["name"] for r in releases))
        checked = {(c["target"], c["check"]) for c in answer["checked"]}
        fields = MANIFEST["output"]["findings"]["items"]
        for f in answer["findings"]:
            self.assertIn((f["target"], f["check"]), checked)
            self.assertLessEqual(set(f), set(fields["properties"]))
            self.assertLessEqual(set(fields["required"]), set(f))
            self.assertIn(f["check"], fields["properties"]["check"]["enum"])
            self.assertIn(f.get("unit", "charts"), MANIFEST["findings"]["units"])
            self.assertNotIn("'", f["title"] + f["detail"] + f["fix"] + f.get("fix_code", ""))
        self.assertIn(answer["verdict"], MANIFEST["output"]["verdict"]["enum"])
        self.assertLessEqual(len(json.dumps(answer["plan"])), 16 << 10)

    def test_every_release_is_named_whatever_happened_to_it(self):
        releases = [release("behind", "a"), release("current", "b"), release("private", "ours"), release("unclear", "c"),
                    release("down", "d"), release("lost", "e"), release("nameless", ""), release("refused", "f")]
        out, _ = check(releases, directory={"a": found(), "b": found(), "c": choice("unclear", (GRAFANA, "x", False)),
                                            "d": found("https://down.example"), "e": found("https://lost.example"),
                                            "f": found("oci://refused.example/charts")},
                       facts={"a": fact("3.0.0", 2), "d": {"status": "unreachable", "reason": "no such host"}, "e": None,
                              "f": {"status": "needs_credentials", "reason": "denied"}})
        answer = out["answer"]
        self.assertFalse(out["needs_ai"])
        self.assert_complete(answer, releases)
        self.assertEqual(answer["headline"], "Checked 2 of 8 Helm releases: 1 behind, 0 with a source no longer maintained")
        self.assertEqual([(f["target"], f["value"]) for f in of(answer, "helm_version_behind")], [("helm:apps/behind", 2)])
        self.assertIn("could not be reached", reason(answer, "helm:apps/down"))
        self.assertIn("could not be read", reason(answer, "helm:apps/lost"))
        self.assertIn("name and version", reason(answer, "helm:apps/nameless"))
        self.assertIn("or does not have this chart", reason(answer, "helm:apps/refused"))
        self.assertEqual(reason(answer, "helm:apps/private"), "not in the public chart directory")

    def test_the_order_of_sources(self):
        releases = [release("flux", "redis", repository="https://flux.example/charts", installed_by="flux"),
                    release("own", "redis"), release("other", "redis"), release("auto", "loki")]
        settings = "# ours\nredis = https://all.example/charts/  # every redis\napps/own=oci://own.example/charts/redis\n"
        out, seen = check(releases, directory={"loki": found()}, settings=settings)
        self.assertEqual(seen["lookups"], ["loki"])
        self.assertEqual(sorted(seen["reads"]), ["https://all.example/charts", "https://flux.example/charts", GRAFANA, "oci://own.example/charts"])
        self.assertEqual(out["answer"]["verdict"], "all_current")

    def test_a_skipped_chart_and_an_empty_line(self):
        releases = [release("a", "a"), release("b", "b")]
        out, _ = check(releases, directory={"b": choice("unclear", (GRAFANA, "x", False))}, settings="a=skip\nb=")
        self.assertEqual(reason(out["answer"], "helm:apps/a"), "skipped in Chart sources")
        missing = of(out["answer"], "helm_sources_missing")[0]
        self.assertEqual(missing["value"], 1)
        self.assertIn("\nb=", missing["fix_code"])

    def test_the_list_can_be_pasted_back(self):
        releases = [release("loki", "loki", "6.1.0"), release("prom", "prometheus"), release("prom2", "prometheus", "2.0.0"),
                    release("gone", "temporal", "0.4.0")]
        directory = {"loki": choice("unclear", (GRAFANA, "grafana", False), ("https://m.example", "it's", False)),
                     "prometheus": choice("suggested", ("https://p.example/charts", "prometheus-community", True), repository="https://p.example/charts"),
                     "temporal": choice("version_not_listed", ("https://t.example", "temporalio", False))}
        out, _ = check(releases, directory=directory)
        self.assert_complete(out["answer"], releases)
        missing = of(out["answer"], "helm_sources_missing")[0]
        self.assertEqual((missing["value"], missing["unit"], missing["severity"]), (3, "charts", "info"))
        self.assertIn("prometheus=https://p.example/charts", missing["fix_code"])
        self.assertIn("no public repository lists your version 0.4.0", missing["fix_code"])
        # Pasted as it is, only the filled-in line counts; the others stay on the list.
        again, seen = check(releases, directory=directory, settings=missing["fix_code"])
        self.assertEqual(seen["reads"], ["https://p.example/charts"])
        self.assertEqual(of(again["answer"], "helm_sources_missing")[0]["value"], 2)
        # Completed, the finding closes.
        done, _ = check(releases, directory=directory, settings=missing["fix_code"] + "\nloki=skip\ntemporal=https://t.example")
        self.assertEqual(of(done["answer"], "helm_sources_missing"), [])
        self.assertIn({"target": "all", "check": "helm_sources_missing"}, done["answer"]["checked"])

    def test_lines_that_do_not_work_are_named_without_their_value(self):
        releases = [release("a", "a"), release("b", "b")]
        settings = "a=https://user:hunter2@x.example\nb=https://ok.example\nhttps://user:hunter2@y.example\nc=http://plain.example\nadmin:hunter2@z.example\nadmin:hunter2=x"
        out, _ = check(releases, directory={}, settings=settings, facts={"b": {"status": "chart_not_listed", "reason": "x"}})
        missing = of(out["answer"], "helm_sources_missing")[0]
        self.assertEqual(missing["value"], 6)
        self.assertNotIn("hunter2", json.dumps(out))
        self.assertIn("line 1, a (", missing["detail"])
        self.assertIn("line 3 (", missing["detail"])
        self.assertIn("https://ok.example does not have the chart b", missing["detail"])
        self.assertNotIn("fix_code", missing)

    def test_an_older_chart_of_the_same_name_is_not_the_source(self):
        for listed in ({"version_listed": False}, {}):
            facts = {"redis": {k: v for k, v in {**fact("3.0.0"), "version_listed": None, **listed}.items() if v is not None}}
            out, _ = check([release("r", "redis", "18.0.0")], settings="redis=https://wrong.example", facts=facts)
            self.assertEqual(out["answer"]["verdict"], "not_checked")
            self.assertIn("only has older versions", reason(out["answer"], "helm:apps/r", "helm_source_deprecated"))
            self.assertIn("older than the installed 18.0.0", of(out["answer"], "helm_sources_missing")[0]["detail"])
        # A prerelease that the repository lists is newer than its latest stable version, and fine.
        out, _ = check([release("r", "redis", "4.0.0-rc.1")], settings="redis=https://ok.example", facts={"redis": fact("3.9.0")})
        self.assertEqual(out["answer"]["verdict"], "all_current")
        # A kept source is dropped, so the directory is asked again.
        plan = check([release("r", "redis")], directory={"redis": found()})[0]["answer"]["plan"]
        out, _ = check([release("r", "redis", "18.0.0")], plan=plan, facts={"redis": fact("3.0.0", version_listed=False)})
        self.assertEqual(out["answer"]["plan"]["sources"], {})

    def test_a_flux_repository_that_cannot_be_read_is_not_swapped_for_another(self):
        releases = [release("f", "a", repository="http://museum.svc/charts", installed_by="flux")]
        out, seen = check(releases, directory={"a": found()})
        self.assertEqual((seen["lookups"], seen["reads"]), ([], []))
        self.assertIn("Flux installed it", reason(out["answer"], "helm:apps/f"))
        _, seen = check(releases, settings="a=https://museum.example/charts")
        self.assertEqual(seen["reads"], ["https://museum.example/charts"])

    def test_more_images_or_charts_than_can_be_looked_up(self):
        releases = [release("r%04d" % i, "a", images=["i%d-%d" % (i, k) for k in range(6)], images_total=6) for i in range(900)]
        clean = {"i%d-%d" % (i, k): {"status": "clean", "critical": 0, "high": 0} for i in range(900) for k in range(6)}
        out, _ = check(releases, directory={"a": found()}, facts={"a": fact("2.0.0", 1)}, scans=clean)
        last = of(out["answer"], "helm_version_behind", "helm:apps/r0899")[0]["detail"]
        self.assertIn("too many images", last)
        self.assertNotIn("running now", last)
        releases = [release("r%04d" % i, "c%d" % i) for i in range(1001)]
        out, seen = check(releases, directory={})
        self.assertEqual(len(seen["lookups"]), 1000)
        self.assertIn("more than 1000", reason(out["answer"], "helm:apps/r1000"))
        self.assertIn("too many", reason(out["answer"], "all", "helm_sources_missing"))
        self.assertNotIn({"target": "all", "check": "helm_sources_missing"}, out["answer"]["checked"])

    def test_a_directory_that_cannot_be_read_closes_nothing(self):
        plan = check([release("a", "a")], directory={"a": found()})[0]["answer"]["plan"]
        out, seen = check([release("a", "a"), release("b", "b")], directory=None, plan=plan)
        self.assertEqual((seen["lookups"], seen["reads"]), (["b"], [GRAFANA]))
        self.assertIn("directory could not be read", reason(out["answer"], "helm:apps/b"))
        self.assertIn("directory could not be read", reason(out["answer"], "all", "helm_sources_missing"))
        self.assertNotIn({"target": "all", "check": "helm_sources_missing"}, out["answer"]["checked"])

    def test_a_found_source_is_kept_until_it_loses_the_chart(self):
        first, _ = check([release("a", "a")], directory={"a": found()})
        self.assertEqual(list(first["answer"]["plan"]["sources"].values()), [[GRAFANA, "grafana"]])
        # The directory changed its mind: not asked again, and an upgrade of the release changes nothing.
        second, seen = check([release("a", "a", "2.0.0")], directory={"a": choice("unclear")}, plan=first["answer"]["plan"])
        self.assertEqual((seen["lookups"], seen["reads"]), ([], [GRAFANA]))
        self.assertEqual(second["answer"]["plan"], first["answer"]["plan"])
        lost, _ = check([release("a", "a")], directory={}, plan=second["answer"]["plan"], facts={"a": {"status": "chart_not_listed"}})
        self.assertEqual(lost["answer"]["plan"]["sources"], {})
        # A private chart with the same name has another home page, so it does not get the source.
        _, seen = check([release("b", "a", home="https://ours.example")], directory={}, plan=first["answer"]["plan"])
        self.assertEqual(seen["lookups"], ["a"])

    def test_a_source_found_for_one_version_holds_for_the_other(self):
        releases = [release("new", "a", "2.0.0"), release("old", "a", "1.0.0")]
        known = run("known", {"listing": {"releases": releases, "flux": "none"}, "chart_sources": "", "only": "", "plan_json": "{}"})
        out = run("resolve", {"known": known, "directory": {"charts": [found(), choice("version_not_listed", (GRAFANA, "grafana", True))]}})
        self.assertEqual([r["repository"] for r in out["rows"]], [GRAFANA, GRAFANA])
        self.assertEqual((out["choose"], len(out["repositories"][0]["charts"])), ([], 2))

    def test_a_notice_is_judged_once_and_only_by_the_daily_run(self):
        notices = ["The flag x is deprecated.", "This chart isn't maintained any more."]
        args = {"directory": {"a": found()}, "facts": {"a": fact(notices=notices)}, "choices": {"a": "sentence_2"}}
        now, seen = check([release("a", "a")], scheduled=False, **args)
        self.assertEqual(seen["judged"], [])
        self.assertIn("not judged yet", reason(now["answer"], "helm:apps/a", "helm_source_deprecated"))
        self.assertIn({"target": "helm:apps/a", "check": "helm_version_behind"}, now["answer"]["checked"])
        daily, seen = check([release("a", "a"), release("b", "a")], **args)
        self.assertEqual(seen["judged"], ["a"])
        self.assertEqual(len(of(daily["answer"], "helm_source_deprecated")), 2)
        detail = of(daily["answer"], "helm_source_deprecated")[0]["detail"]
        self.assertIn("\u201cThis chart isn\u2019t maintained any more.\u201d", detail)
        self.assertNotIn("flag x", detail)
        # The next run, by hand too, uses the saved judgement and asks nobody.
        for scheduled in (True, False):
            again, seen = check([release("a", "a"), release("b", "a")], plan=daily["answer"]["plan"], scheduled=scheduled,
                                directory={}, facts=args["facts"])
            self.assertEqual(seen["judged"], [])
            self.assertEqual(again["answer"]["findings"], daily["answer"]["findings"])

    def test_a_notice_about_something_else_and_one_nobody_could_judge(self):
        facts = {"a": fact(notices=["schemaMigrator is deprecated."]), "b": fact(notices=["It is frozen."])}
        out, _ = check([release("a", "a"), release("b", "b")], directory={"a": found(), "b": found()}, facts=facts, choices={"a": "none", "b": "sentence_3"})
        answer = out["answer"]
        self.assertEqual(of(answer, "helm_source_deprecated"), [])
        self.assertIn({"target": "helm:apps/a", "check": "helm_source_deprecated"}, answer["checked"])
        self.assertIn("not judged yet", reason(answer, "helm:apps/b", "helm_source_deprecated"))
        self.assertEqual(len(answer["plan"]["verdicts"]), 1)

    def test_a_chart_marked_deprecated_needs_no_judgement(self):
        out, seen = check([release("p", "promtail", "6.17.0")], directory={"promtail": found()},
                          facts={"promtail": fact("6.17.1", deprecated=True, notices=["This chart is deprecated."])})
        self.assertEqual(seen["judged"], [])
        self.assertIn("marked deprecated", of(out["answer"], "helm_source_deprecated")[0]["detail"])
        self.assertEqual(out["answer"]["verdict"], "attention")

    def test_at_most_twenty_new_notices_a_run(self):
        names = ["c%02d" % i for i in range(25)]
        facts = {n: fact(notices=["%s is frozen." % n]) for n in names}
        out, seen = check([release(n, n) for n in names], directory={n: found() for n in names}, facts=facts, choices={n: "none" for n in names})
        self.assertEqual(len(seen["judged"]), 20)
        waiting = [s for s in out["answer"]["skipped"] if "not judged yet" in s["reason"]]
        self.assertEqual(len(waiting), 5)
        _, seen = check([release(n, n) for n in names], directory={}, facts=facts, plan=out["answer"]["plan"])
        self.assertEqual(len(seen["judged"]), 5)

    def test_an_unused_judgement_is_dropped_after_a_month(self):
        day = 20817  # 2026-12-30
        plan = {"verdicts": {"old": [1, day - 31], "recent": [0, day - 30], "bad": "x"}}
        out, _ = check([release("a", "a")], directory={"a": found()}, plan=plan)
        self.assertEqual(out["answer"]["plan"]["verdicts"], {"recent": [0, day - 30]})

    def test_the_plan_never_outgrows_its_limit(self):
        names = ["chart-with-a-rather-long-name-%03d" % i for i in range(300)]
        out, _ = check([release(n, n) for n in names], directory={n: found() for n in names},
                       plan={"verdicts": {"k%d" % i: [0, 20817] for i in range(2000)}})
        self.assertLess(len(json.dumps(out["answer"]["plan"])), 14000)
        self.assertGreater(len(out["answer"]["plan"]["sources"]), 50)

    def test_the_security_line_never_claims_more_than_was_scanned(self):
        images = ["a:1", "b:1", "c:1", "old:1"]
        scans = {"a:1": {"status": "vulnerable", "critical": 2, "high": 5, "scanned_at": "2026-12-27T01:00:00Z"},
                 "b:1": {"status": "failed", "critical": 1, "high": 0, "earlier_findings": True, "scanned_at": "2026-12-29T01:00:00Z"},
                 "old:1": {"status": "vulnerable", "critical": 50, "high": 50, "running": False}}
        args = {"directory": {"a": found()}, "facts": {"a": fact("2.0.0", 1)}}

        def detail(**more):
            return of(check([release("a", "a", images=images, images_total=9)], **args, **more)[0]["answer"], "helm_version_behind")[0]["detail"]
        text = detail(scans=scans)
        self.assertIn("3 Critical, 5 High (oldest scan 2026-12-27).", text)
        self.assertIn("1 of 3 running images have no scan result", text)
        self.assertIn("The last scan of 1 image failed", text)
        self.assertIn("Only 4 of its 9 images", text)
        self.assertIn("Image CVE Fix", text)
        self.assertIn("None of its 4 running images has a scan result", detail(scans={}))
        self.assertIn("scan results could not be read", detail())
        self.assertNotIn("Image CVE Fix", detail(scans={}))

    def test_a_new_scan_changes_no_finding_but_its_text(self):
        args = {"directory": {"a": found()}, "facts": {"a": fact("2.0.0", 1)}}
        rows = []
        for critical in (0, 9):
            out, _ = check([release("a", "a", images=["a:1"], images_total=1)], scans={"a:1": {"status": "vulnerable", "critical": critical, "high": 0}}, **args)
            rows.append([{k: v for k, v in f.items() if k != "detail"} for f in out["answer"]["findings"]])
        self.assertEqual(rows[0], rows[1])

    def test_flux_that_cannot_be_read(self):
        releases = [release("f", "a", installed_by="flux"), release("g", "b", installed_by="flux"), release("h", "c")]
        out, _ = check(releases, directory={"b": found(), "c": found()}, flux="not_readable")
        self.assertIn("Flux installed it", reason(out["answer"], "helm:apps/f"))
        self.assertIn({"target": "helm:apps/g", "check": "helm_version_behind"}, out["answer"]["checked"])
        self.assertIn("customResourceRead", of(out["answer"], "helm_flux_unreadable")[0]["fix"])
        self.assertEqual(of(out["answer"], "helm_sources_missing"), [])

    def test_at_most_forty_repositories_the_most_used_first(self):
        releases, directory = [], {}
        for i in range(45):
            directory["c%02d" % i] = found("https://r%02d.example" % i)
            releases += [release("r%02d-%d" % (i, k), "c%02d" % i) for k in range(2 if i >= 43 else 1)]
        out, seen = check(releases, directory=directory)
        self.assertEqual((len(seen["reads"]), seen["reads"][:2]), (40, ["https://r43.example", "https://r44.example"]))
        self.assertEqual(len([s for s in out["answer"]["skipped"] if "more than 40" in s["reason"]]), 10)
        self.assert_complete(out["answer"], releases)

    def test_the_same_cluster_gives_the_same_answer(self):
        releases = [release("b", "b"), release("a", "a"), release("c", "c")]
        args = {"directory": {"a": found(), "b": found(BITNAMI, "bitnami"), "c": choice("unclear")}, "facts": {"a": fact("2.0.0", 1)}}
        first, _ = check(releases, **args)
        second, _ = check(releases[::-1], **{**args, "plan": first["answer"]["plan"]})
        self.assertEqual(first, second)

    def test_a_listing_that_failed_says_what_to_fix(self):
        out, _ = check([], listing_error="activity error: the cluster agent is too old to list Helm releases: upgrade it to 0.1.33 or later")
        self.assertEqual(out, {"failed": "the cluster agent is too old to list Helm releases: upgrade it to 0.1.33 or later"})
        out, _ = check([], listing_error="list helm releases: dial tcp 10.0.0.1: token=abc")
        self.assertNotIn("abc", out["failed"])
        self.assertIn("is connected", out["failed"])

    def test_no_step_is_skipped_because_one_before_it_was(self):
        self.assertEqual([i for i, t in TASKS.items() if t.get("depends_on") and not t.get("if")], [])

    def test_no_releases_and_hidden_namespaces(self):
        out, _ = check([], limited=True)
        self.assertEqual(out["answer"]["verdict"], "no_releases")
        self.assertIn("left out", out["answer"]["summary"])

    def test_one_release_for_chat(self):
        releases = [release("grafana", "grafana", images=["g:1"], images_total=1), release("loki", "loki"), release("grafana-agent", "agent")]
        facts = {"grafana": fact("9.0.0", 8, notices=["The chart has moved."])}
        out, seen = check(releases, directory={"grafana": found()}, facts=facts, scans={"g:1": {"status": "clean", "critical": 0, "high": 0}},
                          only="grafana, helm:apps/graf")
        self.assertEqual((seen["lookups"], seen["judged"]), (["grafana"], []))
        self.assertNotIn("answer", out)
        self.assertEqual([r["release"] for r in out["releases"]], ["apps/grafana"])
        self.assertEqual(out["releases"][0]["notices"], ["The chart has moved."])
        # A question can pass on the source a daily run kept.
        plan = check(releases[:1], directory={"grafana": found()})[0]["answer"]["plan"]
        out, seen = check(releases, plan={"sources": plan["sources"]}, only="grafana", scheduled=False)
        self.assertEqual((seen["lookups"], seen["reads"]), ([], [GRAFANA]))
        out, _ = check(releases, directory={"grafana": found()}, only="grafana, helm:apps/graf")
        self.assertEqual(out["not_found"], [{"name": "apps/graf", "similar": ["apps/grafana", "apps/grafana-agent"]}])


if __name__ == "__main__":
    unittest.main()
