# sonarqube-report-creator

Export SonarQube / SonarCloud issues to a Markdown report. No Excel, no heavy dependencies — just [`uv`](https://docs.astral.sh/uv/) and a single script.

## Requirements

- [uv](https://docs.astral.sh/uv/getting-started/installation/) — `curl -LsSf https://astral.sh/uv/install.sh | sh`
- A SonarQube or SonarCloud **User token** (see below)

## Quickstart

```bash
uv run sonar-report.py \
  --url https://sonarcloud.io \
  --project your-project_123 \
  --token squ_xxxxxxxxxxxxxxxxxxxx
```

Opens `sonarqube_report.md` in the current directory.

## Authentication

Generate a **User token** at **My Account → Security → Generate Tokens**.

> **Do NOT use a Project analysis token.** Those are write-only (for CI/CD) and cannot read issues from the API.

## Finding your project key

| Platform | Where to find it |
|----------|-----------------|
| SonarCloud | Project main page → **Project Information** button (upper right) |
| SonarCloud (alt) | URL: `sonarcloud.io/project/overview?id=<KEY>` or Project Settings → General |
| Self-hosted | Administration → Projects, or the project dashboard URL |

The key is not the display name or the repository name.

## Usage

```
uv run sonar-report.py [OPTIONS]
```

| Option | Env var | Default | Description |
|--------|---------|---------|-------------|
| `--url URL` | `SONAR_URL` | `http://localhost:9000` | Base URL of the SonarQube/SonarCloud instance |
| `--project KEY` | `SONAR_PROJECT_KEY` | *(required)* | Project key |
| `--token TOKEN` | `SONAR_TOKEN` | *(required)* | User token |
| `--branch NAME` | `SONAR_BRANCH` | main branch | Fetch issues from a specific branch |
| `--include-prs` | — | off | Also fetch issues from all open pull requests |
| `--since YYYY-MM-DD` | — | `2025-01-01` | Only include issues first detected on or after this date |
| `--output FILE` | — | `sonarqube_report.md` | Output file path |

All options can also be set via environment variables — useful for CI or `.env` files.

## Common scenarios

**All open issues on the main branch:**
```bash
uv run sonar-report.py --url ... --project ... --token ...
```

**Issues on a non-default branch:**
```bash
uv run sonar-report.py ... --branch develop
```

**Include issues found only in open PRs** (analyses triggered by pull/merge requests):
```bash
uv run sonar-report.py ... --include-prs
```

**Full example — SonarCloud, all branches and PRs, since 2025:**
```bash
uv run sonar-report.py \
  --url https://sonarcloud.io \
  --project my-org_my-repo \
  --token squ_xxxxxxxxxxxxxxxxxxxx \
  --branch main \
  --include-prs \
  --since 2025-01-01 \
  --output report.md
```

## Output format

```
# SonarQube Issues Report

Project / generated date / date range / total count

## Summary
- By Severity   (🔴 BLOCKER → ⚪ INFO)
- By Type       (BUG, VULNERABILITY, CODE_SMELL)
- By Status     (OPEN, CONFIRMED, REOPENED)

## Issues
Grouped by severity, each as a table:
Key | Type | Component | Line | Message | Status | Author | PR
```

Issues fetched from pull request analyses are tagged with their PR number in the last column.

## Troubleshooting

| Symptom | Likely cause |
|---------|-------------|
| 0 issues, no error | Wrong token type (use User token, not Project analysis token) |
| 0 issues, no error | `--since` date is too recent — issues filter by *first detection*, not analysis date |
| Missing issues visible in dashboard | Analysis was on a PR → add `--include-prs` |
| Missing issues visible in dashboard | Analysis was on a non-default branch → add `--branch <name>` |
| HTTP 401 | Token is invalid or expired |
| HTTP 403 | Your account lacks Browse permission on the project |
| HTTP 404 | Wrong project key or URL |
