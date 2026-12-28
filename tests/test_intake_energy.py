"""Automatic arithmetic is derived only from the source instruction."""
from io import BytesIO
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock
from zipfile import ZipFile

from openpyxl import Workbook

from harness import Project
from model_client import Metrics


BRIEF = """Produce `stations.zip` containing, for each station S in {NORTH, SOUTH}:
1. `Meter_S.xlsx` - the operating table, at least 2 rows, every column numeric.

### `Meter_S.xlsx`
`Report` is a two-column key/value sheet, the key in column A and a number in column B.
`Data` is a table with a header row.

| sheet | required keys / columns |
|---|---|
| `Report` | `Annual_kWh` |
| `Data` | `Hours`, `Lights_kW`, `Drive_kW`, `Total_kW` |

Total_kW must equal the sum of the 2 motor readings. Report exactly 900 h.
Save the sum of Hours times Total_kW in Report B2. Use exact values throughout."""
BALANCE = BRIEF.split("Total_kW must")[0].replace(
    "`Annual_kWh`", "`Lights_kWh`, `Drive_kWh`, `TotalEnergy_kWh`"
) + "Require two component energies summing to the total energy within 1.5 %."


def project(brief=BRIEF, variant="verified"):
    session = SimpleNamespace(workdir="/project", instruction=brief, mcp_servers=[], read_file=AsyncMock())
    p = Project(session, SimpleNamespace(max_calls=10, remaining=lambda: 120), Metrics("test", variant))
    p.review = AsyncMock(return_value=[])
    return p


def files(change=None, balance=False):
    out = BytesIO()
    with ZipFile(out, "w") as z:
        for site in ("NORTH", "SOUTH"):
            bad = change if site == "SOUTH" else None
            wb = Workbook()
            wb.active.title = "Report"
            wb.active.append(["Measurement", "Value"])
            if balance:
                wb.active.append(["Lights_kWh", 900])
                wb.active.append(["Drive_kWh", 1500])
                wb.active.append(["TotalEnergy_kWh", 2500 if bad else 2400])
            else:
                wb.active.append(["Annual_kWh", 2401 if bad == "annual" else 2400])
            data = wb.create_sheet("Data")
            data.append(["Synthetic station"])
            data.append(["Hours", "Lights_kW", "Drive_kW", "Total_kW"])
            data.append([300, 1, 1, 2])
            data.append([601 if bad == "time" else 600, 1, 2, 4 if bad == "total" else 3])
            b = BytesIO()
            wb.save(b)
            wb.close()
            z.writestr(f"Meter_{site}.xlsx", b.getvalue())
    return out.getvalue()


class EnergyIntakeTests(TestCase):
    def test_stated_equations_and_joined_target(self):
        text = BRIEF.replace("must equal the sum of the 2 motor readings", "= Lights_kW + Drive_kW")
        text = text.replace("in Report B2", "across the year. Record it under Annual_kWh on Report")
        p = project(text)
        self.assertEqual(p.metrics.energy_checks, 2)
        for check in p.tools.checks.values():
            self.assertEqual(check["annual_energy"], {"sheet": "Report", "key": "Annual_kWh", "atol_kwh": 0})
            self.assertEqual(check["annual_hours"], 900)
            self.assertEqual(check["components_kw"], ["Lights_kW", "Drive_kW"])
        self.assertIn("automatic_energy_checks", p.messages()[-1]["content"])
        p.session.read_file.assert_not_awaited()

    def test_abstain_on_missing_operands_or_policy(self):
        for clause in ("Report exactly 900 h.", "Use exact values throughout.", "in Report B2"):
            with self.subTest(clause=clause):
                self.assertFalse(project(BRIEF.replace(clause, "")).tools.checks)
        for bad in ("3 motor readings", "Lights_kW + Lights_kW", "Lights_kW + Drive_kW + Standby_kW",
                    "Lights_kW + Drive_kW + 2", "Lights_kW - Drive_kW"):
            with self.subTest(bad=bad):
                self.assertFalse(project(BRIEF.replace("2 motor readings", bad)).tools.checks)
        self.assertFalse(project(BRIEF, "baseline").tools.checks)
        self.assertFalse(project(BRIEF.replace("Drive_kW", "Drive_W")).tools.checks)

    def test_over_limit_does_not_apply_partial_checks(self):
        p = project(BRIEF.replace("NORTH, SOUTH", ", ".join(f"S{i}" for i in range(13))))
        self.assertEqual(p.metrics.energy_status, "unresolved")
        self.assertFalse(p.tools.checks)

    def test_hour_unit_suffix_is_bound_to_the_product(self):
        text = BRIEF.replace("Hours", "Runtime_h")
        self.assertEqual(project(text).metrics.energy_checks, 2)
        self.assertFalse(project(text.replace("Runtime_h times", "Trip_h times")).tools.checks)


