---
name: read-scan
description: How to turn one collected app scan into findings, and what a scan covers.
---
# Reading a scan

`collect_scans` answers, for a scan that ended, `outcome` and:
- `findings`: one per template that matched, each with `severity` (critical, high, medium, low, info),
  `category` (`exposure`, `misconfiguration`, `exposed_panel`, `injection`, `technology`), `name`, `template_id`,
  `matcher_name` and `route`. An `info` match seen on many routes is one line with `routes_count`;
- `routes`: each route requested once signed out, with its `status` and `open` (it answered 2xx). Routes come
  from the crawl (links, JavaScript, robots.txt, sitemap.xml, directory listings), the spec and `extra_routes`;
- `spec`: the app's OpenAPI or Swagger spec when it serves one, and how many routes it lists;
- `client_routes`: a single-page app's own pages, read from the route table in its JavaScript (Angular, React
  Router, Vue), with `/#/` in front when `hash_router` is true. They include pages no link shows a signed-out
  visitor. They were not requested: the server answers each with the same page, and the page's data comes from
  its API, which the scan checks separately;
- `fuzz`: `off`; `ran` (every URL with a query was fuzzed); `partial` (only the first 20); `no_inputs` (on, but
  no URL with a query was found); `skipped` or `timed_out` (the time ran out); `failed`; `filter_failed`. Only
  `ran` counts as checked. `fuzz_urls` says how many URLs were fuzzed;
- `crawl` (`ok`, or `unavailable` when the crawler could not be downloaded or checked), `crawled_urls`,
  `routes_requested`, `pages_checked`, `folders_checked`, `files_checked`, `api_prefixes_checked`;
- `notes`, `templates`, `excluded_non_get`, `requests`, `elapsed_seconds`, `findings_dropped`.

The scan's own checks, by `template_id`:
- `nb-dir-listing` (medium): a folder of the app lists its files.
- `nb-sensitive-file-linked`: the crawl found a backup, key store or configuration file linked, usually from a
  listing. Medium when it answered 2xx, low when it refused; either way, say it is linked and the fix is to
  remove it.
- `nb-backup-file` (medium): a `.bak`, `~`, `.old`, `.orig` or `.swp` copy of a file is served.
- `nb-error-disclosure` (low): a made-up path under an API prefix answered with a stack trace or framework
  error page; `matcher_name` says which kind. Fix: generic error replies in production builds.
- `nb-cors-reflect` (medium): any origin may read the app's replies with the user's cookies.
- `nb-sqli-error` (high, `injection`): a quote added to the query parameter `parameter` made the reply show a
  database error; `matcher_name` names the database. The parameter's value reaches SQL unescaped. Fix: bind it as a query
  parameter instead of building the SQL from text.
- `nb-xss-reflect` (medium, `injection`): a made-up tag added to the query parameter `parameter` came back unencoded in an
  HTML page. Fix: encode the value for HTML where the page writes it.

## Outcome
- `ok`: the scan ran. Its findings are below. A note that it stopped at its 12-minute limit means it is
  partial: say so in the finding's detail and the summary.
- `unreachable`: the app gave no HTTP answer, or its Service had no ready pod. Never clean: skip it with that reason.
- A note that checks were left out to keep within the time limit, or that the crawler was unavailable,
  means fewer routes were checked: say so in the summary.
- `crashed`: no result line (out of memory, deadline, the pod was removed). Skip it with the notes.
- `failed`: the image's templates could not be read, the GET-only filter failed, or the scanner stopped early. Skip it with the notes.

## Findings
One finding per app (`namespace/service` or host) and category, for `exposure`, `misconfiguration`,
`exposed_panel` and `injection` only:
- Only matches with severity critical, high, medium or low count. `info` matches (missing headers, a product
  detected) and the `technology` category make no finding; name the products detected in the summary.
- `severity`: `critical` when any match in the category is critical or high, `warning` otherwise.
- `title`: what is open, in plain words, from the most severe match, e.g. "Qdrant UI open without sign-in",
  "Temporal Web UI open without sign-in", "Spring Boot actuator env exposed". Findings of one cause get the
  same title.
- `detail`: who can do what, then every counted match as `<template_id> (<severity>) on <route>` (with
  `?<parameter>` for an injection match), and the
  open routes from `routes` that look like an admin or API path. Never a response or a value.
- Client routes are no finding on their own. Name in the summary those that look like an admin, internal,
  debug or scoring page (`/#/administration`, `/admin`, `/score-board`), so a person checks that their API
  refuses a signed-out caller.
- `fix`: the specific fix for the product when the template names one (turn on its authentication, set its
  API key, don't expose the debug endpoint, remove the file), then the general one: allow only the pods that
  need it with a NetworkPolicy.

## What a scan covers
Checked, signed out, from inside the cluster - at the Service's in-cluster address, or at the host through
its Ingress or load balancer, as anyone on the internet would reach it (`url` says which; http only when the
host's Ingress has no TLS and https gave no answer):
- A05 Security misconfiguration: default and debug pages, exposed admin panels, framework endpoints,
  exposed files and configuration.
- A01 Broken access control, partly: routes that answer signed out (from the spec and `extra_routes`), and a
  single-page app's own pages from its route table.
- A03 Injection, partly, only with `fuzz_query_params`: SQL errors and reflected cross-site scripting in the
  query parameters of crawled URLs and of API calls with a query found in the app's JavaScript (such as
  `/search?q=`), GET only, one parameter at a time.
- A06 Vulnerable and outdated components, partly: software a template detects by version.

Not checked: anything behind sign-in, logic flaws, other users' data (no second user), injection other than the
query fuzzing above (blind or time-based SQL injection, form fields, headers, paths), DOM-only cross-site scripting,
routes added at run time or by file name (Next.js), server-side request forgery and anything that needs a request
other than GET or HEAD. Templates
that send another method, or that send to another host (they check a found secret against its provider), are
left out before the scan: `excluded_non_get` says how many.
