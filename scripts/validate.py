#!/usr/bin/env python3
"""Validate every template file against the JSON schema, repo conventions, and the
workflow-engine semantics that runbook-server enforces at sync/apply time.

Two layers of checks:

1. Structural (JSON Schema in schema/template.schema.json) — shape, enums, required
   keys, slug == file name, no duplicate slugs.
2. Workflow semantics (this file) — the same rules the engine applies in
   runbook-server/internal/model/validation.go and internal/tasks/registry.go.
   These catch the failures the JSON schema can't: an unknown / mistyped task
   `type` (rejected at sync time as "task not found"), a `depends_on` pointing at a
   task that does not exist, duplicate task ids, dependency cycles, an unsupported
   trigger type, or a malformed duration. This is the offline equivalent of
   `nbctl workflow validate` — no backend or secrets required, so it also runs on
   fork PRs.

Run by CI on every PR (see .github/workflows/validate.yaml)."""
import glob
import json
import os
import re
import sys

import jsonschema
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_PATH = os.path.join(ROOT, "schema", "template.schema.json")
TEMPLATES_GLOB = os.path.join(ROOT, "templates", "*.yaml")

# Supported workflow task `type` strings. Source of truth:
# runbook-server/internal/tasks/registry.go (NewInitializedTaskRegistry). A
# template that references a type not in this set is rejected by the engine at
# sync time ("task not found: <type>"). Keep this list in sync when the engine
# registers a new task type; an unknown type here is a hard error, not a warning.
TASK_TYPES = {
    # core control flow
    "core.approval", "core.call-workflow", "core.foreach", "core.group",
    "core.print", "core.switch", "core.wait",
    # data
    "data.filter", "data.transform",
    # database
    "dbms.query", "dbms.redis.cli",
    # events / audit
    "events.store", "events.add_evidence",
    # crypto
    "crypto.encode", "crypto.decode", "crypto.hash", "crypto.encrypt", "crypto.decrypt",
    # chat
    "google_chat.join_space", "slack.join_channel",
    # integrations / scripting
    "integrations.http", "integrations.ssh", "scripting.run_script",
    # notifications
    "notifications.add_channel_members", "notifications.add_reaction",
    "notifications.create_channel", "notifications.dm",
    "notifications.email", "notifications.im", "notifications.read_thread",
    # tickets / incidents
    "tickets.acknowledge", "tickets.add_comment", "tickets.assign", "tickets.create",
    "tickets.escalate", "tickets.get", "tickets.get_comments", "tickets.resolve",
    "tickets.transition", "tickets.update",
    # alert rules
    "alerts.create_rule", "alerts.disable_rule",
    # kubernetes
    "k8s.cli", "k8s.continuous_rightsize", "k8s.horizontal_rightsize",
    "k8s.node_graceful_shutdown", "k8s.pod_delete", "k8s.pv_rightsize",
    "k8s.rollout_undo", "k8s.vertical_rightsize", "k8s.workload_restart",
    # cloud CLIs (canonical + aliases)
    "cloud.aws.cli", "cloud.azure.cli", "cloud.gcp.cli", "cloud.k8s.cli",
    "aws.cli", "azure.cli", "gcp.cli",
    # cicd / mq / scm
    "cicd.argocd.cli", "mq.rabbitmqadmin.cli", "scm.github.cli", "scm.gitlab.cli",
    "scm.github.open_pull_request",
    # observability
    "observability.logs", "observability.log_groups", "observability.metrics",
    "observability.traces",
    # network diagnostics
    "network.dns", "network.http_check", "network.ntp", "network.ping", "network.ssl", "network.tcp",
    "network.traceroute", "network.whois",
    # ai / llm
    "llm.a2a_call", "llm.classify", "llm.event_investigate", "llm.investigate",
    "llm.mcp_call", "llm.nubi", "llm.router", "llm.summary",
    # internal optimization
    "vertical_rightsize_generate",
}

# Triggers the engine accepts (model.ValidateWorkflowTrigger).
TRIGGER_TYPES = {"schedule", "manual", "webhook", "event", "optimization"}

# Tasks that change a live workload. A template that can start without a person
# (webhook / event / schedule) must ask a person first (#41480).
CHANGE_TASK_TYPES = {
    "k8s.workload_restart", "k8s.vertical_rightsize", "k8s.horizontal_rightsize",
    "k8s.pv_rightsize", "k8s.pod_delete", "k8s.node_graceful_shutdown",
    "k8s.rollout_undo",
}
ARGOCD_CHANGE_RE = re.compile(r"\bapp\s+(sync|rollback|delete|set|patch)\b")
UNATTENDED_TRIGGERS = {"webhook", "event", "schedule"}

