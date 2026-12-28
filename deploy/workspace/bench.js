// Keep prepared plans, historical diagnostics and completed studies separate.
function el(tag, cls, value) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (value != null) node.textContent = String(value);
  return node;
}

function svg(tag, attrs, value) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, v] of Object.entries(attrs)) node.setAttribute(key, String(v));
  if (value != null) node.textContent = String(value);
  return node;
}

const rev = hash => hash ? hash.slice(0, 7) : "unavailable";
const digits = value => value == null ? "—" : value.toLocaleString("en-US", {maximumFractionDigits: 6});
const dollars = value => value == null ? "—" : "$" + value.toFixed(4);
const model = row => row.model.split("/").pop();
const score = row => row.score == null ? "Unmeasured" : digits(row.score);
const state = row => ({ok: "OK", harness_error: "Harness error", other: "Unconfirmed"})[row.status];

function button(text, name, action) {
  const b = el("button", "bench-button", text);
  b.type = "button";
  b.setAttribute("aria-label", name);
  b.addEventListener("click", action);
  return b;
}

function panel(title, note) {
  const node = el("section", "bench-panel");
  node.append(el("h2", "", title), el("p", "bench-note", note));
  return node;
}

function table(title, labels, records) {
  const t = el("table", "bench-table");
  t.append(el("caption", "bench-sr", title));
  const head = t.createTHead().insertRow();
  for (const label of labels) {
    const th = el("th", "", label);
    th.scope = "col";
    head.append(th);
  }
  const body = t.createTBody();
  for (const record of records) {
    const tr = body.insertRow();
    record.forEach((value, i) => {
      const td = tr.insertCell();
      td.dataset.label = labels[i];
      if (value instanceof Node) td.append(value);
      else td.textContent = String(value);
    });
  }
  const scroll = el("div", "bench-gridbox");
  scroll.append(t);
  return scroll;
}

function summary(data) {
  const {coverage, matrix, pilots} = data;
  const total = pilots.length && pilots.every(p => p.estimated_usd != null)
    ? "$" + pilots.reduce((sum, p) => sum + p.estimated_usd, 0).toFixed(2) : "—";
  const strip = el("dl", "bench-totals");
  for (const [label, amount, hint] of [
    ["Pilot task coverage", coverage.distinct_tasks + " / " + data.task_count, "Distinct development tasks"],
    ["Measured pilots", coverage.measured + " / " + coverage.attempted, "Historical attempts"],
    ["Estimated pilot cost", total, "Model usage in USD"],
    ["Kit validation", matrix.prepared ? matrix.validated + " / " + matrix.prepared : "—", "Prepared conditions"],
  ]) {
    const box = el("div");
    box.append(el("dt", "", label), el("dd", "", amount), el("dd", "bench-hint", hint));
    strip.append(box);
  }
  return strip;
}

function plot(pilots, select) {
  const graph = svg("svg", {viewBox:"0 0 640 248", class:"bench-plot", role:"group",
    "aria-label":"Measured cooling task score by actual model requests. Select a point for run details."});
  const max = Math.max(10, Math.ceil(Math.max(...pilots.map(p => p.calls)) / 10) * 10);
  const x = value => 64 + 542 * value / max;
  const y = value => 202 - value * 178;
  for (const tick of [0, .25, .5, .75, 1]) {
    graph.append(svg("line", {x1:64, x2:606, y1:y(tick), y2:y(tick), class:"bench-guide"}),
                 svg("text", {x:50, y:y(tick)+5, "text-anchor":"end"}, tick));
  }
  for (let n = 0; n <= 5; n++) {
    const tick = n * max / 5;
    graph.append(svg("text", {x:x(tick), y:237, "text-anchor":"middle"}, tick));
  }
  const points = pilots.map((p, i) => {
    if (p.score == null) return null;
    const label = "Run " + (i+1) + ", " + model(p) + ", " + p.calls + " calls, score " + score(p) + ", " + state(p);
    const point = svg("g", {class:"bench-point" + (p.status === "ok" ? "" : " bench-warning"),
      transform:"translate(" + x(p.calls) + " " + y(p.score) + ")", tabindex:0, role:"button", "aria-label":label});
    point.append(svg("title", {}, label), svg("circle", {r:15, class:"bench-hit"}),
                 p.status === "ok" ? svg("circle", {r:7}) : svg("path", {d:"M0 -10L10 0L0 10L-10 0Z"}));
    point.addEventListener("click", () => select(i));
    point.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        select(i);
      }
    });
    graph.append(point);
    return point;
  });
  const label = svg("text", {class:"bench-value"});
  graph.append(label);
  function mark(i) {
    points.forEach((point, index) => point?.setAttribute("aria-pressed", String(index === i)));
    const p = pilots[i];
    label.textContent = p.score == null ? "" : score(p);
    label.setAttribute("x", Math.max(140, Math.min(534, x(p.calls))));
    label.setAttribute("y", y(p.score) + (p.score > .8 ? 43 : -27));
    label.classList.toggle("bench-warning", p.status !== "ok");
  }
  return {graph, mark};
}

