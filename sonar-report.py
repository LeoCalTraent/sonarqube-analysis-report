# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "requests",
# ]
# ///
"""
sonar-report.py — SonarQube / SonarCloud Issues → Markdown Report
==================================================================

SYNOPSIS
  uv run sonar-report.py --url URL --project KEY --token TOKEN [OPTIONS]

QUICKSTART
  uv run sonar-report.py \\
    --url https://sonarcloud.io \\
    --project your-project_123 \\
    --token squ_xxxxxxxxxxxxxxxxxxxx

AUTHENTICATION
  Generate a *User token* at: My Account → Security → Generate Tokens

FINDING YOUR PROJECT KEY
  SonarCloud :  Project main page → Project Information button (upper right)

OPTIONS
  --url URL           Base URL of the SonarQube/SonarCloud instance.
                      Env: SONAR_URL

  --project KEY       Project key (not the display name, not the repo name).
                      Env: SONAR_PROJECT_KEY

  --token TOKEN       User token for authentication.
                      Env: SONAR_TOKEN

  --branch NAME       Fetch issues from a specific branch instead of the
                      project's default (main/master) branch.
                      Use this when the analysis was run on a named branch.
                      Env: SONAR_BRANCH

  --include-prs       Also fetch issues from all open pull requests.
                      PR issues are stored separately from branch issues in
                      SonarQube; without this flag they are invisible.
                      Use this when analyses were triggered by PRs/MRs.

  --since YYYY-MM-DD  Filter issues by first-detection date (i.e. when the
                      issue first appeared, NOT when any particular analysis
                      ran). Omit to get every open issue regardless of age.
                      Default: 2025-01-01

  --output FILE       Path for the output Markdown file.
                      Default: sonarqube_report.md

COMMON SCENARIOS
  All open issues on main branch:
    uv run sonar-report.py --url ... --project ... --token ...

  Issues first detected in 2025:
    uv run sonar-report.py ... --since 2025-01-01

  Issues on a non-default branch:
    uv run sonar-report.py ... --branch develop

  Include issues found only in open PRs (e.g. pre-merge analyses):
    uv run sonar-report.py ... --include-prs

  All of the above combined:
    uv run sonar-report.py ... --branch develop --include-prs --since 2025-01-01

OUTPUT FORMAT
  A Markdown file containing:
    - Project metadata header
    - Summary tables: by severity, by type, by status
    - Full issue list grouped by severity (BLOCKER → INFO), with columns:
      Key | Type | Component | Line | Message | Status | Author | PR
    Issues from pull requests are tagged with their PR number.

ENVIRONMENT VARIABLES
  SONAR_URL           → --url
  SONAR_PROJECT_KEY   → --project
  SONAR_TOKEN         → --token
  SONAR_BRANCH        → --branch
"""

import base64
import os
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from collections import defaultdict
from datetime import datetime, timedelta

import requests


def parse_args():
    parser = ArgumentParser(
        description=__doc__,
        formatter_class=RawDescriptionHelpFormatter,
    )
    parser.add_argument("--url", default=os.getenv("SONAR_URL", "http://localhost:9000"), metavar="URL")
    parser.add_argument("--project", default=os.getenv("SONAR_PROJECT_KEY", ""), metavar="your-project_123")
    parser.add_argument("--token", default=os.getenv("SONAR_TOKEN", ""), metavar="TOKEN")
    parser.add_argument("--branch", default=os.getenv("SONAR_BRANCH", ""), metavar="NAME",
                        help="Branch name (default: project main branch)")
    parser.add_argument("--include-prs", action="store_true",
                        help="Also fetch issues from all open pull requests")
    parser.add_argument("--output", default="sonarqube_report.md", metavar="FILE",
                        help="Output Markdown file (default: sonarqube_report.md)")
    parser.add_argument("--since", default="2025-01-01", metavar="YYYY-MM-DD",
                        help="Only include issues first detected on or after this date (default: 2025-01-01)")
    return parser.parse_args()


