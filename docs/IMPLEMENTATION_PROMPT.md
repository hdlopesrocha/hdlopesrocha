# OpenCode Prompt: Always-Up-to-Date Logarithmic GitHub Contribution Heatmap

Copy the prompt below into OpenCode while working in the target repository.
OpenCode will inspect the repository and adapt the implementation automatically.
Replace `<OWNER>/<REPO>` if you want to provide the repository explicitly, or
tell OpenCode to detect it from `git remote -v`.

````text
Implement an always-up-to-date logarithmic GitHub contribution heatmap (plus an hourly commit activity heatmap) in the current repository.

Repository: detect the GitHub owner/repo from git remote or use <OWNER>/<REPO> if provided.
Default branch: detect it from git/origin (assume main if unknown).

Do not just write a proposal. Inspect the repository, implement the complete solution, test it, and integrate it into the existing project without breaking or removing existing functionality.

1. INSPECT FIRST
- Inspect repository structure, README, existing GitHub Actions workflows, scripts, dependencies, and whether GitHub Pages is configured.
- Preserve existing README content/presentation and existing workflows.
- Choose the simplest reliable architecture. Prefer minimal dependencies (Python standard library if practical).

2. AUTOMATIC UPDATES
Create a GitHub Actions workflow that regenerates and publishes the heatmaps whenever a commit is pushed to the default branch.
Required triggers:
- push to the default branch
- workflow_dispatch (manual)
Optional: a daily schedule as fallback, but normal updates must not depend on scheduling.

Workflow requirements:
- Run tests before publishing.
- Fetch the latest GitHub contribution data and commit timestamps.
- Generate the SVGs and dashboard, and publish them to a dedicated output branch (default name: output). Do not commit generated artifacts to the default branch.
- Avoid infinite workflow loops (trigger only on pushes to the default branch; a GitHub-token push does not retrigger workflows).
- Use minimal permissions (contents: write only if needed).
- Configure concurrency so overlapping runs cannot publish stale results; explain why the chosen cancel-in-progress/serialization setting is safe.
- Never expose tokens/secrets in logs or files.
- Use GitHub-provided tokens by default; support an optional Actions secret (e.g. CONTRIBUTIONS_TOKEN) for private contribution/repository data.
- On API failure, do not publish partial or incomplete output; leave the previous published result intact.

3. DAILY CONTRIBUTION DATA
- Use the GitHub GraphQL API and inspect contributionsCollection / contributionCalendar structures.
- Retrieve accurate daily contribution counts (date, contributionCount, contributionLevel, weekday) and aggregate totals for categories exposed by GitHub: commits, pull requests, issues, code reviews, and restricted/private contributions.
- Important schema pitfall: totalContributions exists on contributionCalendar, NOT on contributionsCollection. Do not query contributionsCollection.totalContributions.
- Also retrieve commitContributionsByRepository(maxRepositories: 100) { repository { nameWithOwner } } for the hourly commit heatmap.
- Do not invent or estimate daily counts.
- Validate API responses strictly: reject GraphQL errors, missing/null user/collection/calendar/weeks/days, malformed fields, duplicate days, weekday/date mismatches, negative/non-integer counts, malformed repositories, and calendar totals that do not match the sum of daily counts.
- Handle retries, network failures, HTTP 401/403/429/5xx, GraphQL rate-limit errors, and long rate-limit waits gracefully with bounded backoff and clear errors.

4. HOURLY COMMIT DATA
- GitHub's contribution calendar only exposes daily totals; never fabricate hourly splits of daily contributions.
- Build the hourly heatmap from real commit timestamps: use the repositories returned by commitContributionsByRepository and fetch commits with the GitHub REST commits API filtered by author login and the requested date range (paginate, 100 per page, follow Link rel="next").
- Parse commit author timestamps (fallback to committer timestamp only if needed), convert to UTC, aggregate counts into UTC hour buckets, deduplicate commits per repository, and ignore commits outside the requested range.
- Skip empty repositories (HTTP 409); fail clearly on auth/access/rate-limit/malformed-response errors so incomplete hourly data is not published.
- Clearly label hourly cells as commits only (not pull requests, issues, or reviews), and document that private repositories require a PAT with access (classic: read:user plus repo; fine-grained: read access to those repositories).
- Add data.json fields for commit_repositories and hourly_commits (e.g. [{"hour":"2026-01-01T15:00:00Z","count":2}]), strictly validated and deterministically sorted.
- Respect pagination/rate limits and keep workflow runtime reasonable.

5. LOGARITHMIC HEATMAP
Use logarithmic normalization:
  I(c) = log(1 + c) / log(1 + c_max)
- Handle c = 0 safely.
- Handle all-zero datasets without division by zero.
- Make the number of intensity levels configurable (include level 0/empty as a distinct level).
- Keep zero contributions visually distinct from all positive days.
- Ensure low positive counts are distinguishable even when one day is huge.
- Ensure c_max maps to the strongest level and levels increase monotonically.
- Use visually consistent colors without excessive saturation.
- Support light and dark themes where possible (prefers-color-scheme in SVGs and a theme switcher in the dashboard).

6. STATIC SVG REQUIREMENTS
Generate deterministic standalone SVGs (identical input data + configuration must produce byte-identical output; include no timestamps or random IDs):
A. Yearly daily contribution SVG (e.g. heatmap.svg):
- Familiar GitHub calendar layout (weeks as columns, weekdays as rows).
- Month labels and weekday labels where appropriate.
- Logarithmic intensity colors, legend explaining intensity levels.
- Clean, compact design that scales in a GitHub profile README.
- Accessible metadata: role="img", <title>, <desc>, per-day titles/attributes where useful.
- Light/dark support via prefers-color-scheme.

