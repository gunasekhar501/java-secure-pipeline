# Branch Protection Configuration

Apply these settings to `main` and `develop` via GitHub → Settings → Branches.

## Required status checks (must all pass before merge)

- `Build & Unit Tests`
- `Code Quality Gate`
- `OWASP Dependency Check`
- `Container Vulnerability Scan`
- `SonarQube Gate`
- `CodeQL SAST`
- `All Quality & Security Gates`

## Settings

| Setting | Value |
|---|---|
| Require status checks to pass | ✅ |
| Require branches to be up to date | ✅ |
| Require pull request reviews | ✅ (min 1) |
| Require review from Code Owners | ✅ |
| Dismiss stale reviews on new push | ✅ |
| Restrict who can push to matching branches | platform-team, security-team |
| Allow force pushes | ❌ |
| Allow deletions | ❌ |
| Require linear history | ✅ |
| Require signed commits | ✅ |

## SonarQube Quality Gate: "Enterprise Gate"

Create this gate in SonarQube → Quality Gates → Create:

| Metric | Operator | Threshold |
|---|---|---|
| Coverage | < | 80% |
| Duplicated Lines | > | 3% |
| Reliability Rating | > | A |
| Security Rating | > | A |
| Maintainability Rating | > | A |
| New Critical Issues | > | 0 |
| New Blocker Issues | > | 0 |
| Security Hotspots Reviewed | < | 100% |

## Required GitHub Secrets

| Secret | Description |
|---|---|
| `SONAR_TOKEN` | SonarQube authentication token |
| `SONAR_HOST_URL` | SonarQube server URL |
| `NVD_API_KEY` | NVD API key (https://nvd.nist.gov/developers/request-an-api-key) |
| `SLACK_SECURITY_WEBHOOK` | Slack webhook for security alert notifications |