# Task id: alphanumeric / hyphen / underscore, 3-64 chars (model.ValidateTaskID).
TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
# Workflow name: starts/ends alphanumeric, spaces/hyphens/underscores inside,
# 3-50 chars (model.ValidateWorkflowName).
NAME_RE = re.compile(r"^[a-zA-Z0-9](?:[a-zA-Z0-9 _-]*[a-zA-Z0-9])?$")
# Go time.ParseDuration units; durations may be concatenated (e.g. "1h30m").
DURATION_RE = re.compile(r"^(\d+(\.\d+)?(ns|us|µs|ms|s|m|h))+$")

# Defaults only the tenant can know: a dummy host, or one fixed AWS region.
DUMMY_DEFAULT_RE = re.compile(r"\bexample\.(com|org|net)\b", re.IGNORECASE)
REGION_INPUT_IDS = {"region", "aws_region"}


def _is_duration(s):
    return isinstance(s, str) and bool(DURATION_RE.match(s))


def _input_default_errors(inputs):
    errs = []
    for inp in inputs or []:
        if not isinstance(inp, dict):
            continue
        iid, default = inp.get("id"), inp.get("default")
        values = default if isinstance(default, list) else [default]
        if any(isinstance(v, str) and DUMMY_DEFAULT_RE.search(v) for v in values):
            errs.append(f"input {iid!r}: default {default!r} is a placeholder; leave it empty and mark the input required")
        if iid in REGION_INPUT_IDS:
            if default not in (None, ""):
                errs.append(f"input {iid!r}: default region {default!r} silently limits every run to it; make the input required")
            elif inp.get("required") is not True:
                errs.append(f"input {iid!r}: region input must be required: true so the form asks for it")
    return errs


def validate_workflow_semantics(doc, rel):
    """Return a list of error strings for the engine-level rules. Mirrors
    runbook-server/internal/model/validation.go."""
    errs = []

    name = doc.get("name", "")
    if not (3 <= len(name) <= 50) or not NAME_RE.match(name):
        errs.append(f"name {name!r} must be 3-50 chars, alphanumeric with spaces/_/- inside")

    definition = doc.get("definition") or {}

    version = definition.get("version")
    if version is not None and version != "v1":
        errs.append(f"definition.version must be \"v1\", got {version!r}")

    for trig in definition.get("triggers") or []:
        ttype = trig.get("type") if isinstance(trig, dict) else None
        if ttype not in TRIGGER_TYPES:
            errs.append(f"unsupported trigger type {ttype!r} (allowed: {sorted(TRIGGER_TYPES)})")

    tasks = definition.get("tasks") or []
    ids = [t.get("id") for t in tasks if isinstance(t, dict)]
    id_set = set()
    for t in tasks:
        if not isinstance(t, dict):
            errs.append("each task must be a mapping")
            continue
        tid = t.get("id", "")
        if not (3 <= len(str(tid)) <= 64) or not TASK_ID_RE.match(str(tid)):
            errs.append(f"task id {tid!r} must be 3-64 chars, [a-zA-Z0-9_-]")
        if tid in id_set:
            errs.append(f"duplicate task id {tid!r}")
        id_set.add(tid)

        ttype = t.get("type")
        if ttype not in TASK_TYPES:
            errs.append(f"task {tid!r}: unknown task type {ttype!r} (engine rejects at sync time)")

        if t.get("timeout") and not _is_duration(t["timeout"]):
            errs.append(f"task {tid!r}: invalid timeout {t['timeout']!r}")

        for dep in t.get("depends_on") or []:
            if dep == tid:
                errs.append(f"task {tid!r}: self-dependency")
            elif dep not in ids:
                errs.append(f"task {tid!r}: depends_on missing task {dep!r}")

    unattended = sorted({tr.get("type") for tr in definition.get("triggers") or []
                         if isinstance(tr, dict)} & UNATTENDED_TRIGGERS)
    has_approval = any(isinstance(t, dict) and t.get("type") == "core.approval" for t in tasks)
    if unattended and not has_approval:
        for t in tasks:
            if not isinstance(t, dict):
                continue
            cmd = str((t.get("params") or {}).get("command", ""))
            if t.get("type") in CHANGE_TASK_TYPES or (
                    t.get("type") == "cicd.argocd.cli" and ARGOCD_CHANGE_RE.search(cmd)):
                errs.append(f"task {t.get('id')!r} changes a live workload and the template can start "
                            f"without a person ({', '.join(unattended)}); add a core.approval before it")
    errs.extend(_input_default_errors(definition.get("inputs")))

    # Cycle detection over depends_on (DFS), matching the engine.
    adj = {t.get("id"): list(t.get("depends_on") or []) for t in tasks if isinstance(t, dict)}
    visited, rec = set(), set()

    def has_cycle(node):
        if node in rec:
            return True
        if node in visited:
            return False
        visited.add(node)
        rec.add(node)
        for d in adj.get(node, []):
            if has_cycle(d):
                return True
        rec.discard(node)
        return False

    for node in list(adj):
        if has_cycle(node):
            errs.append(f"circular dependency involving task {node!r}")
            break

    # Sum of task timeouts must not exceed the workflow timeout (engine rule).
    wf_timeout = definition.get("timeout")
    if _is_duration(wf_timeout):
        wf_secs = _duration_seconds(wf_timeout)
        total = sum(_duration_seconds(t["timeout"]) for t in tasks
                    if isinstance(t, dict) and _is_duration(t.get("timeout")))
        if total and total > wf_secs:
            errs.append(f"sum of task timeouts ({total}s) exceeds workflow timeout ({wf_secs}s)")

    return errs


