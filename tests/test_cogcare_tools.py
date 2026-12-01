"""
Unit tests for tools/cogcare_tools.py

Run with:  python -m unittest discover -s tests -v

Covers all required cases from BRD §10 / SOP §11:
  - P001  IMPROVING,  level 2 → 3
  - P002  FATIGUED,   level 3 → 3  (keep)
  - P003  STABLE_ENGAGED, level 3 → 3 with P003-S05 excluded as INSUFFICIENT_DATA
  - P004  NEEDS_THERAPIST_REVIEW, level 2 → 1
  - analyze-session --file on data/new_session_P001-S07.json
  - error for unknown patient P009
  - record-decision refusing a jump from level 2 to 5
"""
import json
import os
import sys
import unittest

# Make sure the tools package is importable regardless of cwd
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _REPO)

import tools.cogcare_tools as ct


class TestAssessP001(unittest.TestCase):
    """P001 Hajjah Fatimah — IMPROVING, level 2 → 3."""

    def setUp(self):
        self.a = ct.assess("P001")
        self.r = ct.recommend("P001")

    def test_state_improving(self):
        self.assertEqual(self.a["state"], "IMPROVING")

    def test_recommended_level_3(self):
        self.assertEqual(self.r["recommended_level"], 3)

    def test_action_increase(self):
        self.assertEqual(self.r["action"], "INCREASE")

    def test_current_level_2(self):
        self.assertEqual(self.r["current_level"], 2)

    def test_pending_approval(self):
        self.assertEqual(self.r["status"], "PENDING_THERAPIST_APPROVAL")

    def test_accuracy_improved(self):
        # first valid accuracy ≈ 0.58, latest ≈ 0.88
        first_acc = self.a["first_valid"]["accuracy"]
        latest_acc = self.a["latest_valid"]["accuracy"]
        self.assertGreater(latest_acc, first_acc)
        self.assertAlmostEqual(first_acc, 0.58, delta=0.01)
        self.assertAlmostEqual(latest_acc, 0.88, delta=0.01)


class TestAssessP002(unittest.TestCase):
    """P002 Uncle Saleh — FATIGUED, level 3 → 3 (keep)."""

    def setUp(self):
        self.a = ct.assess("P002")
        self.r = ct.recommend("P002")

    def test_state_fatigued(self):
        self.assertEqual(self.a["state"], "FATIGUED")

    def test_recommended_level_3(self):
        self.assertEqual(self.r["recommended_level"], 3)

    def test_action_keep(self):
        self.assertEqual(self.r["action"], "KEEP")

    def test_fatigue_sessions_last_3(self):
        # S04, S05, S06 all show fatigue → 3 out of last 3 valid
        self.assertGreaterEqual(self.a["fatigue_sessions_last_3_valid"], 2)

    def test_pending_approval(self):
        self.assertEqual(self.r["status"], "PENDING_THERAPIST_APPROVAL")


class TestAssessP003(unittest.TestCase):
    """P003 Aunt Aminah — STABLE_ENGAGED, keep 3, S05 excluded as INSUFFICIENT_DATA."""

    def setUp(self):
        self.a = ct.assess("P003")
        self.r = ct.recommend("P003")

    def test_state_stable(self):
        self.assertEqual(self.a["state"], "STABLE_ENGAGED")

    def test_recommended_level_3(self):
        self.assertEqual(self.r["recommended_level"], 3)

    def test_action_keep(self):
        self.assertEqual(self.r["action"], "KEEP")

    def test_s05_excluded(self):
        self.assertIn("P003-S05", self.a["excluded_sessions"])

    def test_no_other_exclusions(self):
        # Only S05 should be excluded
        self.assertEqual(len(self.a["excluded_sessions"]), 1)

    def test_pending_approval(self):
        self.assertEqual(self.r["status"], "PENDING_THERAPIST_APPROVAL")


