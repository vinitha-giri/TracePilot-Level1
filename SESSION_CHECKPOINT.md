# TracePilot Level 1 checkpoint · 24 December 2026

The working branch is `Gopal1909/TracePilot-Level1:tracepilot-unified`. Preserve the source revisions `vinitha-giri/TracePilot-Level1@b6987d8` and `Gopal1909/Tracepilot@da163f0`. Publish only to the fork branch. No merge, pull request, billing or external AI calls are authorized.

## Completed

- Integrated the live shipment platform, fresh investigations, recorded gallery, external telemetry, generic JSON and interactive reports. Fixed Windows handling of rejected HTTP requests.
- Both original suites passed against the integration, 225/225 and 206/206. A clean export passed 363 distinct tests. Chrome walkthroughs, mobile layouts, offline exports, separate benchmarks and security checks are documented in [Verification](docs/Verification.md).
- Prepared the [README](README.md), [usage declaration](docs/Usage.md), screenshots, visually checked [four-page design](docs/TracePilot-Design.pdf) and [six-slide presentation](docs/TracePilot-Presentation.pdf).
- Run locally with `py -3.13 -B service.py` and open [the console](http://127.0.0.1:8766/). The default demonstration is offline.

## Handoff

1. Verify the published revision with `git rev-parse HEAD` and `git ls-remote origin refs/heads/tracepilot-unified`. Use the matching SHA for the submission and ZIP. Local QA logs and scratch work are outside this checkout on D:.
2. The team must confirm historical AI/tool metadata, authorship, build window, eligibility and final run details. See [Usage](docs/Usage.md). Production data, hidden tests and live model performance remain unverified.
3. Submit the fork branch and presentation links through the organizer’s form before the team’s deadline of 24 December 2026, 11:59 PM IST. No submission has been made on the team’s behalf.
