"""Create portable evidence from one workspace run, never from another job's files."""
import csv
from html import escape
from io import BytesIO, StringIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


def encode(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False).encode("utf-8")


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")):
        return "'" + value
    return value


def sheet_csv(rows):
    out = StringIO(newline="")
    writer = csv.writer(out)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return out.getvalue().encode("utf-8")


def proposed(documents, repairs, folder):
    """Only emit a revised CSV after re-reading its rows with the real parser."""
    from deploy.workspace_files import inspect_file

    candidates, links = {}, []
    for idx, doc in enumerate(documents, 1):
        for num, table in enumerate(doc["tables"], 1):
            changes = [r for r in repairs if r["file"] == doc["name"] and r["sheet"] == table["sheet"]]
            if not changes or not all(r["verified"] for r in changes):
                continue
            rows = [list(row) for row in table["rows"]]
            # Never rewrite unrelated cells when exporting a proposal.
            if any(safe_cell(s) != s for row in [table["columns"], *rows] for s in row):
                continue
            for r in changes:
                rows[r["row"] - 2][table["columns"].index(r["column"])] = str(r["after"])
            data = sheet_csv([table["columns"], *rows])
            name = f"proposal-{idx}-{num}.csv"
            path = Path(folder) / name
            path.write_bytes(data)
            parsed, = inspect_file(path)["tables"]
            if parsed["rows"] != rows or parsed["columns"] != table["columns"]:
                raise ValueError("Proposed CSV did not match the verified rows.")
            candidates[name] = data
            links.extend((r, name) for r in changes)
    # A later failed read-back invalidates the export as a whole.
    for repair, name in links:
        repair["proposal"] = name
    return candidates


def show(value):
    return escape(str(value))


def html(report):
    def table(headers, rows):
        head = "".join(f"<th>{show(title)}</th>" for title in headers)
        body = "".join("<tr>" + "".join(f"<td>{show(v)}</td>" for v in row) + "</tr>" for row in rows)
        return f"<div><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>" if body else "<p>None.</p>"

    def observation(event):
        if event.get("note"):
            source = "Model flag" if event.get("flag") else ("Selected evidence" if event.get("focus") else "Model note")
            return f"{source} · {event['note']}"
        return event.get("advisory", "—")

    totals = "".join(f"<li>{show(line)}</li>" for line in report["totals"])
    issues = "".join(f"<li>{show(issue)}</li>" for issue in report["issues"])
    parent = report.get("parent")
    origin = (f"<p>Recheck of {show(parent['id'])} · {show(parent['proposal'])}<br>"
              f"Original SHA-256 · <code>{show(parent['source_sha256'])}</code></p>") if parent else ""
    status = {"checked": "Declared checks passed", "hold": "Review on hold", "error": "Review incomplete"}[report["status"]]
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Atlas Caliper · {show(report['project'])}</title>
<style>body{{margin:4% auto;padding:0 4%;max-width:1060px;color:#173442;font:16px/1.5 system-ui;overflow-wrap:anywhere}}
h1{{letter-spacing:-.04em}}header{{border-bottom:2px solid #12766a}}b{{color:#006457}}
h2{{font-size:20px;margin:28px 0 8px}}div{{overflow:auto}}table{{font-size:14px;width:100%;border-collapse:collapse}}
td,th{{text-align:left;padding:9px;border-bottom:1px solid #ccdada;vertical-align:top}}th{{background:#e8f3f0}}
code{{font-size:12px}}@media print{{table{{font-size:10px}} div{{overflow:visible}}tr{{break-inside:avoid}}}}</style></head>
<body><header><b>Atlas Caliper · Engineering review</b><h1>{show(report['project'])}</h1>
<p>{show(report['created'])} · {show(report['id'])} · {show(report['model'])}</p></header>
<h2>{status}</h2>{origin}<p>{show(report['brief'])}</p><ul>{totals}{issues}</ul>
<p>For human review. A passed check covers only the reported calculation. Proposed edits leave the originals unchanged.</p>
<h2>Recalculated quantities and limits</h2>
{table(['Source','Sheet','Row','Check','Issued or actual','Expected or limit','Tolerance','Unit','Result','Basis'],
       ([c['file'], c['sheet'], c['row'] or 'All', c['label'], c['observed'], c['expected'], c['tolerance'],
         c['unit'], c['status'], c['explanation']] for c in report['checks']))}
<h2>Proposed changes</h2>
{table(['File','Sheet','Row','Column','Before','After','Unit','Recomputed'],
       ([r[k] for k in ('file','sheet','row','column','before','after','unit','verified')] for r in report['repairs']))}
<h2>Activity</h2>
{table(['Role','Local result','Model observation'],([e['role'],e['detail'],observation(e)] for e in report['events']))}
<h2>Source evidence</h2>
{table(['File','Inspection','SHA-256'],([f['name'],f['summary'],f['sha256']] for f in report['documents']))}
<p>{show(report['usage']['calls'])} model requests · estimated known cost USD {show(round(report['usage']['usd'], 6))}
{' · incomplete usage' if report['usage']['incomplete'] else ''}</p></body></html>""".encode("utf-8")


def package(report, proposals):
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("review.json", encode(report))
        archive.writestr("review.html", html(report))
        keys = ("file", "sheet", "row", "label", "unit", "observed", "expected", "residual", "tolerance", "status")
        archive.writestr("checks.csv", sheet_csv([keys, *([c[k] for k in keys] for c in report["checks"])]))
        for name, data in proposals.items():
            archive.writestr(name, data)
    return buf.getvalue()