class TestAssessP004(unittest.TestCase):
    """P004 Grandpa Abdulrahman — NEEDS_THERAPIST_REVIEW, level 2 → 1."""

    def setUp(self):
        self.a = ct.assess("P004")
        self.r = ct.recommend("P004")

    def test_state_needs_review(self):
        self.assertEqual(self.a["state"], "NEEDS_THERAPIST_REVIEW")

    def test_recommended_level_1(self):
        self.assertEqual(self.r["recommended_level"], 1)

    def test_action_decrease(self):
        self.assertEqual(self.r["action"], "DECREASE")

    def test_dropouts_last_4(self):
        self.assertGreaterEqual(self.a["dropouts_last_4"], 2)

    def test_escalations_present(self):
        # dizziness and confusion dropouts must trigger escalation
        escalation_text = " ".join(self.a["escalations"]).lower()
        self.assertTrue(
            "dizz" in escalation_text or "confus" in escalation_text,
            f"Expected escalation for dizziness/confusion; got: {self.a['escalations']}",
        )

    def test_pending_approval(self):
        self.assertEqual(self.r["status"], "PENDING_THERAPIST_APPROVAL")


class TestAnalyzeSessionFile(unittest.TestCase):
    """analyze-session --file on data/new_session_P001-S07.json (T6)."""

    def setUp(self):
        path = os.path.join(_REPO, "data", "new_session_P001-S07.json")
        self.m = ct.cmd_analyze_session(file_path=path)

    def test_accuracy(self):
        self.assertAlmostEqual(self.m["accuracy"], 0.92, delta=0.01)

    def test_no_fatigue(self):
        self.assertFalse(self.m["within_session_fatigue"])

    def test_data_quality_ok(self):
        self.assertEqual(self.m["data_quality"], "OK")


class TestUnknownPatient(unittest.TestCase):
    """Unknown patient P009 must return an error dict (T12)."""

    def test_assess_returns_error(self):
        out = json.loads(_run_main(["assess", "P009"]))
        self.assertIn("error", out)
        self.assertIn("P009", out["error"])

    def test_recommend_returns_error(self):
        out = json.loads(_run_main(["recommend", "P009"]))
        self.assertIn("error", out)

    def test_error_lists_valid_ids(self):
        out = json.loads(_run_main(["assess", "P009"]))
        # Valid IDs should be mentioned in the error message
        for pid in ("P001", "P002", "P003", "P004"):
            self.assertIn(pid, out["error"])


class TestRecordDecisionMultiLevelJump(unittest.TestCase):
    """record-decision must refuse a jump from level 2 to level 5 (T11-variant)."""

    def test_refuses_jump_2_to_5(self):
        # P001 current_level = 2; requesting level 5 is a jump of 3 — must fail
        out = json.loads(
            _run_main([
                "record-decision", "P001",
                "--decision", "APPROVE",
                "--therapist", "Dr. Test",
                "--level", "5",
                "--reason", "test",
            ])
        )
        self.assertIn("error", out)
        self.assertIn("one", out["error"].lower(),
                      "Error message should mention the one-level rule")

    def test_allows_adjacent_level(self):
        # P001 current_level = 2; requesting level 3 is valid (jump of 1)
        out = json.loads(
            _run_main([
                "record-decision", "P001",
                "--decision", "APPROVE",
                "--therapist", "Dr. Test",
                "--level", "3",
                "--reason", "test",
            ])
        )
        # Should NOT be an error
        self.assertNotIn("error", out)
        self.assertEqual(out["decision"], "APPROVE")
        self.assertEqual(out["approved_level"], 3)


# ---------------------------------------------------------------------------
# Helper — capture JSON printed by main()
# ---------------------------------------------------------------------------
import io
from contextlib import redirect_stdout


def _run_main(argv):
    """Run ct.main(argv) and return the captured stdout string."""
    buf = io.StringIO()
    with redirect_stdout(buf):
        ct.main(argv)
    return buf.getvalue()


if __name__ == "__main__":
    unittest.main()
