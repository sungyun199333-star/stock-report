#!/usr/bin/env python3
"""Decide whether a GitHub Actions run should send its Telegram report.

Reports are triggered on time by an external cron calling workflow_dispatch.
GitHub's own schedules are kept only as a backup because they are often
delayed by hours. This gate:

- skips backup scheduled runs that start outside a window after market close,
- skips a session that another run of the same workflow already sent today,
- always lets manual runs through.

Run as a workflow step: `python report_gate.py` writes `send` and `session`
to $GITHUB_OUTPUT.
"""

import json
import os
import sys
import urllib.parse
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from stock_report import fetch

SEOUL = ZoneInfo("Asia/Seoul")
US_EASTERN = ZoneInfo("America/New_York")
SESSION_CLOSE = {"korea": (SEOUL, time(15, 30)), "us": (US_EASTERN, time(16, 0))}
# A backup run that starts later than this after the close is skipped as stale.
SCHEDULE_GRACE = timedelta(hours=2)

# Per workflow: backup cron -> session, run-name prefix, and the send step name.
# Keep these in sync with .github/workflows/*.yml.
WORKFLOWS = {
    "asset-report.yml": {
        "title": "Asset report",
        "send_step": "Send daily asset report",
        "schedules": {
            "37 6 * * 1-5": "korea",
            "7 20 * * 1-5": "us",
            "7 21 * * 1-5": "us",
        },
    },
    "daily-report.yml": {
        "title": "Korea stock report",
        "send_step": "Send daily report",
        "schedules": {"7 7 * * 1-5": "korea"},
    },
    "us-daily-report.yml": {
        "title": "US stock report",
        "send_step": "Send US report",
        "schedules": {
            "37 20 * * 1-5": "us",
            "37 21 * * 1-5": "us",
        },
    },
}


def resolve_session(workflow, event_name, schedule="", requested=""):
    if event_name == "schedule":
        return WORKFLOWS[workflow]["schedules"].get(schedule)
    requested = (requested or "manual").strip().lower()
    allowed = {"manual", *WORKFLOWS[workflow]["schedules"].values()}
    return requested if requested in allowed else None


def session_close_utc(session, now_utc):
    zone, close_time = SESSION_CLOSE[session]
    local_date = now_utc.astimezone(zone).date()
    return datetime.combine(local_date, close_time, tzinfo=zone).astimezone(timezone.utc)


def is_within_close_window(session, now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    zone, _close_time = SESSION_CLOSE[session]
    if now_utc.astimezone(zone).weekday() >= 5:
        return False
    elapsed = now_utc - session_close_utc(session, now_utc)
    return timedelta(0) <= elapsed <= SCHEDULE_GRACE


def run_title(workflow, session):
    return f"{WORKFLOWS[workflow]['title']} {session}"


def github_api(path):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
    }
    api_url = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    return json.loads(fetch(f"{api_url}{path}", headers))


def already_sent_today(workflow, session, now_utc=None):
    """Return True if another run of this workflow already sent the session today."""
    now_utc = now_utc or datetime.now(timezone.utc)
    zone, _close_time = SESSION_CLOSE[session]
    local_midnight = datetime.combine(
        now_utc.astimezone(zone).date(), time(0), tzinfo=zone
    ).astimezone(timezone.utc)
    repo = os.environ["GITHUB_REPOSITORY"]
    current_run = int(os.environ.get("GITHUB_RUN_ID", "0"))
    send_step = WORKFLOWS[workflow]["send_step"]
    title = run_title(workflow, session)
    query = urllib.parse.urlencode({
        "created": f">={local_midnight.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        "per_page": 50,
    })
    runs = github_api(f"/repos/{repo}/actions/workflows/{workflow}/runs?{query}")
    for run in runs["workflow_runs"]:
        if run["id"] == current_run or run.get("display_title") != title:
            continue
        jobs = github_api(f"/repos/{repo}/actions/runs/{run['id']}/jobs")["jobs"]
        for job in jobs:
            for step in job.get("steps", []):
                if step["name"] == send_step and step.get("conclusion") == "success":
                    return True
    return False


def decide(workflow, event_name, schedule, requested, now_utc=None):
    """Return (session, reason); session is None when the report should be skipped."""
    session = resolve_session(workflow, event_name, schedule, requested)
    if session is None:
        return None, f"알 수 없는 세션입니다: {schedule or requested}"
    if session == "manual":
        return session, "수동 실행"
    if event_name == "schedule" and not is_within_close_window(session, now_utc):
        return None, "백업 예약 실행이 장 마감 후 허용 시간 밖에서 시작되어 건너뜁니다."
    try:
        sent = already_sent_today(workflow, session, now_utc)
    except (RuntimeError, KeyError, ValueError) as exc:
        # Missing a report is worse than a rare duplicate, so send on lookup failure.
        print(f"중복 전송 확인 실패, 전송을 계속합니다: {exc}", file=sys.stderr)
        sent = False
    if sent:
        return None, "오늘 이 세션의 리포트가 이미 전송되었습니다."
    return session, "전송"


def current_workflow():
    # e.g. owner/repo/.github/workflows/asset-report.yml@refs/heads/main
    ref = os.environ["GITHUB_WORKFLOW_REF"]
    return ref.split("@", 1)[0].rsplit("/", 1)[-1]


def main():
    session, reason = decide(
        current_workflow(),
        os.environ.get("GITHUB_EVENT_NAME", ""),
        os.environ.get("TRIGGER_SCHEDULE", ""),
        os.environ.get("TRIGGER_SESSION", ""),
    )
    print(f"{session or '-'}: {reason}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"send={'true' if session else 'false'}\n")
        output.write(f"session={session or ''}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
