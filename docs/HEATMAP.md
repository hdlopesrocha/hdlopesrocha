# Logarithmic GitHub Contribution Heatmap

This repository generates a standalone SVG contribution heatmap for
`hdlopesrocha` using logarithmic intensity scaling and publishes it directly
to the `output` branch, where the profile `README.md` references it:

```markdown
![Logarithmic GitHub contribution heatmap](https://raw.githubusercontent.com/hdlopesrocha/hdlopesrocha/output/heatmap.svg)
```

An optional self-contained interactive dashboard (`index.html`) is published
alongside the SVG using the same data and normalization.

## Architecture

- **GitHub Actions workflow** (`.github/workflows/update-heatmap.yml`) runs on
  every push to `main`, on manual `workflow_dispatch`, and once a day as an
  optional fallback for contributions made outside this repository.
- **Fetch**: `python -m heatmap update` makes a single GitHub GraphQL request
  to `contributionsCollection.contributionCalendar` for the owner of the
  repository (`github.repository_owner`, i.e. `hdlopesrocha`).
- **Validate**: the response is validated before anything is written. Missing
  fields, GraphQL errors, duplicate days, non-integer counts, weekday/date
  mismatches, or totals that do not equal the sum of daily counts abort the
  run. The previously published `output` branch is left untouched.
- **Generate** (deterministic — no timestamps or random IDs):
  - `heatmap.svg` — standalone SVG calendar with month/weekday labels, a
    logarithmic color scale, light/dark `prefers-color-scheme` support,
    `<title>`/`<desc>` accessibility metadata, and per-day `<title>` tooltips.
  - `data.json` — canonical validated contribution data (schema version 1).
  - `index.html` — optional single-file interactive dashboard.
  - `.nojekyll` — prevents Jekyll processing when GitHub Pages serves the
    output branch.
- **Publish** (`scripts/publish_output.sh`): creates an orphan `output` branch
  on first use, or commits on top of the existing `output` branch. It writes
  only the generated artifacts and skips pushing when nothing changed. A push
  that only updates `output` does not retrigger the workflow because the
  workflow listens for pushes to `main` only.

## Automatic Updates

The workflow is triggered by:

1. `push` to `main` (the repository's default branch).
2. `workflow_dispatch` (manual run from the Actions tab).
3. `schedule` at `17 4 * * *` UTC — an optional fallback. Normal updates do
   **not** depend on the schedule; you can remove the two `schedule` lines if
   you only want push/manual updates.

Every run executes the unit tests, fetches contributions, generates all
artifacts in memory, then publishes to `output` atomically via a temporary git
worktree. The single fetched payload is reused for `heatmap.svg`, `data.json`
and `index.html`; there is exactly one GraphQL request per run. No stale data
is cached across runs, and a failed run leaves the last good `output` branch
published.

### Permissions

Workflow permissions are minimal:

```yaml
permissions:
  contents: write
```

`contents: write` is required only so the workflow can push the generated
files to the `output` branch. No other permissions, secrets, or third-party
Actions are used.

### Concurrency

```yaml
concurrency:
  group: contribution-heatmap
  cancel-in-progress: false
```

Runs are serialized. If a newer push arrives while a run is active, the active
run finishes first and the newer queued run executes afterwards (GitHub drops
older pending runs), so an older result cannot overwrite a newer one.

## Authentication

By default the workflow uses the GitHub-provided token:

```yaml
CONTRIBUTIONS_TOKEN: ${{ secrets.CONTRIBUTIONS_TOKEN || github.token }}
```

- **Default (`github.token`)**: works with no setup and retrieves the public
  contribution calendar for `hdlopesrocha` via `user(login: "hdlopesrocha")`.
  It does not see private contributions.
- **Private contributions (optional)**: create a personal access token for
  the `hdlopesrocha` account with permission to read the user's contribution
  data. GitHub's GraphQL docs state that private/internal repository
  contributions require the `read:user` scope; for a classic PAT use
  `read:user` (add `repo` only if your token setup also needs repository
  access). Store it as a repository or organization Actions secret named
  `CONTRIBUTIONS_TOKEN`:
  **Settings → Secrets and variables → Actions → New repository secret**.
  Also enable **Include private contributions on my profile** in GitHub's
  profile contribution settings, otherwise GitHub will not report them.
  Fine-grained PATs must be allowed to read the user profile and the private
  repositories whose contributions should be counted.

The token is passed to Python through an environment variable, sent only in
the `Authorization` header, and never logged. The script reports clear
authentication errors on HTTP 401/403 without echoing the token.

## Data and Logarithmic Scale

The GraphQL query fetches:

- `contributionCalendar.totalContributions` and each week's
  `contributionDays { date contributionCount contributionLevel weekday }`.
- Period totals: `totalCommitContributions`,
  `totalPullRequestContributions`, `totalIssueContributions`,
  `totalPullRequestReviewContributions`, `restrictedContributionsCount`.

The calendar covers the last 365 days ending today (UTC) by default. Daily
counts are exactly the `contributionCount` values returned by GitHub; nothing
is estimated or invented.

> GitHub's GraphQL API exposes contribution **categories** only as totals for
> the requested period, not as a per-day breakdown. The dashboard therefore
> shows per-day total counts (the same values as the SVG) and separate
> category totals for the full period. It does not fabricate daily category
> splits.

Normalization for a day with count `c` and dataset maximum `c_max`:

```
I(c) = log(1 + c) / log(1 + c_max)
```

- `c = 0` (or `c_max = 0`, an all-zero dataset) maps to level `0` and the
  distinct empty color.
- Any positive count maps to at least level `1`, so low activity remains
  visible even when one day is huge.
- `c = c_max` maps to intensity `1.0` and the strongest level.
- Positive intensities are split evenly across levels `1 .. levels-1` using a
  ceiling, so the mapping is deterministic and monotonic.

## Configuration

Edit `config/heatmap.json`:

```json
{
  "levels": 5,
  "cell_size": 11,
  "cell_gap": 3,
  "corner_radius": 2,
  "themes": {
    "light": {
      "background": "#ffffff",
      "text": "#57606a",
      "muted": "#8c959f",
      "empty": "#ebedf0",
      "ramp": ["#9be9a8", "#40c463", "#30a14e", "#216e39"]
    },
    "dark": {
      "background": "#0d1117",
      "text": "#8b949e",
      "muted": "#6e7681",
      "empty": "#21262d",
      "ramp": ["#0e4429", "#006d32", "#26a641", "#39d353"]
    }
  }
}
```

- `levels` is the **total** number of color levels including level 0 (no
  contributions). Allowed range: 2–12.
- Each theme's `ramp` must contain exactly `levels - 1` six-digit hex colors
  ordered from lowest positive level to strongest. `empty` is the level 0
  color. Invalid configurations fail fast with a clear error.
- Change `levels` and the matching `ramp` arrays to change the intensity
  granularity and colors. Both `heatmap.svg` and `index.html` pick up the
  change on the next run, including the legend.
- `cell_size`, `cell_gap`, and `corner_radius` control the SVG geometry.
- The SVG automatically uses the dark palette under
  `@media (prefers-color-scheme: dark)`. The dashboard also offers Auto,
  Light, and Dark theme buttons.

## Publishing and GitHub Pages

- The README image URL points to
  `https://raw.githubusercontent.com/hdlopesrocha/hdlopesrocha/output/heatmap.svg`,
  matching the `output` branch and `heatmap.svg` filename written by
  `scripts/publish_output.sh`.
- GitHub's raw/Camo image caching can delay a refreshed image for a few
  minutes after a successful publish; the underlying branch file updates
  immediately.
- If branch protection prevents the bot from pushing to `output`, allow
  GitHub Actions to write to that branch or remove the protection rule.

### Optional interactive dashboard

`output/index.html` is a fully self-contained dashboard (no external scripts,
fonts, or network requests). It supports:

- logarithmic/linear intensity toggle;
- one year of daily activity rendered responsively to fit the viewport without horizontal scrolling;
- hover/focus tooltip with exact daily counts and normalized intensity;
- Auto/Light/Dark themes;
- a legend and scale note that update with the visualization;
- aggregate contribution category totals for the full period.

To make the README link work, enable GitHub Pages once:

1. Repository **Settings → Pages**.
2. **Build and deployment → Source**: **Deploy from a branch**.
3. **Branch**: `output` / **Folder**: `/ (root)`.
4. Save. The dashboard will be served at
   `https://hdlopesrocha.github.io/hdlopesrocha/`.

If you do not want the dashboard, remove or comment out the interactive
dashboard link in `README.md`; the static SVG does not require Pages.

## Manual Runs and Local Usage

### Trigger from GitHub

**Actions → Update contribution heatmap → Run workflow** (on `main`).

### Run locally

Requires Python 3.12+ (standard library only, no pip dependencies).

```bash
# Live fetch and generation into ./dist
CONTRIBUTIONS_TOKEN=ghp_... python -m heatmap update \
  --user hdlopesrocha \
  --config config/heatmap.json \
  --out-dir dist

# Offline render from a saved data.json
python -m heatmap render \
  --data dist/data.json \
  --config config/heatmap.json \
  --out-dir dist

# Run the test suite
python -m unittest discover -s tests -v
```

`--from YYYY-MM-DD` and `--to YYYY-MM-DD` can override the default 365-day
window for `update`. Output files are built in memory and written atomically,
so an API failure cannot leave half-generated artifacts.

## Troubleshooting

- **HTTP 401 / "No GitHub token supplied"**: set `CONTRIBUTIONS_TOKEN` for
  local runs or verify the Actions secret. In Actions the default
  `github.token` is used automatically when the secret is absent.
- **HTTP 403 forbidden**: check token scopes (`read:user`; `repo` for private
  contributions), and check whether repository branch protection blocks
  `github-actions[bot]` from pushing to `output`.
- **Rate limit**: the client retries transient 5xx, network, and rate-limit
  responses with bounded backoff and waits up to 60 seconds when GitHub
  supplies a reset time. Longer waits fail the run gracefully rather than
  sleeping indefinitely; the previous SVG remains published, and the optional
  daily schedule (or a manual re-run) will refresh later.
- **"GraphQL response contains errors" / validation error**: the workflow
  stops before publishing. Inspect the step log; the response was incomplete
  or GitHub changed its schema. Re-run after fixing or updating the query.
- **Workflow did not run on push**: confirm the push was to the default branch
  `main` and that Actions are enabled for the repository.
- **README image is stale**: check the latest workflow run and open the
  `output` branch to confirm `heatmap.svg` changed; allow a few minutes for
  GitHub's image cache, then hard-refresh.
- **Private contributions missing**: confirm the profile setting includes
  private contributions and that `CONTRIBUTIONS_TOKEN` belongs to
  `hdlopesrocha` and can read those repositories. Aggregate private
  contributions appear under `Restricted` in the dashboard.
- **Dashboard link 404**: enable GitHub Pages from the `output` branch as
  described above.
- **Tests fail before fetch**: the workflow runs tests first; fix the failing
  test locally with `python -m unittest discover -s tests -v`.