def fetch_all_issues(api_url: str, headers: dict, project_key: str, since: str, branch: str = "") -> list[dict]:
    page_size = 500
    start_date = datetime.strptime(since, "%Y-%m-%d")
    end_date = datetime.now()
    delta = timedelta(days=30)
    current = start_date
    all_issues: list[dict] = []

    while current < end_date:
        next_date = min(current + delta, end_date)
        print(
            f"  Fetching {current.strftime('%Y-%m-%d')} → {next_date.strftime('%Y-%m-%d')} ...",
            end="",
            flush=True,
        )

        params = {
            "componentKeys": project_key,
            "createdAfter": current.strftime("%Y-%m-%d"),
            "createdBefore": next_date.strftime("%Y-%m-%d"),
            "ps": page_size,
            "p": 1,
        }
        if branch:
            params["branch"] = branch

        batch: list[dict] = []
        while True:
            try:
                resp = requests.get(api_url, headers=headers, params=params, timeout=30)
            except requests.exceptions.Timeout:
                print("\n  ERROR: Connection timed out.")
                sys.exit(1)
            except requests.exceptions.ConnectionError:
                print("\n  ERROR: Cannot connect. Check --url.")
                sys.exit(1)

            if resp.status_code == 401:
                print("\n  ERROR: Authentication failed. Check --token.")
                sys.exit(1)
            if resp.status_code == 403:
                print("\n  ERROR: Access denied. Check project permissions.")
                sys.exit(1)
            if resp.status_code == 404:
                print("\n  ERROR: Project not found. Check --project and --url.")
                sys.exit(1)
            if resp.status_code != 200:
                print(f"\n  ERROR: HTTP {resp.status_code}: {resp.text[:200]}")
                sys.exit(1)

            data = resp.json()
            issues = data.get("issues", [])
            batch.extend(issues)

            if len(issues) < page_size:
                break
            params["p"] += 1

        print(f" {len(batch)} issues")
        all_issues.extend(batch)
        current = next_date

    return all_issues


def fetch_open_prs(base_url: str, headers: dict, project_key: str) -> list[dict]:
    url = base_url.rstrip("/") + "/api/project_pull_requests/list"
    try:
        resp = requests.get(url, headers=headers, params={"project": project_key}, timeout=30)
    except requests.exceptions.ConnectionError:
        print("\n  ERROR: Cannot connect. Check --url.")
        sys.exit(1)
    if resp.status_code != 200:
        print(f"  WARNING: Could not list pull requests (HTTP {resp.status_code}) — skipping PR issues.")
        return []
    return resp.json().get("pullRequests", [])


def fetch_pr_issues(api_url: str, headers: dict, project_key: str, pr_key: str) -> list[dict]:
    page_size = 500
    params: dict = {"componentKeys": project_key, "pullRequest": pr_key, "ps": page_size, "p": 1}
    issues: list[dict] = []
    while True:
        resp = requests.get(api_url, headers=headers, params=params, timeout=30)
        if resp.status_code != 200:
            break
        data = resp.json().get("issues", [])
        issues.extend(data)
        if len(data) < page_size:
            break
        params["p"] += 1
    for issue in issues:
        issue["_pr"] = pr_key
    return issues


SEVERITY_ORDER = ["BLOCKER", "CRITICAL", "MAJOR", "MINOR", "INFO"]
SEVERITY_EMOJI = {
    "BLOCKER": "🔴",
    "CRITICAL": "🟠",
    "MAJOR": "🟡",
    "MINOR": "🔵",
    "INFO": "⚪",
}


