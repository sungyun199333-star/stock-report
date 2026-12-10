# Daily stock valuation report

The `Daily asset Telegram report` workflow fetches the latest available daily
regular-session prices for the configured holdings, converts USD-denominated
positions to KRW using the USD/KRW rate, calculates each position's market
value and the portfolio total, then sends the report to Telegram after both
market closes on weekdays. It can also be started manually in GitHub Actions.

## Configure holdings privately

This repository is public. Do not put personal holdings or quantities in source
files, workflow variables, or commits. Store the complete holdings JSON as the
repository Actions secret `ASSET_HOLDINGS_JSON`.

In the repository, open **Settings → Secrets and variables → Actions → New
repository secret**. Set the name to `ASSET_HOLDINGS_JSON` and the value to a
JSON array in this format:

```json
[
  {"ticker": "KRX_CODE.KS", "name": "표시할 종목명", "quantity": 1}
]
```

Use Yahoo Finance ticker symbols, including `.KS` for KOSPI and `.KQ` for
KOSDAQ listings. U.S. stock symbols are used without a suffix. The quantity
can be fractional. Edit this secret whenever holdings or quantities change.

## Required Telegram secrets

Add or verify these repository Actions secrets:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

Never put tokens or private account details in source code or commit them.

## Price and valuation details

The report uses the latest available regular-session quote from Yahoo Finance.
KRW quotes are included directly; USD quotes are converted using Yahoo
Finance's USD/KRW rate. On weekends and market holidays, the latest available
quotes will be reported. The report shows each holding's KRW value and the
portfolio total. Telegram messages put the total first, then show Korean and
U.S. holdings in separate groups with group subtotals and each holding's share
of the portfolio. The USD/KRW rate appears once at the bottom, not alongside
each U.S. holding. Commissions, taxes, and cash balances are not included.
The final line repeats the total stock value for quick reference.

## Market-close schedule

GitHub's built-in `schedule` trigger is best-effort, and for this repository it
has started runs 8–15 hours late. Reports are therefore triggered on time by an
external cron service that calls `workflow_dispatch`, and the GitHub schedules
remain only as a backup.

### Primary trigger: external cron (cron-job.org)

1. Create a fine-grained GitHub personal access token limited to this
   repository with **Actions: Read and write** permission (nothing else).
2. On [cron-job.org](https://cron-job.org), create two jobs, each with:
   - URL: `https://api.github.com/repos/<owner>/stock-report/actions/workflows/asset-report.yml/dispatches`
   - Method: `POST`
   - Headers: `Authorization: Bearer <token>`,
     `Accept: application/vnd.github+json`,
     `Content-Type: application/json`
3. Job settings:
   - Korea close: time zone `Asia/Seoul`, Mon–Fri 15:35, body
     `{"ref":"main","inputs":{"session":"korea"}}`
   - U.S. close: time zone `America/New_York`, Mon–Fri 16:05, body
     `{"ref":"main","inputs":{"session":"us"}}`
     (the time zone setting handles daylight saving time automatically)

A successful call returns HTTP 204 and the run appears in the Actions tab
within about a minute.

### Backup GitHub schedules

- Korea close: `37 6 * * 1-5` UTC (15:37 KST)
- U.S. close: `7 20 * * 1-5` and `7 21 * * 1-5` UTC (16:07 EDT / EST)

Before sending, `asset_report.py --decide` checks each run:

- A backup scheduled run is skipped if it starts outside the 2 hours after the
  session's close (in that market's local time) or on a weekend.
- Any `korea` / `us` run is skipped if another run already sent that session's
  report today, so the external cron and backup never double-send. If that
  lookup fails, the report is sent anyway.
- Manual runs (`session: manual`) always send.

The schedules are weekdays, not exchange-holiday calendars, so on a market
holiday the latest available quote may be from the prior trading session.
Scheduled workflows run from the repository's default branch. To test, use
**Actions → Daily asset Telegram report → Run workflow**.
