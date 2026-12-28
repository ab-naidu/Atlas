"""Offline starting page for the two synthetic Atlas Caliper review reports."""

from html import escape
import sys


_STYLE = """
* { box-sizing: border-box }
:root { --ink:#12343d; --muted:#486369; --line:#d1ddd8; --teal:#07685d }
body { margin:0; background:#f4f6f2; color:var(--ink); font:16px/1.5 system-ui,sans-serif }
main { width:min(100% - 40px,1000px); margin:auto; padding:26px 0 40px }
header,.brand,.top,.measure,.label,footer { display:flex; align-items:center }
header,.top { justify-content:space-between; flex-wrap:wrap; gap:12px }
header { padding-bottom:18px; border-bottom:1px solid #bdcdc8 }
.brand { gap:10px; font-size:21px; font-weight:750; letter-spacing:-.6px }
.logo { width:34px; height:34px; border-radius:9px; background:var(--teal); color:white }
.mode { color:var(--muted); font-size:14px; font-weight:600 }
h1,h2,p,dl,dd { margin:0 }
h1 { font:750 clamp(34px,5vw,54px)/1.1 system-ui,sans-serif; letter-spacing:-.045em; margin:30px 0 10px }
p { color:var(--muted) }
.intro { font-size:clamp(16px,2vw,18px) }
.measure { margin:24px 0; padding:24px 30px; gap:36px; color:#fff; background:#143e44;
           border-radius:15px; font-variant-numeric:tabular-nums }
.ruler { display:grid; grid-template-columns:repeat(4,1fr); flex:1; min-width:0;
         background:repeating-linear-gradient(90deg,#99d7cb 0 1px,transparent 1px 2.5%) left bottom/100% 6px no-repeat;
         border:solid #b2e8dc; border-width:0 1px 2px 0 }
.ruler span { text-align:center; font-size:clamp(13px,2vw,17px); padding:0 0 14px; border-left:1px solid #b2e8dc }
.total { color:#b2e8dc; font-size:14px }
.total b { display:block; color:white; font-size:27px; line-height:1.25; letter-spacing:-.6px }
.pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px }
article { --accent:var(--teal); --wash:#e2f4eb; display:flex; flex-direction:column;
          padding:24px; background:#fff; border:1px solid var(--line); border-radius:15px; overflow-wrap:anywhere }
article.hold { --accent:#9c370f; --wash:#ffede1 }
article.warning { --accent:#85450a; --wash:#fff1cd }
h2 { font-size:20px; letter-spacing:-.5px }
.label { gap:6px; border-radius:20px; padding:5px 10px; font-size:13px; font-weight:700;
         color:var(--accent); background:var(--wash) }
dl { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:24px 0 14px;
     padding-top:20px; border-top:1px solid var(--line) }
dt { color:var(--muted); font-size:14px }
dd { font-size:clamp(21px,3vw,30px); font-weight:700; letter-spacing:-.035em; font-variant-numeric:tabular-nums }
dl div:last-child dd { color:var(--accent) }
article p { margin-bottom:20px }
a { display:flex; align-items:center; justify-content:space-between; gap:10px; margin-top:auto;
    min-height:46px; padding:10px 16px; background:var(--accent); color:white;
    border-radius:8px; font-size:15px; font-weight:650; text-decoration:none }
a:hover { text-decoration:underline; text-underline-offset:4px }
a:focus-visible { outline:3px solid #1256a1; outline-offset:4px }
footer { gap:15px; margin-top:24px; font-size:15px; padding:0 4px }
footer svg { flex:none; color:var(--muted) }
@media (max-width:760px) {
  .pair { grid-template-columns:1fr; gap:16px }
  .measure { align-items:stretch; flex-direction:column; gap:14px; padding:20px }
  .total { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:6px }
  .total b { font-size:22px }
  article { padding:19px }
  footer { align-items:flex-start }
}
@media (max-width:420px) {
  main { width:calc(100% - 28px); padding-top:16px }
  .brand { font-size:18px; gap:7px }
  .mode { font-size:12px }
  .top { gap:8px }
  .measure { padding:18px 12px }
  .ruler span { font-size:12px }
}
@media print {
  body { background:white }
  .measure,a,.total,.total b { background:white; color:var(--ink) }
  article { break-inside:avoid }
}
"""


def _number(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


def _length(value):
    return escape(f"{value:,.10g} cm") if _number(value) else "Unavailable"


def _sample(report, *, deliberate):
    if deliberate:
        heading, label, folder = "Deliberate error", "Open error sample report", "bad"
        state, check, saved, difference = "hold", "mismatch", 10, -990
        badge, style = "Review on hold", "hold"
        explanation = "The saved total is 990 cm short. Correct the file and run the check again."
    else:
        heading, label, folder = "Correct sample", "Open correct sample report", "good"
        state, check, saved, difference = "checked", "pass", 1000, 0
        badge, style = "Checks complete", "checked"
        explanation = "The saved total matches the survey. The difference is zero."

    rows = report.get("results")
    row = rows[0] if isinstance(rows, list) and len(rows) == 1 and isinstance(rows[0], dict) else {}
    measures = tuple(row.get(k) for k in ("expected", "observed", "residual"))
    if row.get("units") not in ("centimeter", "cm"):
        measures = (None, None, None)
    if ("error_type" in report or report.get("status") != state or row.get("status") != check
            or report.get("calculations") != [check] or not all(map(_number, measures))
            or measures != (1000, saved, difference)):
        badge, style = "Unexpected result", "warning"
        explanation = "This check did not confirm the expected outcome. Inspect the detailed report."

    return f"""<article class="{style}">
      <div class="top"><h2>{heading}</h2><span class="label">{badge}</span></div>
      <dl><div><dt>Saved total</dt><dd>{_length(measures[1])}</dd></div>
          <div><dt>Difference</dt><dd>{_length(measures[2])}</dd></div></dl>
      <p>{explanation}</p>
      <a href="{folder}/report.html">{label}<span aria-hidden="true">→</span></a>
    </article>"""


def render_demo(good, bad):
    """Render only the fixed example labels and bounded, numeric report evidence."""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Your first Atlas review · Atlas Caliper</title>
<style>{_STYLE}</style></head>
<body><main>
  <header>
    <div class="brand">
      <svg class="logo" viewBox="0 0 34 34" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
        <path d="M5 12h24M8 7v19l5-4v-7m10-8v19l-5-4v-7M12 9V6m4 3V7m4 2V6"/>
      </svg>Atlas Caliper
    </div>
    <span class="mode">Offline demo</span>
  </header>
  <h1>Your first Atlas review</h1>
  <p class="intro">Four lengths of 2.5 m add up to 10 m. Compare two saved totals against the same survey.</p>
  <div class="measure">
    <div class="ruler" aria-hidden="true"><span>2.5 m</span><span>2.5 m</span><span>2.5 m</span><span>2.5 m</span></div>
    <div class="total">Expected total <b>1,000 cm</b></div>
  </div>
  <div class="pair">
    {_sample(good, deliberate=False)}
    {_sample(bad, deliberate=True)}
  </div>
  <footer>
    <svg width="28" height="28" viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
      <circle cx="14" cy="14" r="12"/><path d="M14 12v8m0-14v3"/>
    </svg>
    <div><strong>Human review required</strong>
      <p>A qualified engineer must check the source files and assumptions before approving real work.</p>
    </div>
  </footer>
</main></body></html>"""
