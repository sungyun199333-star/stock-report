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

This applies to all three report workflows (asset, Korea stocks, U.S. stocks).
GitHub's built-in `schedule` trigger is best-effort, and for this repository it
has started runs 8–15 hours late. Reports are therefore triggered on time by
calling `workflow_dispatch` from outside GitHub, and the GitHub schedules remain
only as a backup.

### Primary trigger: launchd on an always-on Mac

`scripts/mac-dispatch.sh` calls `workflow_dispatch` for one workflow/session,
and `scripts/install-mac-dispatch.sh` registers launchd jobs for it. The Mac
must stay awake (`pmset -g` shows `sleep 0`), be logged in, and use the
`Asia/Seoul` time zone.

1. Create a fine-grained GitHub personal access token limited to this
   repository with **Actions: Read and write** permission (nothing else).
2. Store it in the login Keychain (the command prompts for the token):
   `security add-generic-password -U -a "$USER" -s stock-report-dispatch -w`
3. Run `scripts/install-mac-dispatch.sh` (rerun after moving the repo;
   `--uninstall` removes the jobs).

| Report | Workflow | Mac time (KST) |
|---|---|---|
| Asset, Korea close | `asset-report.yml` | Mon–Fri 15:35 |
| Korea stocks | `daily-report.yml` | Mon–Fri 16:00 |
| Asset, U.S. close | `asset-report.yml` | Tue–Sat 05:05 and 06:05 |
| U.S. stocks | `us-daily-report.yml` | Tue–Sat 05:30 and 06:30 |

U.S. jobs fire at both possible Korea times; the script dispatches only when it
is within an hour after the close in New York time, so exactly one goes through
whether or not daylight saving time is in effect. Results are logged to
`~/Library/Logs/stock-report-dispatch.log`.

An external cron service (e.g. cron-job.org) sending the same `POST` to
`https://api.github.com/repos/<owner>/stock-report/actions/workflows/<workflow>/dispatches`
with body `{"ref":"main","inputs":{"session":"korea"|"us"}}` works as an
alternative if the Mac is not always on.

### Backup GitHub schedules

| Workflow | Cron (UTC) |
|---|---|
| `asset-report.yml` | `37 6 * * 1-5`, `7 20 * * 1-5`, `7 21 * * 1-5` |
| `daily-report.yml` | `7 7 * * 1-5` |
| `us-daily-report.yml` | `37 20 * * 1-5`, `37 21 * * 1-5` |

Before sending, `report_gate.py` checks each run:

- A backup scheduled run is skipped if it starts outside the 2 hours after the
  session's close (15:30 Seoul / 16:00 New York, local time) or on a weekend.
  The two U.S. crons cover daylight and standard time; the off-season one falls
  outside the window or is deduplicated.
- A `korea` / `us` run is skipped if another run of the same workflow already
  sent that session's report today, so the external cron and backup never
  double-send. If that lookup fails, the report is sent anyway.
- Manual runs (`session: manual`) always send.

The crons in `report_gate.py` (`WORKFLOWS`) must match the workflow files; a
unit test enforces this. The schedules are weekdays, not exchange-holiday
calendars, so on a market holiday the latest available quote may be from the
prior trading session. Scheduled workflows run from the repository's default
branch. To test, use **Actions → <workflow> → Run workflow**.
