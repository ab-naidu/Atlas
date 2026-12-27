# Test Atlas Caliper onboarding and the writeup offline

Run this command from the repository root to rebuild the preview and check all six browser and viewport combinations for both flows. The customer tests use the repository's Python environment or `ATLAS_PYTHON` with the [review dependencies](../deploy/README.md).

```sh
npm --prefix ./qa test
```

On a new machine, install Node.js 20 or later and run the following once. The first two downloads need network access. When PowerShell blocks npm scripts, use `npm.cmd` in place of `npm`.

```sh
npm --prefix ./qa ci --ignore-scripts
npm --prefix ./qa run browsers
```

Open `local-runs/writeup-qa/index.html` for a standalone review copy. The same ignored directory holds full-page PNG screenshots for Chromium, Firefox and WebKit at 360 × 800 and 1440 × 960. Each run replaces these files.

The customer tests initialize the sample, run the actual review CLI with valid, mismatched and empty data, and test that prior reports cannot be replaced. Each browser checks all three generated reports for review status, human sign-off, correct values, no network requests and layout at both widths. The sample evidence and screenshots are under `local-runs/customer-qa/`.

The preview renders `research/writeup.md` with Marked and embeds the cover and architecture PNGs. The browser contexts load the saved HTML with scripts and networking disabled. The checks cover horizontal overflow, image loading, source anchors and HTTPS destinations, the development SHA format and a conservative word count including Markdown syntax. They also require the one measured zero-score pilot and both unmeasured model rows to remain distinct. When new results arrive, review the underlying measurements before updating the expected rows in `writeup.test.mjs`.

This is a local rendering check. It cannot verify remote URL availability, Git commit existence, Kaggle's own layout or the agent's engineering score. It requires no credentials, running server or model calls.
