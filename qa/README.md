# Test Atlas Caliper onboarding and the writeup offline

Run this command from the repository root to rebuild the preview and check the interactive sample, static reports and writeup in six browser and viewport combinations per flow. The customer tests use the repository's Python environment or `ATLAS_PYTHON` with the [review dependencies](../deploy/README.md).

```sh
npm --prefix ./qa test
```

On a new machine, install Node.js 20 or later and run the following once. The first two downloads need network access. When PowerShell blocks npm scripts, use `npm.cmd` in place of `npm`.

```sh
npm --prefix ./qa ci --ignore-scripts
npm --prefix ./qa run browsers
```

Open `local-runs/writeup-qa/index.html` for a standalone review copy. The same ignored directory holds full-page PNG screenshots for Chromium, Firefox and WebKit at 360 × 800 and 1440 × 960. Each run replaces these files.

The customer tests run the one-command demo, follow both local report links, compare revisions and test that prior reports cannot be replaced. They also exercise the review CLI with valid, mismatched and empty data. Each browser checks the reports for review status, human sign-off, correct values, no network requests and layout at both widths. The sample evidence and screenshots are under `local-runs/customer-qa/`.

The preview renders `research/writeup.md` with Marked and embeds the cover and architecture PNGs. The browser contexts load the saved HTML with scripts and networking disabled. The checks cover horizontal overflow, image loading, source anchors and HTTPS destinations, the development SHA format and a conservative word count including Markdown syntax. They also require the one measured zero-score pilot and both unmeasured model rows to remain distinct. When new results arrive, review the underlying measurements before updating the expected rows in `writeup.test.mjs`.

The interactive tests start and stop a temporary loopback server. They exercise real verifier responses, both presets, a custom quantity, evidence, JSON export and invalid input. JavaScript is enabled in this flow. Requests outside the test server and WebSockets are blocked. Screenshots are stored in a new `local-runs/customer-qa/interactive-*` folder.

These checks cannot verify remote URL availability, Git commit existence, Kaggle's own layout or the agent's engineering score. They need no credentials, pre-existing server or model calls.
