# ADR-005: Siweb shared rate-limit budget and schedule

- Status: proposed
- Date: 2026-11-04

## Context and problem statement

The ERP allows 1,000 requests/hour per company token, shared with another application. Exhausting it breaks both.

## Decision outcome

MMI uses at most ~500 requests/hour (to be agreed with the other application), enforced by a token bucket in the connector. Heavy jobs run in a night window; historical backfill is spread over several nights; `date_to` is frozen per run. Quota denials back off and raise an alert.

### Consequences

- Good: predictable usage, no impact on the other application.
- Bad: initial backfill takes several nights; the split is an assumption until verified (Gate 0, V6).

## Amendment (2026-12-22, feature 022)

A single nightly run that stops when its 500 tokens are spent gives little more than 500 requests a night, which is too few for the first load. The token bucket also starts full and refills, so a run could exceed 500 in its first hour, and a retried job started with a full bucket again.

- **Schedule**: the connector runs every hour, `0 23,0-4 * * *` UTC. The Madrid night-window check (01:00–06:00) makes runs outside it exit without a request, which leaves five useful runs in both summer and winter time.
- **Allowance**: a sliding 60-minute window stored in `rate_budget_log` (one row per minute), shared by every run, retry and manual start. Never more than 500 requests in any 60 minutes.
- **Waiting**: a run waits at most 15 minutes for allowance, then saves its position and exits.
- **Skipping**: a kind already committed in the current night window is skipped, so later runs spend their allowance on unfinished work.
- **Turns**: stock detail and supplier lists take turns, one complete cycle each, so neither uses the whole allowance night after night.
- **Capacity**: up to 2,500 requests a night and 17,500 a week. Detail and supplier data stay within 7 days while `variants + products + variant list pages + product list pages + 7 × nightly pages` is below 17,500; the pre-connection check reports the totals.
- **Writes**: the 500 share covers reads and writes. The cost writer has no hourly limit of its own and is switched off. Before it is switched on, it must enforce 50 requests per hour and the connector's `MMI_SIWEB_REQUESTS_PER_HOUR` goes down to 450. Two fixed limits avoid a table shared between services.
