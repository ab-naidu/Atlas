# Test Atlas Caliper onboarding and the writeup offline

For an optional **real local model** comparison and Chromium check see [Local Gemma integration](local-gemma.md). Those commands use the installed model and built-in pipe schedule. They are separate from the default offline regression suite.

The workspace test also selects roles in **Roles**, checks 54 cm against 540 cm, switches between the workspace and PLE diagrams and confirms the selected job ID when moving between original and corrected records. Synthetic screenshots are saved to `local-runs/customer-qa/agent-map-1440.png` and `agent-map-360.png`. Use `python -m pytest -q tests/test_pack_agent_map.py` for portable HTML packaging tests.

The [workspace test](workspace.test.mjs) starts `Atlas.py --no-browser` in an isolated history directory with assistance disabled. Run `node --test qa/workspace.test.mjs` for this flow alone. Chromium, Firefox and WebKit check desktop and mobile layouts, pipe findings, live job results, six roles, hashes, ZIP contents, a corrected copy and its parent review, a custom CSV, history and benchmark controls. Nonlocal browser requests and WebSockets are blocked. Chromium saves synthetic previews to `local-runs/customer-qa/workspace-1440.png` and `workspace-360.png`. The legacy calculator test now opens the workspace's `sample` route. Install the root Python requirements for both tests.

An additional Chromium test starts a temporary loopback gateway with synthetic replies and usage counts. It verifies that model requests require consent, the six notes appear in the review, the reviewer omits prior notes and the cost agrees with the fixture rates. No real credentials are used.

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

The interactive tests share a local server launcher and network checks in `local-workspace.mjs`. Each server uses temporary history. Only the consent test enables model requests through a local fixture.

The customer tests run the one-command demo, follow both local report links, compare revisions and test that prior reports cannot be replaced. They first confirm that a `review` without approval is refused before output creation, then exercise valid, mismatched and empty synthetic data through explicit `--local-demo`. Each browser checks the unapproved demo label, review status, human sign-off, correct values, no network requests and layout at both widths. The sample evidence and screenshots are under `local-runs/customer-qa/`.

The preview renders `research/writeup.md` with Marked and embeds the cover, memo diagnostic and architecture PNGs. The browser contexts load the saved HTML with scripts and networking disabled. The checks cover horizontal overflow, image loading, source anchors and HTTPS destinations, the development SHA format and a conservative word count including Markdown syntax. They keep the seven cooling trials separate from the fire memo. The tests compare the memo score, bytes, judge and file-type findings with the committed diagnostic. When new results arrive, review the underlying measurements before updating the expected rows in `writeup.test.mjs`.

The interactive tests start and stop a temporary loopback server. They exercise real verifier responses, both presets, a custom quantity, evidence, JSON export and invalid input. JavaScript is enabled in this flow. Requests outside the test server and WebSockets are blocked. Screenshots are stored in a new `local-runs/customer-qa/interactive-*` folder.

These checks cannot verify remote URL availability, Git commit existence, Kaggle's own layout or the agent's engineering score. They need no credentials, pre-existing server or model calls.
