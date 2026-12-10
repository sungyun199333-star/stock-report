import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from report_gate import (
    WORKFLOWS,
    current_workflow,
    decide,
    is_within_close_window,
    resolve_session,
)

ASSET = "asset-report.yml"
KOREA = "daily-report.yml"
US = "us-daily-report.yml"


class ResolveSessionTests(unittest.TestCase):
    def test_maps_backup_schedules_to_sessions(self):
        self.assertEqual(resolve_session(ASSET, "schedule", "37 6 * * 1-5"), "korea")
        self.assertEqual(resolve_session(ASSET, "schedule", "7 20 * * 1-5"), "us")
        self.assertEqual(resolve_session(KOREA, "schedule", "7 7 * * 1-5"), "korea")
        self.assertEqual(resolve_session(US, "schedule", "37 21 * * 1-5"), "us")
        self.assertIsNone(resolve_session(ASSET, "schedule", "0 0 * * *"))

    def test_dispatch_accepts_only_sessions_of_that_workflow(self):
        self.assertEqual(resolve_session(ASSET, "workflow_dispatch", "", "us"), "us")
        self.assertEqual(resolve_session(KOREA, "workflow_dispatch", "", ""), "manual")
        self.assertIsNone(resolve_session(KOREA, "workflow_dispatch", "", "us"))
        self.assertIsNone(resolve_session(US, "workflow_dispatch", "", "bogus"))

    def test_reads_workflow_file_from_ref(self):
        with patch.dict("os.environ", {
            "GITHUB_WORKFLOW_REF": "o/r/.github/workflows/us-daily-report.yml@refs/heads/main"
        }):
            self.assertEqual(current_workflow(), US)

    def test_workflow_yaml_matches_gate_config(self):
        for workflow, config in WORKFLOWS.items():
            with open(f".github/workflows/{workflow}", encoding="utf-8") as handle:
                text = handle.read()
            for cron in config["schedules"]:
                self.assertIn(f'cron: "{cron}"', text, workflow)
            self.assertIn(f"name: {config['send_step']}", text, workflow)
            self.assertIn(config["title"], text, workflow)


class CloseWindowTests(unittest.TestCase):
    def test_handles_daylight_saving_time(self):
        # 16:07 Eastern in summer (UTC-4) and winter (UTC-5)
        self.assertTrue(is_within_close_window(
            "us", datetime(2026, 7, 13, 20, 7, tzinfo=timezone.utc)))
        self.assertTrue(is_within_close_window(
            "us", datetime(2026, 1, 13, 21, 7, tzinfo=timezone.utc)))
        # 15:37 Eastern in winter: before the close
        self.assertFalse(is_within_close_window(
            "us", datetime(2026, 1, 13, 20, 37, tzinfo=timezone.utc)))

    def test_rejects_stale_and_weekend_runs(self):
        # Korea close 15:30 KST = 06:30 UTC
        self.assertTrue(is_within_close_window(
            "korea", datetime(2026, 12, 9, 7, 7, tzinfo=timezone.utc)))
        self.assertFalse(is_within_close_window(
            "korea", datetime(2026, 12, 9, 21, 56, tzinfo=timezone.utc)))
        self.assertFalse(is_within_close_window(
            "korea", datetime(2026, 12, 12, 7, 7, tzinfo=timezone.utc)))


class DecideTests(unittest.TestCase):
    def test_skips_late_backup_without_api_lookup(self):
        with patch("report_gate.already_sent_today") as sent:
            session, _ = decide(
                KOREA, "schedule", "7 7 * * 1-5", "",
                datetime(2026, 12, 9, 21, 56, tzinfo=timezone.utc),
            )
        self.assertIsNone(session)
        sent.assert_not_called()

    def test_deduplicates_runs_of_the_same_session(self):
        now = datetime(2026, 12, 9, 6, 35, tzinfo=timezone.utc)
        with patch("report_gate.already_sent_today", return_value=True):
            self.assertIsNone(decide(ASSET, "workflow_dispatch", "", "korea", now)[0])
        with patch("report_gate.already_sent_today", return_value=False):
            self.assertEqual(
                decide(ASSET, "workflow_dispatch", "", "korea", now)[0], "korea")

    def test_sends_when_duplicate_lookup_fails(self):
        now = datetime(2026, 12, 9, 6, 35, tzinfo=timezone.utc)
        with patch("report_gate.already_sent_today", side_effect=RuntimeError("boom")):
            self.assertEqual(
                decide(ASSET, "workflow_dispatch", "", "korea", now)[0], "korea")

    def test_manual_dispatch_always_sends(self):
        with patch("report_gate.already_sent_today") as sent:
            self.assertEqual(decide(US, "workflow_dispatch", "", "manual")[0], "manual")
        sent.assert_not_called()


if __name__ == "__main__":
    unittest.main()
