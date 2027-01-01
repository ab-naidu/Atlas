# Verifying engineering deliverables

The [Atlas harness](../harness.py) checks saved files against requirements it can extract from a brief or register during a task. Each check covers a specific claim. An unrecognized requirement still needs review.

This guide describes the current implementation. The [local comparison](README.md#read-the-local-comparison) used an earlier revision. Run the examples from the repository root. The [test command](../README.md#run-tests) runs all the referenced fixtures with their dependencies.

## Review and repair

The controller can reserve turns for a fresh review and repairs. In verified mode it initially holds back three calls at caps of six or more, and two at caps of four or five. A request for repair does not prove the file changed. Inspect the saved result and repeat the failed check. The [memo diagnostic](evidence/729e278-memo.json) illustrates a run that exhausted its budget before review.

PDF regions, text DXF inventories and IFC bounding boxes can provide drawing evidence. A bounding box can flag a possible overlap. Confirm the geometry and applicable rules independently.

## Check quantities from the brief

In verified mode, [intake](../brief_intake.py) reads the original instruction before the first model request. For a supported two-column takeoff it records the requested file, identifiers, counts, individual quantities, units and exact source phrases. The model can add checks. It cannot edit the original quantities. An example instruction follows.

> Write /project/route.csv with exactly the header Mark,Total_cm and one row per mark in order. R1 has 3 pieces each 2.5 m. R2 has 2 pieces each 50 mm. Convert total lengths to cm.

The [table reader](../brief_table.py) reopens the saved bytes and checks that R1 has 750 cm and R2 has 10 cm. Swapping these values leaves the grand total unchanged and still fails verification. To exercise the failure and repair offline in an environment with the project dependencies installed, run the following from the repository root.

```sh
python -m unittest discover -s tests -p test_automatic_intake.py -v
```

This handles a single explicit path under the task working directory, a CSV or a named Excel sheet, and up to 64 rows of count times quantity. It supports selected length, mass, power and flow units and requires literal numeric totals. A recognized table with unresolved source requirements is held for human review. Other instructions continue through ordinary intake. In the run metrics, `brief_table_rows` counts registered rows and `brief_table_status` reports this check separately from general file validation. A pass covers only the declared table. The customer review CLI still requires an independently approved plan.

## Create a new Word output

In verified PLE mode, a worker `write` action containing plain text can create a basic DOCX when the absolute output path appears exactly in the task brief, is declared as an output and lies inside the task working directory. [The writer](../docx_output.py) packages that text as linked OOXML, installs only if the destination is absent, reads the bytes back and checks their structure. File preflight checks saved DOCX packages up to 64 MB and holds larger ones for separate review. A plain-text file disguised with a `.docx` extension fails. An existing Word file is never replaced through this path. Edit it with task-side document tools that preserve its content. This writer creates paragraphs only, so tables, images, layout fidelity and engineering correctness still need separate checks. The [offline fixture](../tests/test_docx_output.py) covers valid output, invalid bytes, a large saved package, scratch cleanup, an existing destination and a linked parent directory. We tested this writer separately offline. We did not score it in the frozen 29-task study.

## Check a repeated ZIP layout

An [explicit ZIP destination](../archive_destination.py) can be checked independently of a repeated layout. In verified mode the worker keeps a single, unambiguous instruction to deliver the ZIP at a named absolute path within the task working directory. A matching project directory anchors a relative appendix. Conflicting destinations and paths outside the working directory require explicit inspection. Atlas never silently moves the relative appendix to a different directory in those cases.

`archive_target_status` records the location and integrity check. A verified ZIP can still omit required deliverables. Use `brief_package_status` for the member schema and separate arithmetic or engineering checks for its contents. A partial inspection cannot establish ZIP integrity. See the [destination and handoff examples](../tests/test_archive_workflow.py).

When the brief lists an explicit set of instances, filename templates and a Markdown workbook schema, [archive intake](../archive_intake.py) records the member list and source lines before the first model call. It checks named keys in column A against saved values in B, including explicit numeric and token requirements. For a table requiring numeric values throughout, the verifier checks every populated row, including rows beyond the stated minimum. `brief_package_status` and `brief_package_members` report coverage. Unsupported layouts continue through ordinary intake.

The [worked example](../tests/test_package_workflow.py) shows a late error in the second workbook blocking review until repaired. Passing this check confirms the recognized layout and value types. Physical calculations, agreement across files, scenario coverage and the design itself require separate checks.

## Verify annual energy

For a repeated workbook layout, Atlas can lock two independent arithmetic checks before drafting.

* [Interval energy](../energy_intake.py) requires an explicit power sum, an exact total duration in hours, a sum of power times hours, a named destination and an exact comparison rule. The [reader](../scenario_table.py) locates the table header, checks each populated row and compares the integrated kWh with a saved cell or a unique key in columns A and B.
* [Component energy](../energy_balance.py) requires a stated component count and relative tolerance plus one unambiguous group of kWh keys. The absolute difference may be at most the stated fraction of the absolute reported total. A zero total requires exact agreement.

Check `energy_checks` and `energy_status` separately from the package result. A component sum alone cannot verify the operating hours, power model or source measurements. A recognized but unresolved exact equation requires human review. Unsupported phrasing may leave the check unmatched. See the [failure and repair examples](../tests/test_intake_energy.py).

## Compare alternatives and verify saved limits

The verified worker can use [rank_options](../feasible_options.py) to compare complete alternatives under cited upper and lower bounds. An infeasible alternative cannot win on cost. A tie returns the tied IDs and leaves the choice open. The worker must establish the governing document revision, effective date and scope for each limit. Compare each asset separately when allocations cannot be pooled.

For a spreadsheet, include `saved` to register those same bounds before writing the file. Atlas reopens the declared XLSX or ZIP member during preflight. A missing or duplicate key, an unsupported conversion or a violated limit holds the result for repair. The [reader](../resource_limits.py) reports signed margins in the bound units. Negative margins indicate violations. An annual allocation requires an annual unit on both sides. Gallons are US liquid gallons. Use `verify_design` with kind `resource_limits` for a check without ranking.

```json
{
  "tool": "rank_options",
  "source": "Design brief section 2",
  "objective": "annual_cost",
  "direction": "min",
  "constraints": [
    {"name": "withdrawal", "op": "<=", "bound": 9000, "source": "Permit revision B section 3"}
  ],
  "options": [
    {"id": "A", "values": {"annual_cost": 170, "withdrawal": 9400}},
    {"id": "B", "values": {"annual_cost": 180, "withdrawal": 8500}}
  ],
  "saved": {
    "id": "permit", "path": "/work/design.zip", "member": "report.xlsx",
    "fields": {
      "withdrawal": {"sheet": "Meter", "key": "Annual", "unit": "kgal/year", "bound_unit": "gal/year"}
    }
  }
}
```

In this example B meets the limit. A workbook reporting 8.5 thousand gallons per year leaves 500 gallons per year of headroom. Ranking alone is advisory. Only mapped constraints are rechecked on disk. The author and reviewer must still verify source applicability, model inputs, the chosen alternative and its objective. Use [the integration tests](../tests/test_feasibility_flow.py) to reproduce rejection and repair. Inspect `rankings`, `options_rejected`, `options_incomplete`, `resource_limits` and `resource_status` in the run log. An inactive check provides no evidence of compliance.

### Check permit limits against the original brief

In verified mode, add `"brief_limits":{"asset":"West"}` to a saved ranking for a brief with simple standalone lines such as `Current permit: West volume <= 9,000 gal/year.` and `West power >= 20 kW.` Each constraint needs its complete original line in `source`, its exact `unit`, the correct numeric bound and direction, and a corresponding saved field. [The reader](../brief_limits.py) checks the active set and records line numbers. An unresolved citation for a registered ID holds completion until corrected. Check [the working examples](../tests/test_feasibility_flow.py) before using this feature. It is opt-in and limited to the supported line grammar. Attachments, conditional rules, natural language scope and the design assumptions still need review.

## Verify deferred operating costs

For a constant annual rate, use `reconcile` with `method` set to `uniform_series_factor` in place of `formula`. Compare the saved dimensionless factor with a [year-by-year calculation](../present_worth.py). The five inputs are `first_year`, `last_year`, `nominal_growth`, `inflation` and `real_discount`. Each input needs a file reference or a cited value. Use dimensionless year indexes and specify rates as dimensionless fractions or percentages. Year zero is the price base. For two years of construction followed by three service years, include payments in years 3, 4 and 5. Both escalation and discounting run from year zero.

The method assumes end-of-year payments and the same annual quantity measured at base-date prices. Changing rates, dated price indices and replacement or salvage costs require separate calculations. Review the period, price basis and quantities independently.