class AutomaticEnergyWorkflow(IsolatedAsyncioTestCase):
    async def test_token_pressure_schedules_one_early_archive_check(self):
        p = project()
        p.session.read_file.return_value = files()
        p.metrics.token_budget = 2_200_000
        p.metrics.calls = p.metrics.usage_calls = 36
        p.model.max_calls = 44
        p.metrics.prompt_tokens = 1_600_000
        self.assertFalse(p.token_checkpoint_due())
        p.metrics.prompt_tokens = 1_850_000
        self.assertTrue(p.token_checkpoint_due())
        self.assertIn("checkpoint", await p.run())
        self.assertEqual(p.metrics.calls, 36)
        self.assertEqual(p.metrics.reserve_checks, 1)
        self.assertFalse(p.token_checkpoint_due())
        self.assertEqual(p.metrics.energy_status, "pass")
        p.review.assert_awaited_once()

    async def test_one_read_and_cannot_relax_before_review(self):
        p = project()
        self.assertEqual(p.metrics.energy_checks, 2)
        name = p.energy_ids[-1]
        with self.assertRaisesRegex(ValueError, "Existing check ID"):
            await p.tools.run({**p.tools.checks[name], "power_atol_kw": 5})
        for attempt, change in enumerate(("total", "time", "annual"), 1):
            p.session.read_file.return_value = files(change)
            self.assertIsNone(await p.finish("Premature"))
            self.assertEqual(p.session.read_file.await_count, attempt)
            self.assertEqual(p.metrics.brief_package_status, "pass")
            self.assertEqual(p.metrics.energy_status, "hold")
            self.assertIn("Meter_SOUTH", str(p.last_findings))
            p.review.assert_not_awaited()
        p.session.read_file.return_value = files()
        self.assertEqual(await p.finish("Correct"), "Correct")
        self.assertEqual(p.metrics.energy_status, "pass")
        self.assertTrue(p.metrics.post_repair_pass)
        p.review.assert_awaited_once()

    async def test_sum_is_checked_without_guessing_duration(self):
        p = project(BALANCE)
        self.assertEqual(p.metrics.energy_checks, 2)
        self.assertTrue(all(c["kind"] == "energy_balance" for c in p.tools.checks.values()))
        p.session.read_file.return_value = files("balance", True)
        self.assertIsNone(await p.finish("Premature"))
        self.assertEqual(p.metrics.energy_status, "hold")
        p.review.assert_not_awaited()
        p.session.read_file.return_value = files(balance=True)
        self.assertEqual(await p.finish("Repaired"), "Repaired")

    async def test_ambiguous_duration_is_held(self):
        p = project(BRIEF + " Annual hours must total 1,000 h.")
        p.session.read_file.return_value = files()
        self.assertEqual(p.metrics.energy_status, "unresolved")
        self.assertIn("Human review required", await p.finish("Unchecked"))
        self.assertEqual(p.metrics.verifier_passes, 0)
        p.review.assert_not_awaited()
