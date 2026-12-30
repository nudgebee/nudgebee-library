---
name: uptime-checks
description: Rules for evaluating URL probe results, using deterministic rolling today/7d/30d uptime and compact plan state from check_urls, emitting status/outage/latency/SSL findings and metrics, and opening or resolving outage events when trigger_investigation is enabled.
---
Follow these rules after running `check_urls` on a sweep or manual run. When `<precheck_result automation="check_urls">` is already present in the run message, use its `results`, `invalid`, `plan`, and `needs_ai_reasons` directly — do not re-run `check_urls`, and preserve all fields of `plan` (including `latency_warn` and `ssl_sev` on `plan.endpoints`) in your returned `plan`.

## 1. Empty or invalid URLs
- If `urls` is empty or whitespace-only, stop immediately without calling `check_urls` and answer with `verdict: "none"`, empty `checked`/`skipped`/`findings`/`metrics`, and explain in `summary` that no URLs are configured.
- If `check_urls` returns entries in `invalid` alongside valid `results`, keep processing the valid `results`, record each invalid entry in `skipped` (`{"target": <raw>, "check": "availability", "reason": <reason>}`) and in `evidence` (do not invent a target for an unparseable URL). If `results` is empty and `invalid` is non-empty, answer with `verdict: "none"` and explain the invalid entries in `summary`.

## 2. State Classification per Endpoint
For each endpoint in `check_urls.results`:
- **DOWN**: `ok` is `false`.
  - Severity: `critical` on check `availability`.
  - Title: `DOWN · <failure_stage summary>` (e.g. `DOWN · HTTP 503`, `DOWN · TCP connection refused`, `DOWN · DNS lookup failed`, `DOWN · DNS record mismatch`, `DOWN · request timeout`, `DOWN · keyword missing`).
  - Detail: markdown summary naming the target URL/endpoint, `probe_type`, `status_code` (for HTTP) or `dns_record_type` / `dns_answer` (for DNS) or `port` (for TCP), `latency_ms` (for HTTP), `attempts`, `dns_ok`, `tcp_reachable`, and `error`.
  - Set `next: "ticket"` and a concise one-line `fix` on `availability` findings (e.g. `"Verify upstream service health, ingress/load balancer, and DNS/TCP reachability"`).
- **DEGRADED**: `ok` is `true`, and either:
  - For HTTP/HTTPS probes (`probe_type == "http"`): compute `effective_latency_warning_ms = result.latency_warning_ms !== null ? result.latency_warning_ms : settings.latency_warning_ms`. If `effective_latency_warning_ms > 0` and `latency_ms > effective_latency_warning_ms`, emit a `latency` finding (`severity: "warning"`, with a concise `fix` such as `"Investigate slow upstream response or backend bottlenecks"`), OR
  - HTTPS certificate check failed (`ssl_valid === false` or `ssl_error != ""`) or `ssl_days_remaining !== null` and `ssl_days_remaining <= ssl_expiry_warning_days` (`ssl_expiry` finding: severity `critical` if expired / `!ssl_valid` / `ssl_days_remaining <= 3`, else `warning`; set `next: "ticket"` and `fix: "Renew and deploy a valid TLS certificate before expiry"` on `ssl_expiry` findings).
- **UP**: `ok` is `true` and neither latency nor SSL thresholds are breached. When `slow_first_ms` is set, the first answer was slow and a second one, `latency_ms`, was normal: judge the endpoint by `latency_ms` only.

When a result has `slow_timing`, it splits the slow answer (`slow_timing.latency_ms`: the first one when `slow_first_ms` is set, else `latency_ms`) into `dns_ms`, `connect_ms`, `tls_ms` and `first_byte_ms`. Name all four in that endpoint's `evidence` claim, and in the `detail` of its `latency` finding if it has one, e.g. `"2055 ms (DNS 2 ms, connect 2003 ms, TLS 14 ms, first byte 35 ms)"`. Without `slow_timing`, do not mention a breakdown.

