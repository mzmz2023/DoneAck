# DoneAck development guide

Read README.md and docs/architecture.md before editing. This repository is a development preview. Keep changes scoped to the requested task. Use Chinese for user-facing copy and concise English for code identifiers.

## Boundaries

- doneack/cli.py handles commands and builds a standalone HTML file. run.py, Start.cmd and python -m doneack are entry points.
- doneack/core.py owns Git reads, snapshots and local execution records. Never stage, reset, clean or check out the reviewed repository. Only explicit init may write the plan there. Explicit test and check run user-selected code.
- doneack/acceptance.py validates plans, scope, evidence and receipts. Keep plans declarative. Missing, failed or stale evidence must never produce approval.
- doneack/report.* implements code review. board.js handles acceptance and exports. client.css belongs to the recipient page. Only allowlisted fields may cross into customer exports. Never expose code, paths, private notes or raw command output there.
- Keep runtime dependencies in the Python standard library and native browser APIs. No network, telemetry, billing, cloud storage or automatic model requests in the product.
- Use temporary repositories and synthetic data in tests. Keep private projects, screenshots, credentials, local reports and user receipts out of commits. Do not add a license or publish releases without explicit authorization.

## Verify from the repository root

~~~sh
python -m unittest discover -s tests -v
python examples/make_demo.py
node tests/report_logic.cjs
~~~

The fixture intentionally runs one failing coupon test. The generator itself must exit zero. Regenerate and commit examples/DoneAck-Demo.html whenever its inputs change. Keep the generator deterministic. Never edit generated HTML directly.

For UI or export changes also run the real browser test in a development environment with Playwright and Chromium installed.

~~~sh
python -m pip install playwright
python -m playwright install chromium
python tests/browser_smoke.py
~~~

Report the changed behavior, exact tests run, known limitations and any unverified platforms. Avoid unrelated refactors. Use the next open task in docs/roadmap.md only when the user requests it.