def escape_md(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def build_report(issues: list[dict], project_key: str, since: str) -> str:
    lines: list[str] = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines.append("# SonarQube Issues Report")
    lines.append("")
    lines.append(f"**Project:** `{project_key}`  ")
    lines.append(f"**Generated:** {now}  ")
    lines.append(f"**Date range:** {since} → {datetime.now().strftime('%Y-%m-%d')}  ")
    lines.append(f"**Total issues:** {len(issues)}")
    lines.append("")

    by_severity: dict[str, list[dict]] = defaultdict(list)
    by_type: dict[str, list[dict]] = defaultdict(list)
    by_status: dict[str, int] = defaultdict(int)

    for issue in issues:
        by_severity[issue.get("severity", "UNKNOWN")].append(issue)
        by_type[issue.get("type", "UNKNOWN")].append(issue)
        by_status[issue.get("status", "UNKNOWN")] += 1

    lines.append("## Summary")
    lines.append("")
    lines.append("### By Severity")
    lines.append("")
    lines.append("| Severity | Count |")
    lines.append("|----------|------:|")
    for sev in SEVERITY_ORDER:
        count = len(by_severity.get(sev, []))
        if count:
            lines.append(f"| {SEVERITY_EMOJI.get(sev, '')} {sev} | {count} |")
    lines.append("")

    lines.append("### By Type")
    lines.append("")
    lines.append("| Type | Count |")
    lines.append("|------|------:|")
    for itype, items in sorted(by_type.items(), key=lambda x: -len(x[1])):
        lines.append(f"| {itype} | {len(items)} |")
    lines.append("")

    lines.append("### By Status")
    lines.append("")
    lines.append("| Status | Count |")
    lines.append("|--------|------:|")
    for status, count in sorted(by_status.items(), key=lambda x: -x[1]):
        lines.append(f"| {status} | {count} |")
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## Issues")
    lines.append("")

    for sev in SEVERITY_ORDER:
        group = by_severity.get(sev, [])
        if not group:
            continue

        lines.append(f"### {SEVERITY_EMOJI.get(sev, '')} {sev} ({len(group)})")
        lines.append("")
        lines.append("| Key | Type | Component | Line | Message | Status | Author | PR |")
        lines.append("|-----|------|-----------|-----:|---------|--------|--------|----|")

        for issue in group:
            key = escape_md(issue.get("key", ""))
            itype = escape_md(issue.get("type", ""))
            component = escape_md(issue.get("component", "").split(":")[-1])
            line = issue.get("line", "")
            message = escape_md(issue.get("message", ""))[:120]
            status = escape_md(issue.get("status", ""))
            author = escape_md(issue.get("author", ""))
            pr_tag = f"`PR#{escape_md(issue.get('_pr', ''))}`" if issue.get("_pr") else ""
            lines.append(f"| `{key}` | {itype} | `{component}` | {line} | {message} | {status} | {author} | {pr_tag} |")

        lines.append("")

    return "\n".join(lines)


def main():
    args = parse_args()

    if not args.project or not args.token:
        print("ERROR: --project and --token (or SONAR_PROJECT_KEY / SONAR_TOKEN env vars) are required.")
        sys.exit(1)

    api_url = args.url.rstrip("/") + "/api/issues/search"
    auth = base64.b64encode(f"{args.token}:".encode()).decode()
    headers = {"Authorization": f"Basic {auth}"}

    print(f"Project : {args.project}")
    print(f"API     : {api_url}")
    print(f"Output  : {args.output}")
    print()

    issues = fetch_all_issues(api_url, headers, args.project, args.since, args.branch)

    if args.include_prs:
        prs = fetch_open_prs(args.url, headers, args.project)
        if prs:
            print(f"  Found {len(prs)} open PR(s): {', '.join(pr['key'] for pr in prs)}")
            for pr in prs:
                pr_key = pr["key"]
                pr_title = pr.get("title", pr_key)
                print(f"  Fetching PR #{pr_key} ({pr_title}) ...", end="", flush=True)
                pr_issues = fetch_pr_issues(api_url, headers, args.project, pr_key)
                print(f" {len(pr_issues)} issues")
                issues.extend(pr_issues)
        else:
            print("  No open pull requests found.")

    print(f"\nTotal fetched: {len(issues)} issues")

    if not issues:
        print("No issues found — nothing to report.")
        sys.exit(0)

    report = build_report(issues, args.project, args.since)

    with open(args.output, "w", encoding="utf-8") as f:
        f.write(report)

    print(f"Report written to: {args.output}")


if __name__ == "__main__":
    main()