Every endpoint that was probed gets all applicable checks listed in `checked`:
- `availability`, `status` (always)
- `latency` (whenever `probe_type == "http"`, `ok` is `true`, and `effective_latency_warning_ms > 0`)
- `ssl_expiry` (whenever `ssl_valid !== null`, i.e., `https://` URLs; if an HTTPS endpoint was unreachable and `ssl_valid === null`, record `{"target": <target>, "check": "ssl_expiry", "reason": "TLS check could not complete while endpoint is unreachable"}` in `skipped` instead of `checked`)

Listing a check in `checked` with no finding clears any previous finding for `(target, check)` on the dashboard and triggers a `CLEARED` notification in `report_channel` when an endpoint recovers.

## 3. Rolling Uptime & Plan State
Pass `plan_json` (JSON string of `<bee_memory>`, or `"{}"` if empty/malformed) and `is_scheduled` (`true` for scheduled sweeps, `false` for manual runs) into `check_urls`. `check_urls` deterministically updates `plan` using compact daily tuples (`[up, total]`, max 30 UTC days per endpoint, no `recent` array):

```json
{
  "endpoints": {
    "api": {
      "url": "https://api.acme.com/health",
      "state": "UP",
      "last_status_code": 200,
      "last_latency_ms": 142,
      "consecutive_failures": 0,
      "history": {
        "2026-12-14": [288, 288],
        "2026-12-15": [45, 46]
      }
    }
  },
  "open_incidents": {
    "api": {
      "finding_id": "uptime_monitor:api:20261215T103000Z",
      "event_id": "evt_123",
      "started_at": "2026-12-15T10:30:00Z",
      "url": "https://api.acme.com/health"
    }
  }
}
```

Use `today_uptime_pct`, `uptime_7d_pct`, `uptime_30d_pct`, `all_uptime_30d_pct`, `consecutive_failures`, `transition`, `incident`, and `plan` directly from `check_urls` output without recalculating them.

## 4. Status Summary Finding (Live Dashboard Table)
For every probed endpoint, emit one `status` finding (`severity: "info"`) so the dashboard's **Endpoint status** table always reflects each day's latest state, latency, SSL days left, and today/7d/30d uptime:
- `target`: endpoint `target`
- `check`: `"status"`
- `severity`: `"info"`
- `title`:
  - For HTTP/HTTPS (`probe_type == "http"`): `"<UP|DEGRADED|DOWN> · HTTP <status_code> · <latency_ms> ms · 30d <uptime_30d_pct>%"` (use `HTTP err` if `status_code == 0`)
  - For TCP (`probe_type == "tcp"`): `"<UP|DOWN> · TCP :<port> · 30d <uptime_30d_pct>%"`
  - For DNS (`probe_type == "dns"`): `"<UP|DOWN> · DNS <dns_record_type> · 30d <uptime_30d_pct>%"`
- `value`: `uptime_30d_pct`
- `unit`: `"percent"`
- `detail`: concise markdown line(s) showing endpoint URL, today/7d/30d uptime %, response time & SSL expiry days (for HTTP/HTTPS), port reachability (for TCP), or resolved records (for DNS).
- `link`: if an incident event is open with `event_id`, include `/investigate?id=<event_id>` (or omit if none).

Note: Because `status` stays at `severity: "info"`, the platform's change digest does NOT alert on routine latency jitter or steady state — it alerts on `availability`, `latency`, and `ssl_expiry` transitions (`NEW`, `WORSE`, `CLEARED`).

## 5. Investigation Lifecycle (`report_outage`)
Use `transition` and `incident` returned by `check_urls` (`opened`, `ongoing`, `resolved`, `up`). Trigger Nudgebee Events only when `trigger_investigation` is `true` (and on scheduled runs, or manual runs that explicitly ask to trigger/test investigation). On environment-scoped installs where `report_outage` is omitted (`account_only: true`), skip calling `report_outage` and continue emitting `incidents_opened`, findings, metrics, and Slack change digests as normal:

