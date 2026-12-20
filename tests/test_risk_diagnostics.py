import json
import unittest

import numpy as np

from scripts.risk_diagnostics import ROOT, calibration, select


class RiskDiagnosticsTests(unittest.TestCase):
    def test_bins_include_edges(self):
        rows = calibration(np.array([0, 1, 1]), np.array([0., .9, 1.]))
        self.assertEqual([r["orders"] for r in rows], [1, 2])
        self.assertEqual(rows[1]["observed"], 1.)

    def test_preference_changes_selection(self):
        rows = [dict(fp=1, fn=5, fp_rate=.1, fn_rate=.5), dict(fp=4, fn=1, fp_rate=.4, fn_rate=.1)]
        self.assertIs(select(rows, 10, 1), rows[0])
        self.assertIs(select(rows, 1, 10), rows[1])

    def test_report_matches_locked_baseline(self):
        report = json.loads((ROOT / "reports/commercial-readiness/risk_diagnostics.json").read_text(encoding="utf-8"))
        baseline = json.loads((ROOT / "data/evaluation.json").read_text(encoding="utf-8"))
        self.assertEqual(report["test_ids_sha256"], baseline["split"]["test_ids_sha256"])
        self.assertEqual(sum(row["orders"] for row in report["calibration"]), baseline["split"]["test"])
        for key in ("threshold", "fn", "fp"):
            self.assertEqual(report["profiles"][1][key], baseline["chosen"][key])