function history(pilots) {
  const node = panel("Cooling pilot results",
    "Each point is one measured run of the same heat rejection and life-cycle cost task.");
  if (!pilots.length) {
    node.lastElementChild.textContent = "No readable historical pilot records are available here.";
    return node;
  }
  const split = el("div", "bench-split");
  const chart = el("div", "bench-chart");
  const legend = el("div", "bench-legend");
  legend.append(el("strong", "", "Score"), el("span", "bench-ok", "OK"),
                el("span", "bench-warning", "Harness error"));
  const card = el("div", "bench-detail");
  const nav = el("div", "bench-nav");
  const heading = el("strong");
  const details = el("div", "bench-live");
  details.setAttribute("aria-live", "polite");
  let chosen = pilots.length - 1;
  const {graph, mark} = plot(pilots, select);
  const picks = pilots.map((p, i) => button("Run " + (i+1), "View details for pilot " + (i+1), () => select(i)));
  function select(index) {
    chosen = (index + pilots.length) % pilots.length;
    const p = pilots[chosen];
    heading.textContent = "Run " + (chosen+1) + " of " + pilots.length;
    mark(chosen);
    picks.forEach((b, i) => b.setAttribute("aria-pressed", String(chosen === i)));
    const list = el("dl", "bench-info");
    for (const [label, value] of [
      ["Score", score(p)], ["Usage reported", p.usage_calls + " of " + p.calls + " calls"],
      ["Source / condition", rev(p.source_commit) + " / " + rev(p.condition_commit)],
      ["Dataset", p.revision ? rev(p.revision) + " · " + p.revision_source : "Unavailable"],
    ]) list.append(el("dt", "", label), el("dd", "", value));
    details.replaceChildren(el("h3", "", model(p)), list,
      el("p", p.error ? "bench-caution" : "bench-good", p.error || (p.stop === "budget" ? "OK · Call budget reached" : state(p))));
  }
  nav.append(heading);
  if (pilots.length > 1) nav.append(button("‹", "Previous pilot", () => select(chosen-1)),
                                   button("›", "Next pilot", () => select(chosen+1)));
  card.append(nav, details);
  chart.append(legend, graph, el("p", "bench-axis", "Actual model calls"));
  split.append(chart, card);
  node.append(split, el("p", "bench-note", "Models and revisions vary. These runs cannot establish how scores scale with compute. A score recorded after a harness error is diagnostic only."));
  node.append(table("Historical pilot measurements", ["Pilot", "Model", "Source", "Score", "Calls", "Time", "Est. USD", "Ending"],
    pilots.map((p,i) => [picks[i], model(p), rev(p.source_commit), score(p), digits(p.calls), digits(p.seconds) + " s",
      dollars(p.estimated_usd), el("span", p.status === "ok" ? "bench-ok" : "bench-warning", state(p))])));
  select(chosen);
  return node;
}

function calibration(data) {
  const node = panel("Local Gemma 3 4B · One cooling task",
    "One attempt per variant with an " + data.cap + "-call cap. Automated grading used a WSL compatibility setting. " +
    "These measurements are separate from the two-model study and the historical pilots.");
  node.append(el("p", "bench-meta", "Source " + rev(data.source_commit) + " · Kit " + rev(data.kit_commit) +
    " · Dataset " + rev(data.revision)));
  node.append(table("Local Gemma cooling comparison",
    ["Variant", "Score", "Calls", "Tokens", "Time", "Format errors", "Ending"],
    data.rows.map(r => [r.variant, score(r), r.calls, digits(r.tokens), digits(r.seconds) + " s",
      r.format_errors, r.stop.replaceAll("_", " ")])));
  if (data.rows.every(r => r.stop === "invalid_turns")) {
    node.append(el("p", "bench-note", "Both runs stopped after three consecutive invalid actions. " +
      "This pair cannot show whether review improves a completed deliverable."));
  }
  return node;
}

function authoring(data) {
  const node = panel("Did the agent write and run code?",
    "Four later Gemma 3 4B runs on the same cooling task. Each used an eight-call limit, text only and " +
    "a maximum of 1,200 tokens per reply. Each used automated grading under WSL.");
  node.append(el("p", "bench-meta", "Kit " + rev(data.kit_commit) + " · Dataset " + rev(data.revision)));
  const labels = {recovery: "Structured recovery", modules: "Python modules", guided: "Syntax guidance",
    grouped: "Grouped lines"};
  node.append(table("Local ZIP authoring comparison",
    ["Protocol", "Source", "Calls", "Tokens", "Format errors", "Writes", "Scripts¹", "Checks²", "Score"],
    data.rows.map(r => [labels[r.variant],
      rev(r.source_commit), r.calls, digits(r.tokens), r.format_errors, r.writes,
      !r.attempts ? "—" : r.exits + " of " + r.attempts,
      r.preflights ? r.passes + " of " + r.preflights : "—", score(r)])));
  const newer = data.rows[3];
  node.append(el("p", "bench-note", "¹ The script column counts processes that returned exit code 0. " +
    "Write requests include temporary scripts. ² The checks column counts preflight passes out of attempts."));
  node.append(el("p", "bench-note", "With grouped lines, " + newer.truncated +
    " replies reached the length limit. The script stopped at a missing pandas import. " +
    "No file passed the final checks."));
  return node;
}