1. **`transition == "opened"`** (`UP → DOWN`):
   - Emit `incidents_opened` metric = `1` for `target`.
   - If `trigger_investigation` is `true`:
     - Call `report_outage` with:
       - `status`: `"FIRING"`
       - `target`: `<target>`
       - `url`: `<url>`
       - `finding_id`: `incident.finding_id`
       - `fingerprint`: `"uptime_monitor:<target>"`
       - `priority`: `<investigation_priority>` (`HIGH` or `MEDIUM`, default `HIGH`)
       - `title`: `"URL health check failed: <target>"`
       - `description`: `"Endpoint <url> failed health check (<failure_stage>: <error>)"`
       - `evidence_markdown`: structured markdown with URL, HTTP status, latency, probe attempts, DNS resolution, TCP reachability, SSL status, and error message.
       - `trigger_ai_analysis`: `true`
     - Store the returned `event_id` into `plan.open_incidents[target].event_id` and set `link: "/investigate?id=<event_id>"` on the `availability` and `status` findings.
   - If `report_outage` fails, keep the incident in `plan.open_incidents` without `event_id` and note the failure in `evidence` (never fail the whole health check sweep).

2. **`transition == "ongoing"`** (still `DOWN`):
   - Do **not** call `report_outage` again (prevents duplicate alerts and duplicate AI investigations).
   - Emit `incidents_opened` metric = `0` for `target`.
   - Keep `link: "/investigate?id=<event_id>"` if `incident.event_id` is non-empty.

3. **`transition == "resolved"`** (`DOWN → UP`):
   - If `trigger_investigation` is `true`:
     - Call `report_outage` with:
       - `status`: `"RESOLVED"`
       - `target`: `<target>`
       - `url`: `<url>`
       - `finding_id`: `incident.finding_id` if present, or omit/empty string (resolves all open events matching `fingerprint`)
       - `fingerprint`: `"uptime_monitor:<target>"`
       - `priority`: `<investigation_priority>`
       - `title`: `"URL recovered: <target>"`
       - `description`: `"Endpoint <url> recovered (HTTP <status_code>, <latency_ms> ms) after outage since <incident.started_at>."`
       - `trigger_ai_analysis`: `false`
   - Emit `incidents_opened` metric = `0` for `target`.

4. **`transition == "up"`** (steady `UP`):
   - Emit `incidents_opened` metric = `0` for `target`.

## 6. Metrics Emitted per Run
For every probed endpoint (`target`):
- `check_up_pct`: `100` if `ok` else `0`
- `uptime_30d_pct`: `uptime_30d_pct` from `check_urls`
- `response_time_ms`: `slow_first_ms` when it is set, else `latency_ms`, ONLY for HTTP/HTTPS probes (`probe_type == "http"`) when `status_code > 0` (omit for TCP/DNS probes and transport failures so latency charts stay accurate)
- `checks_total`: `1`
- `checks_up`: `1` if `ok` else `0`
- `checks_down`: `0` if `ok` else `1`
- `incidents_opened`: `1` when `transition == "opened"` else `0`
- `ssl_days_remaining`: when `ssl_days_remaining !== null`

And for `target: "all"`:
- `uptime_30d_pct`: `all_uptime_30d_pct` from `check_urls`
- `endpoints_down`: `check_urls.down`

## 7. Overall Run Verdict
- `"none"`: `urls` was empty or no valid URLs could be probed.
- `"outage"`: one or more endpoints are `DOWN` (`ok == false`) or have an invalid/expired SSL certificate (`ssl_valid === false` or `ssl_days_remaining <= 3`).
- `"degraded"`: no endpoint is `DOWN`, and at least one has a `latency` or `ssl_expiry` warning.
- `"all_up"`: every configured endpoint is `UP` with no warnings.
