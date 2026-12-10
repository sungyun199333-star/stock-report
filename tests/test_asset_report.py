import unittest
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from asset_report import (
    SCHEDULE_SESSIONS,
    decide,
    get_latest_price,
    is_within_close_window,
    make_report,
    parse_holdings,
    resolve_session,
)


class HoldingsTests(unittest.TestCase):
    def test_parses_holdings_without_rounding_quantities(self):
        holdings = parse_holdings(
            '[{"ticker":"TEST1.KS","name":"example","quantity":7},'
            '{"ticker":"TEST2.KQ","name":"another","quantity":2.5}]'
        )

        self.assertEqual(holdings[0]["quantity"], Decimal("7"))
        self.assertEqual(holdings[1]["quantity"], Decimal("2.5"))

    def test_rejects_duplicate_tickers(self):
        raw = (
            '[{"ticker":"TEST1.KS","name":"one","quantity":1},'
            '{"ticker":"TEST1.KS","name":"duplicate","quantity":2}]'
        )
        with self.assertRaisesRegex(ValueError, "중복"):
            parse_holdings(raw)

    def test_rejects_invalid_or_nonpositive_quantities(self):
        for quantity in ("0", "-1", "NaN", "not-a-number"):
            with self.subTest(quantity=quantity):
                raw = (
                    '[{"ticker":"TEST1.KS","name":"example",'
                    f'"quantity":"{quantity}"' + "}]"
                )
                with self.assertRaises(ValueError):
                    parse_holdings(raw)

    def test_formats_each_position_and_krw_total(self):
        holdings = parse_holdings(
            '[{"ticker":"TEST1.KS","name":"example","quantity":2},'
            '{"ticker":"TEST2.KQ","name":"another","quantity":3}]'
        )
        report = make_report(
            holdings,
            {
                "TEST1.KS": (Decimal("1000"), "KRW"),
                "TEST2.KQ": (Decimal("2"), "USD"),
            },
            (Decimal("1300"), "KRW"),
        )

        self.assertIn("💰 총 보유자산\n₩9,800", report)
        self.assertIn("🇰🇷 한국 주식 · 1종목", report)
        self.assertIn("🇺🇸 미국 주식 · 1종목", report)
        self.assertIn("소계  ₩2,000", report)
        self.assertIn("소계  ₩7,800", report)
        self.assertIn("₩2,000", report)
        self.assertIn("₩7,800", report)
        self.assertEqual(report.count("$1 = ₩1,300.00"), 1)
        self.assertIn("2주", report)
        self.assertIn("3주", report)
        self.assertIn("20.4%", report)
        self.assertIn("79.6%", report)
        self.assertEqual(report.splitlines()[-1], "📌 전체 주식금액 합계: ₩9,800")

    @patch("asset_report.fetch")
    def test_reads_usd_regular_market_quote(self, mock_fetch):
        mock_fetch.return_value = (
            b'{"chart":{"result":[{"meta":{"currency":"USD",'
            b'"regularMarketPrice":123.45,"regularMarketTime":1794493800},'
            b'"timestamp":[],"indicators":{}}],"error":null}}'
        )

        price, currency = get_latest_price("TSLA")

        self.assertEqual(price, Decimal("123.45"))
        self.assertEqual(currency, "USD")

    def test_resolves_sessions_from_schedule_and_dispatch(self):
        self.assertEqual(SCHEDULE_SESSIONS["37 6 * * 1-5"], "korea")
        self.assertEqual(resolve_session("schedule", "7 20 * * 1-5"), "us")
        self.assertEqual(resolve_session("schedule", "7 21 * * 1-5"), "us")
        self.assertIsNone(resolve_session("schedule", "0 0 * * *"))
        self.assertEqual(resolve_session("workflow_dispatch", "", "korea"), "korea")
        self.assertEqual(resolve_session("workflow_dispatch", "", ""), "manual")
        self.assertIsNone(resolve_session("workflow_dispatch", "", "bogus"))

    def test_close_window_handles_daylight_saving_time(self):
        # 16:07 Eastern in both summer (UTC-4) and winter (UTC-5)
        self.assertTrue(is_within_close_window(
            "us", datetime(2026, 7, 13, 20, 7, tzinfo=timezone.utc)))
        self.assertTrue(is_within_close_window(
            "us", datetime(2026, 1, 13, 21, 7, tzinfo=timezone.utc)))
        # 15:07 Eastern in winter: before the close
        self.assertFalse(is_within_close_window(
            "us", datetime(2026, 1, 13, 20, 7, tzinfo=timezone.utc)))

    def test_close_window_rejects_stale_and_weekend_runs(self):
        # Korea close 15:30 KST = 06:30 UTC
        self.assertTrue(is_within_close_window(
            "korea", datetime(2026, 12, 9, 6, 37, tzinfo=timezone.utc)))
        self.assertFalse(is_within_close_window(
            "korea", datetime(2026, 12, 9, 21, 31, tzinfo=timezone.utc)))
        self.assertFalse(is_within_close_window(
            "korea", datetime(2026, 12, 12, 6, 37, tzinfo=timezone.utc)))

    def test_decide_skips_late_backup_without_api_lookup(self):
        with patch("asset_report.already_sent_today") as sent:
            session, _ = decide(
                "schedule", "37 6 * * 1-5", "",
                datetime(2026, 12, 9, 21, 31, tzinfo=timezone.utc),
            )
        self.assertIsNone(session)
        sent.assert_not_called()

    def test_decide_deduplicates_dispatch_runs(self):
        now = datetime(2026, 12, 9, 6, 35, tzinfo=timezone.utc)
        with patch("asset_report.already_sent_today", return_value=True):
            self.assertIsNone(decide("workflow_dispatch", "", "korea", now)[0])
        with patch("asset_report.already_sent_today", return_value=False):
            self.assertEqual(decide("workflow_dispatch", "", "korea", now)[0], "korea")

    def test_decide_sends_when_duplicate_lookup_fails(self):
        now = datetime(2026, 12, 9, 6, 35, tzinfo=timezone.utc)
        with patch("asset_report.already_sent_today", side_effect=RuntimeError("boom")):
            self.assertEqual(decide("workflow_dispatch", "", "korea", now)[0], "korea")

    def test_manual_dispatch_always_sends(self):
        with patch("asset_report.already_sent_today") as sent:
            self.assertEqual(decide("workflow_dispatch", "", "manual")[0], "manual")
        sent.assert_not_called()

if __name__ == "__main__":
    unittest.main()
