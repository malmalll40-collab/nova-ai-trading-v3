import unittest
from unittest.mock import patch
import pandas as pd
import nova_rre_annual_coverage_replay as annual


class TestAnnualRRECoverage(unittest.TestCase):
    def test_reject_short_archive_before_comparison(self):
        with patch.object(annual.archive, "load", return_value=(
                ["20231124"], None, None, {})), patch.object(
                    annual.v2, "compare") as compare:
            with self.assertRaises(Exception):
                annual.run("unused")
            compare.assert_not_called()

    def test_all_three_frozen_versions_use_annual_panel(self):
        days = ["20161128"] + [str(i) for i in range(1719)] + ["20231124"]
        index = pd.DataFrame([dict(market=m, day=d, close=1.0)
                              for m in ("KOSPI", "KOSDAQ") for d in days])
        frames = {"KOSPI": object(), "KOSDAQ": object()}
        with patch.object(annual.archive, "load", return_value=(
                days, index, frames, {})) as loader, patch.object(
                    annual.v2, "compare", side_effect=lambda *a, **kw: {
                        "results": []}) as compare, patch.object(
                            annual.v4, "Audit") as audit:
            audit.return_value.report.return_value = {"annual_gates": []}
            result = annual.run("unused")
        loader.assert_called_once_with("unused", panel_size=100)
        self.assertEqual(compare.call_count, 3)
        for call, module in zip(compare.call_args_list,
                                (annual.v2, annual.v3, annual.v4)):
            self.assertIs(call.kwargs["mask_fn"], module.masks)
            self.assertEqual(call.kwargs["rules"], module.RULES)
            self.assertEqual(call.kwargs["calendar_cap"], 2500)
            self.assertEqual(call.kwargs["policy"]["panel"],
                             "ANNUAL_FIXED_100_PER_MARKET")
        self.assertFalse(result["signal_authorized"])
        self.assertFalse(result["uniform_ten_year_panel"])
        self.assertFalse(result["results"]["v4"]["robustness"]["annual_gate_applicable"])
        self.assertNotIn("annual_gates", result["results"]["v4"]["robustness"])