_UNIT_SECS = {"ns": 1e-9, "us": 1e-6, "µs": 1e-6, "ms": 1e-3, "s": 1, "m": 60, "h": 3600}


def _duration_seconds(s):
    return sum(float(num) * _UNIT_SECS[unit]
               for num, _frac, unit in re.findall(r"(\d+(\.\d+)?)(ns|us|µs|ms|s|m|h)", s))


def bee_yaml_errors(root=ROOT):
    """Every YAML file of a task agent pack must parse: the platform reads them all
    when it loads the pack (evals included), and one bad file refuses the whole pack."""
    out = []
    paths = []
    for d, _, names in os.walk(os.path.join(root, "bees")):  # os.walk enters .bee/, glob does not
        paths += [os.path.join(d, n) for n in names if n.endswith((".yaml", ".yml"))]
    for path in sorted(paths):
        try:
            yaml.safe_load(open(path, "rb").read())
        except yaml.YAMLError as e:
            out.append((path, f"invalid YAML: {str(e).splitlines()[0]}"))
    return out


def bee_automation_timeout_errors(root=ROOT):
    """A pack automation whose step timeouts add up to more than its own timeout is refused when the
    pack is installed (model.ValidateWorkflowDefinition, task_timeouts_exceed_workflow)."""
    out = []
    for path in sorted(glob.glob(os.path.join(root, "bees", "*", "automations", "*.yaml"))):
        try:
            definition = (yaml.safe_load(open(path, "rb").read()) or {}).get("definition") or {}
        except yaml.YAMLError:
            continue  # bee_yaml_errors reports it
        wf_timeout = definition.get("timeout")
        if not _is_duration(wf_timeout):
            continue
        total = sum(_duration_seconds(t["timeout"]) for t in definition.get("tasks") or []
                    if isinstance(t, dict) and _is_duration(t.get("timeout")))
        if total > _duration_seconds(wf_timeout):
            out.append((path, f"sum of task timeouts ({total:g}s) exceeds workflow timeout ({wf_timeout}); the install refuses it"))
    return out


def main():
    schema = json.load(open(SCHEMA_PATH))
    files = sorted(glob.glob(TEMPLATES_GLOB))
    if not files:
        print("no templates found", file=sys.stderr)
        sys.exit(1)

    errors = 0
    slugs = set()
    for path in files:
        name = os.path.basename(path)
        rel = os.path.relpath(path, ROOT)
        try:
            doc = yaml.safe_load(open(path, "rb").read())
        except yaml.YAMLError as e:
            print(f"::error file={path}::invalid YAML: {e}")
            errors += 1
            continue
        try:
            jsonschema.validate(doc, schema)
        except jsonschema.ValidationError as e:
            print(f"::error file={path}::schema validation failed: {e.message}")
            errors += 1
            continue
        stem = os.path.splitext(name)[0]
        if doc.get("slug") != stem:
            print(f"::error file={path}::slug {doc.get('slug')!r} must equal file name {stem!r}")
            errors += 1
        if doc.get("slug") in slugs:
            print(f"::error file={path}::duplicate slug {doc.get('slug')!r}")
            errors += 1
        slugs.add(doc.get("slug"))

        for msg in validate_workflow_semantics(doc, rel):
            print(f"::error file={path}::{msg}")
            errors += 1

    for path, msg in bee_yaml_errors() + bee_automation_timeout_errors():
        print(f"::error file={path}::{msg}")
        errors += 1

    if errors:
        print(f"\n{errors} validation error(s).", file=sys.stderr)
        sys.exit(1)
    print(f"OK: {len(files)} template(s) valid.")


if __name__ == "__main__":
    main()