function preparation(matrix, offline) {
  const note = matrix.status === "invalid" ? "The preparation record failed validation."
    : "No prepared study record is available in this workspace.";
  const node = panel("Prepared study", matrix.status === "prepared"
    ? matrix.executed + " of " + matrix.planned_attempts + " planned attempts executed. Kit validation checks the configuration only."
    : note);
  if (matrix.status === "prepared") {
    node.append(el("p", "bench-meta", "Source " + rev(matrix.source_commit) + "  ·  Kit " + rev(matrix.kit_commit) +
      "  ·  Up to " + digits(matrix.max_calls) + " model calls before grading"));
    node.append(table("Prepared evaluation conditions", ["Condition", "Model", "Variant", "Call cap", "Tasks", "Manifest", "Kit validation"],
      matrix.conditions.map(c => [c.condition, model(c), c.variant, c.cap, c.tasks, rev(c.manifest_commit),
        el("span", c.kit_validate === "pass" ? "bench-ok" : "bench-warning", c.kit_validate === "pass" ? "Passed" : "Failed")])));
    if (matrix.grading) {
      const g = matrix.grading;
      node.append(el("p", "bench-note", "Each condition includes " + g.checks + " automatically graded tasks, " +
        g.rubric + " rubric tasks and " + g["checks-judge"] + " tasks combining checks with a judge. " +
        (g.rubric + g["checks-judge"]) * matrix.prepared + " planned attempts require a judge."));
    }
  }
  if (offline?.zip_paths) {
    const paths = offline.zip_paths;
    const count = Object.values(offline.holds).reduce((total, n) => total + n, 0);
    const aside = el("div", "bench-aside");
    aside.append(el("strong", "", "Offline ZIP checks · " + rev(offline.source_commit)),
      el("p", "", "Atlas read " + offline.tasks + " briefs. It registered " + paths.matched + " of " +
        paths.declared + " listed ZIP paths across " + offline.with_declared_zip + " tasks. " +
        paths.all_declared_matched_tasks + " tasks matched every listed path and " + paths.partial_match_tasks +
        " matched only some. The list describes what the evaluator collects."),
      el("p", "", "Atlas blocked all " + count + " invalid synthetic ZIP cases. " +
        "Each path was tested with a missing file, zero bytes, a corrupt ZIP and a ZIP with no entries. " +
        "No model calls or grading."));
    if (offline.positive) {
      const {accepted, accepted_with_other_holds: other} = offline.positive;
      aside.append(el("p", "", accepted + " valid test ZIPs passed the structural checks. " +
        "Separate checks kept " + other + " on hold. A readable ZIP alone cannot establish engineering accuracy."));
    }
    node.append(aside);
  } else if (offline) {
    const aside = el("div", "bench-aside");
    aside.append(el("strong", "", "Offline coverage · " + rev(offline.source_commit)),
      el("p", "", "Across " + offline.tasks + " briefs, " + offline.exact_match + " of " + offline.with_declared_zip +
        " declared ZIP destinations matched. Workbook layouts detected: " + offline.layout_count +
        ". Energy rules detected: " + offline.energy_rules + ". No model calls or grading."));
    node.append(aside);
  }
  return node;
}

function exportsPanel(reports) {
  const note = {
    unconfigured:"To display a completed study, set ATLAS_STUDY_REPORTS to its local report directory before starting the workspace.",
    invalid:"The report files are incomplete or inconsistent. Recreate the export with research/study.py.",
    unavailable:"The configured study directory or its CSV files could not be read.",
    loaded:"Per-task means from the configured study. Subsets are labeled as pilots.",
  };
  const node = panel("Study exports", note[reports.status]);
  if (reports.status === "loaded") {
    node.append(table("Reported study results", ["Scope", "Condition", "Model", "Source", "Tasks", "Score", "Calls", "Seconds", "Tokens"],
      reports.conditions.map(c => [c.status === "pilot" ? "Pilot" : "Full", c.condition, model(c), rev(c.source_commit),
        c.n, score(c), digits(c.calls), digits(c.seconds), digits(c.tokens)])));
  }
  return node;
}

export function showBench(root, data) {
  const area = el("div", "bench");
  area.append(summary(data));
  if (data.calibration) area.append(calibration(data.calibration));
  if (data.authoring) area.append(authoring(data.authoring));
  area.append(history(data.pilots), preparation(data.matrix, data.coverage.offline),
              exportsPanel(data.reports), el("p", "bench-note", "Workspace revision " + rev(data.commit) +
                " · Each run lists the source revision it evaluated."));
  root.replaceChildren(area);
}