B. 90-day hourly commit SVG (e.g. hourly-90d.svg):
- Last 90 days, 24 UTC hour cells per day column (days are columns, hours 00-23 are rows).
- Cells stretch horizontally across the compact SVG width so the selected interval fits without scrolling.
- Month/day labels, hour labels (00:00, 06:00, 12:00, 18:00), logarithmic legend with UTC note.
- Accessible metadata and per-cell titles with date, hour, UTC, and commit count.
- Uses the same configurable levels/colors and logarithmic normalization with c_max within the displayed 90-day window.

Do not manually edit generated SVG files.

7. README INTEGRATION
- Add the yearly SVG to the existing profile README with an image reference to the published branch, e.g.:
  ![Logarithmic GitHub contribution heatmap](https://raw.githubusercontent.com/<OWNER>/<REPO>/output/heatmap.svg)
- Also add the 90-day hourly SVG image:
  ![Hourly GitHub commit heatmap for the last 90 days](https://raw.githubusercontent.com/<OWNER>/<REPO>/output/hourly-90d.svg)
- Make sure URLs exactly match owner/repo, branch, and filenames used by publishing.
- Preserve all existing README content and formatting.
- Optionally add a small link to the interactive dashboard.

8. INTERACTIVE GITHUB PAGES DASHBOARD
Publish a self-contained HTML dashboard alongside the SVGs using the same data and logarithmic normalization.
- Note: GitHub renders README SVGs as <img>; scripts, iframes, event handlers, and hover interactions are disabled there, so true hover interactivity requires the GitHub Pages dashboard (or another hosted page). Do not rely on SVG <script> for README interactivity.
- Daily heatmap: one year of activity, responsive, no horizontal scrollbar, with hover/focus tooltips showing exact counts and normalized intensity.
- Hourly heatmap: 24 UTC hour cells per day column, with an interval selector (24h/7d/30d/90d/1y); cells stretch to fit the selected interval without a horizontal scrollbar; show month/day + hour labels, UTC caption, and hover/focus tooltips with exact commit counts.
- Global logarithmic/linear intensity toggle applied to both heatmaps.
- Auto/Light/Dark themes; legends and scale notes update when the visualization changes.
- Do not fabricate per-day/hourly category breakdowns if the API only provides period totals; show aggregate category totals accurately.
- Document how to enable GitHub Pages from the output branch (Deploy from branch -> output -> / root).
- Make the dashboard deterministic and free of external scripts/fonts/network requests.

9. PERFORMANCE AND RELIABILITY
- Minimize dependencies and API requests (one GraphQL request; reuse fetched graph data; paginate commit requests efficiently).
- Validate and generate everything in memory before writing/publishing; write outputs atomically.
- Handle missing/incomplete responses and API failures without publishing partial visualizations.
- Ensure concurrent runs cannot overwrite newer data with older results.
- Provide useful workflow logs and step summaries, and avoid logging secrets.
- Publish these artifacts to the output branch: heatmap.svg, hourly-90d.svg, data.json, index.html, .nojekyll.

10. TESTS
Add automated tests for at least:
- Logarithmic normalization formula, zero counts, all-zero datasets, very high counts.
- Level quantization boundaries, configurable levels, monotonic/consistent color mapping.
- Daily calendar layout, weekday rows, month labels, and date positioning.
- Daily SVG generation validity, determinism, accessibility, legend, and theme colors.
- Hourly SVG: 90 days x 24 cells, UTC buckets, c_max restricted to the 90-day window, stretching within width, labels/legend, determinism, all-zero handling, custom levels/colors.
- Hourly commit fetching: pagination, timestamp/timezone conversion, aggregation, dedupe, 409 empty repos, retries, rate limits, auth errors, malformed payloads, no token logging.
- Invalid/incomplete GraphQL responses and data files (including repositories and hourly buckets).
- CLI failure behavior ensuring no partial outputs are published.
- Dashboard payload/escaping, hourly controls/data, no range selector on daily heatmap, self-contained HTML.
Use representative offline/synthetic contribution and hourly data so tests do not require live API access.

11. DOCUMENTATION
Document:
- How automatic updates work and workflow triggers.
- Required GitHub Actions permissions and concurrency behavior.
- Authentication setup, including optional secret name and token scopes for private daily contributions and private repository commits.
- How the output branch is created/updated and why it avoids loops.
- How to manually trigger an update and run generation locally.
- How to change intensity levels and light/dark colors (applies to both SVGs and dashboard).
- How to enable GitHub Pages for the dashboard.
- How the hourly data is sourced (commit timestamps only, UTC, repositories limit, private access) and its limitations.
- Troubleshooting for API auth/rate-limit/validation errors, commit API 404/rate limits, publishing failures, stale README images, missing private contributions, Pages 404s, and static SVG interactivity limits.

12. FINAL VERIFICATION
Before finishing:
- Run the full test suite.
- Generate sample daily and hourly SVGs using representative offline data and verify valid XML, layout, labels, legends, and logarithmic level distribution.
- Verify workflow YAML triggers, permissions, concurrency, and secret handling.
- Verify README image URLs match the publishing architecture.
- Verify the publish script includes hourly-90d.svg and works against a local bare git remote if possible.
- Summarize created/modified files and list any GitHub repository settings or secrets the user still needs to configure.

Most important requirement: whenever a new commit is pushed to the default branch, the daily and hourly heatmaps must automatically regenerate and publish updated visualizations visible directly on the profile README, with the interactive dashboard available via GitHub Pages.
````
