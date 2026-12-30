# Uptime Monitor

Monitors configured HTTP/HTTPS URLs, TCP ports, and DNS records every 5 minutes — like UptimeRobot or Uptime Kuma — and keeps a live uptime and response-time dashboard, sends state-change alerts when endpoints fail or recover, and optionally triggers Nudgebee AI investigation on outages.

## What it checks

1. **HTTP/HTTPS availability (`network.http_check`)**: GET or HEAD probe with configurable timeout, expected status codes/ranges (default `200-299`), optional response-body keyword matching, redirect control, and optional TLS skip-verify for self-signed endpoints.
2. **TCP port reachability (`network.tcp`)**: `tcp://host:port` checks for databases, caches, gRPC endpoints, or internal services (IPv4, hostname, or `[ipv6]:port`).
3. **DNS resolution (`network.dns`)**: `dns://domain` checks for `A`, `AAAA`, `CNAME`, `MX`, `TXT`, or `NS` records, with optional expected-value substring matching.
4. **Confirmation retry**: Supports 1 to 3 configurable probe attempts per sweep (`retries`, default `2`), waiting 3 seconds between retries before declaring `DOWN` to avoid transient network blips.
5. **Failure layer diagnostics (`network.dns`, `network.tcp`)**: On confirmed failures, checks DNS resolution and TCP port connectivity so findings tell you whether DNS, TCP, TLS, HTTP status, or keyword matching failed.
6. **TLS/SSL expiry (`network.ssl`)**: Checks certificate validity and days remaining for every `https://` endpoint (warning at `ssl_expiry_warning_days`, critical at `<= 3` days or expired).
7. **Latency threshold**: Flags reachable HTTP/HTTPS endpoints exceeding `latency_warning_ms` (or a per-URL `latency_ms` override) as `degraded`. A slow answer is probed once more after 3 seconds, and only a second slow or failed answer counts (not when `retries` is `1`). On a sweep where nothing else changed, the slow reading still shows in the response time chart. The evidence splits the slow answer into DNS, connect, TLS and first byte time, when the server measures them.

## Endpoint configuration format

Multiline textarea (one endpoint per line, or comma-separated) in the `urls` setting. Blank lines and `#` comments (full-line `# ...` or inline `  # ...`) are ignored:

```text
# Production web & API
api=https://api.acme.com/health|200|ok
collector=https://collector.acme.com/health|200+404|method=HEAD|timeout=5|latency_ms=500
internal=https://internal.acme.local/ready|insecure=true|follow_redirects=false

# Infrastructure TCP ports & DNS
postgres=tcp://db.internal:5432|timeout=5
acme-mx=dns://acme.com|MX
acme-spf=dns://acme.com|record=TXT|expect=v=spf1
```

Supported per-endpoint `|key=value` options (can be combined in any order, or used alongside positional `|expected_status|keyword`):
- `method=GET|HEAD` (HTTP/HTTPS, default `GET`; `HEAD` cannot be combined with `keyword`)
- `timeout=1..30` (seconds, overrides `timeout_seconds`)
- `insecure=true|false` (HTTP/HTTPS, skips TLS cert verification on the HTTP probe)
- `follow_redirects=true|false` (HTTP/HTTPS, default `true`)
- `latency_ms=<number>` (HTTP/HTTPS, overrides `latency_warning_ms`; `0` disables)
- `status=<codes>` (HTTP/HTTPS, e.g. `status=200+204` or `status=200-299`)
- `keyword=<text>` (HTTP/HTTPS response body substring)
- `record=A|AAAA|CNAME|MX|TXT|NS` (DNS, default `A`)
- `expect=<text>` (DNS expected record substring)

## Notifications & Investigation

- **Notifications (`report_channel`)**: Uses Nudgebee's built-in change digest so alerts are sent automatically whenever an outage/degradation opens (`NEW`), escalates (`WORSE`), or recovers (`CLEARED`) — without spamming on repeated checks.
- **AI Investigation (`trigger_investigation`)**: When `true`, opens a `FIRING` Nudgebee Event (`trigger_ai_analysis: true`) on `UP -> DOWN` transitions with full diagnostic evidence and automatically sends `RESOLVED` on `DOWN -> UP`.

## Dashboard

Installs the **Uptime monitor** dashboard showing:
- Overall 30-day uptime %, endpoints currently down, average response time (ms), and outage count
- Daily **Endpoint status** snapshots (status, HTTP code, latency, today/7d/30d uptime %, SSL days remaining, and `/investigate?id=<event_id>` link)
- **Active outages and alerts** table
- Daily uptime %, response time (ms), failed checks/day, outages/day, and SSL certificate days remaining charts

## Limits

- Checks run on a 5-minute schedule (`2-59/5 * * * *`), up to 30 targets per install.
- **Precheck (zero-token steady state)**: Scheduled sweeps run `check_urls` in plain code first. When no endpoint transitions (`UP <-> DOWN`, latency warning, or SSL expiry alert), the dashboard, rolling uptime, and metrics update directly with zero LLM tokens; the AI agent is only invoked when something changes (or on manual runs with a note).
- Outbound HTTP/TCP/SSL probes obey `runbook-server`'s SSRF policy (`safehttp`): private/loopback IPs are blocked unless explicitly permitted via `runbook_server_task_allowed_cidrs`.
