# App Security Scan

Finds what anyone could open in your web apps in a non-production cluster without signing in: admin panels,
open APIs, exposed files and misconfiguration. It scans a Service at its in-cluster address, or a public host
the cluster itself serves (a host of one of its Ingresses, or a LoadBalancer Service's address) as anyone on the
internet would reach it.

1. Once a day it collects the scans the last run started and lists what they found on its page, one finding per
   app and kind of problem, with the routes that showed it and the fix.
2. It opens a ticket for each new Critical or High finding if you chose a ticket project.
3. It starts the next scan of each app you listed. A scan is a Kubernetes Job in the agent's namespace that
   runs the Nuclei scanner (`ghcr.io/nudgebee/nuclei`: Nuclei v3.11.1 with the nuclei-templates v10.5.5 release built in) against the Service's in-cluster address,
   or against `https://<host>` (plain http only when the host's Ingress has no TLS and https gives no answer):
   - first a crawl with Katana (`ghcr.io/nudgebee/katana`, v1.9.0, MIT): same host only, links, JavaScript, robots.txt and sitemap.xml, depth 3, at most 500
     routes, no query strings, and nothing that looks like logout, delete, reset or payment. Each route is then
     requested once. A single-page app's own pages are read from the route table in its JavaScript (Angular,
     React Router, Vue), from replies the crawl already has, and listed - including pages no link shows a
     signed-out visitor, such as an admin page. Headers, cookies and CORS are checked on up to 50 pages; each folder is checked for a directory
     listing; up to 60 files for `.bak`, `~`, `.old`, `.orig` and `.swp` copies; and one made-up path under each API
     prefix for a stack trace;
   - signed out, with GET and HEAD requests only. Templates that send any other method, or that send to another
     host, are left out before the scan;
   - both images pinned by digest, no interactsh callbacks, redirects followed on the same host only, and the app's OpenAPI or Swagger spec read
     for its routes but never its servers;
   - with **Fuzz query parameters** on (off by default), after the scan: the query parameters of up to 20 URLs -
     crawled, or API calls with a query found in the app's JavaScript, less sign-in, password, token and send
     routes - one at a time, with a quote added (a database error in the reply means SQL injection) and with a made-up
     tag added (the tag echoed unencoded in an HTML page means cross-site scripting). GET only, same host and path,
     same rate, at most 4 minutes. A GET that saves what it is sent keeps the quote or the tag;
   - no Kubernetes token in the pod, 600Mi to 1Gi of memory, at most 15 minutes (18 with fuzzing), and the Job
     removes itself 26 hours after it ends;
   - its log keeps no request, response, query string or value the app answered.

An app it can't reach, or a scan that crashes, is listed as not checked, never as clean. A finding closes once a
later scan no longer finds it.

What it does not check: anything behind sign-in, logic flaws, injection other than the query fuzzing above (blind
SQL injection, form fields, headers), DOM-only cross-site scripting, routes an app adds at run time or by file name
(Next.js), server-side request forgery, or anything that needs a request other than GET or HEAD.

## Before installing
- **Non-production accounts only.** The install refuses an account whose changes don't run without asking.
- **The agent must let scripts make cluster changes**: `runner.scriptPods.allowWrite: true` and
  `runner.nudgebee.relay_signing_public_key` in the agent's Helm values, agent 0.1.33 or later. Starting a scan
  creates a Job with the agent's script write account. Without it `start_scan` fails saying so.
- **The cluster must be able to pull** `ghcr.io/nudgebee/nuclei` and `ghcr.io/nudgebee/katana`. The scan
  downloads nothing else. The checks change only when a new version of this task agent moves to newer images.
- List the apps in **Apps to scan**, as `namespace/service` or a host. System namespaces, the agent's own
  namespace and the Kubernetes API Service are refused, and so is an ExternalName Service or one with no selector.
- **A host is scanned only if the cluster shows it is yours**: it must be a host in an Ingress's `rules` or `tls`,
  or a LoadBalancer Service's address, outside system namespaces and the agent's own. Each start reads them again.
  Wildcard hosts and any other URL are refused. A host scan goes out through the cluster's internet access and
  in through your load balancer, so its requests reach any WAF or CDN in front of it.
- Choose who can see its findings and tickets: **they describe holes that are still open**.

## Automations
| Automation | What it does | Tier |
| --- | --- | --- |
| `start_scan` | Checks one Service or host and starts its scan Job | change (creates a Job) |
| `collect_scans` | Reads the scan Jobs' state and results | read |
| `open_ticket` | Opens a ticket for one finding | read (writes to the tracker only) |
