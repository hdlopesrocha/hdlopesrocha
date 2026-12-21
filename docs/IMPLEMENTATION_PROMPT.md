# OpenCode Prompt: Always-Up-to-Date Logarithmic GitHub Contribution Heatmap

Copy the prompt below into OpenCode while working in the target repository.
OpenCode will inspect the repository and adapt the implementation automatically.
Replace `<OWNER>/<REPO>` if you want to provide the repository explicitly, or
tell OpenCode to detect it from `git remote -v`.

````text
Implement an always-up-to-date logarithmic GitHub contribution heatmap in the current repository.

Repository: detect the GitHub owner/repo from git remote or use <OWNER>/<REPO> if provided.
Default branch: detect it from git/origin (assume main if unknown).

Do not just write a proposal. Inspect the repository, implement the complete solution, test it, and integrate it into the existing project without breaking or removing existing functionality.

1. INSPECT FIRST
- Inspect repository structure, README, existing GitHub Actions workflows, scripts, dependencies, and whether GitHub Pages is configured.
- Preserve existing README content/presentation and existing workflows.
- Choose the simplest reliable architecture. Prefer minimal dependencies (Python standard library if practical).

2. AUTOMATIC UPDATES
Create a GitHub Actions workflow that regenerates and publishes the heatmap whenever a commit is pushed to the default branch.
Required triggers:
- push to the default branch
- workflow_dispatch (manual)
Optional: a daily schedule as fallback, but normal updates must not depend on scheduling.

Workflow requirements:
- Run tests before publishing.
- Fetch the latest GitHub contribution data.
- Generate the SVG and publish it to a dedicated output branch (default name: output, e.g. output/heatmap.svg). Do not commit generated artifacts to the default branch.
- Avoid infinite workflow loops.
- Use minimal permissions (contents: write only if needed).
- Configure concurrency so overlapping runs cannot publish stale results; explain why the chosen cancel-in-progress/serialization setting is safe.
- Never expose tokens/secrets in logs or files.
- Use the GitHub-provided token by default; support an optional secret (e.g. CONTRIBUTIONS_TOKEN) for private contribution data.
- On API failure, do not publish partial or incomplete output; leave the previous published result intact.

3. CONTRIBUTION DATA
- Use the GitHub GraphQL API and inspect contributionsCollection / contributionCalendar structures.
- Retrieve accurate daily contribution counts (date, contributionCount, contributionLevel, weekday) and aggregate totals for categories exposed by GitHub: commits, pull requests, issues, code reviews, and restricted/private contributions.
- Do not invent or estimate daily counts.
- Validate API responses strictly: reject GraphQL errors, missing/null user/collection/calendar/weeks/days, malformed fields, duplicate days, weekday/date mismatches, negative/non-integer counts, and totals that do not match the sum of daily counts.
- Handle private contributions via an optional Actions secret and document required token permissions/profile settings.
- Handle retries, network failures, HTTP 401/403/429/5xx, GraphQL rate-limit errors, and long rate-limit waits gracefully with bounded backoff and clear errors.

4. LOGARITHMIC HEATMAP
Use logarithmic normalization:
  I(c) = log(1 + c) / log(1 + c_max)
- Handle c = 0 safely.
- Handle all-zero datasets without division by zero.
- Make the number of intensity levels configurable (include level 0/empty as a distinct level).
- Keep zero contributions visually distinct from all positive days.
- Ensure low positive counts are distinguishable even when one day is huge.
- Ensure c_max maps to the strongest level and levels increase monotonically.
- Use visually consistent colors without excessive saturation.
- Support light and dark themes where possible (e.g. prefers-color-scheme in SVG and a theme switcher in any dashboard).

5. SVG REQUIREMENTS
Generate a deterministic standalone SVG:
- Familiar GitHub calendar layout (weeks as columns, weekdays as rows).
- Month labels and weekday labels where appropriate.
- Logarithmic intensity colors.
- Legend explaining intensity levels.
- Clean, compact design that scales in a GitHub profile README.
- Accessible metadata: role="img", <title>, <desc>, per-day titles/attributes where useful.
- Identical input data + configuration must produce byte-identical output; include no timestamps/random IDs.
- Do not manually edit generated SVG files.

6. README INTEGRATION
- Add the generated heatmap to the existing profile README with an image reference to the published branch, e.g.:
  ![Logarithmic GitHub contribution heatmap](https://raw.githubusercontent.com/<OWNER>/<REPO>/output/heatmap.svg)
- Make sure the URL exactly matches the owner/repo, branch, and filename used by publishing.
- Preserve all existing README content and formatting.
- Optionally add a small link to an interactive dashboard if implemented.

7. OPTIONAL INTERACTIVE GITHUB PAGES DASHBOARD
Implement only if it does not compromise reliability of automatic updates:
- Publish a self-contained HTML dashboard alongside the SVG using the same data and logarithmic normalization.
- Include log/linear scale toggle, hover/focus exact daily counts, 30/90/365/all-available range filters, category totals where GitHub actually supports them, light/dark themes, and an updating legend.
- Do not fabricate per-day category breakdowns if the API only provides period totals.
- Document how to enable GitHub Pages from the output branch if the dashboard is included.

8. PERFORMANCE AND RELIABILITY
- Minimize dependencies and API requests (reuse one fetched payload for SVG/data/dashboard).
- Validate and generate everything in memory before writing/publishing; write outputs atomically.
- Handle missing/incomplete responses and API failures without publishing partial visualizations.
- Ensure concurrent runs cannot overwrite newer data with older results.
- Provide useful workflow logs and avoid logging secrets.

9. TESTS
Add automated tests for at least:
- Logarithmic normalization formula.
- Zero counts and all-zero datasets.
- Very high contribution counts.
- Level quantization boundaries and configurable levels.
- Monotonic/consistent color mapping.
- Calendar layout, weekday rows, month labels, and date positioning.
- SVG generation validity, determinism, accessibility, legend, and theme colors.
- Invalid/incomplete GraphQL responses and data files.
- API retry, rate-limit, auth-error, and malformed-JSON handling.
- CLI failure behavior ensuring no partial outputs are published.
- Dashboard payload/escaping if the dashboard is implemented.
Use representative offline/synthetic contribution data so tests do not require live API access.

10. DOCUMENTATION
Document:
- How automatic updates work and workflow triggers.
- Required GitHub Actions permissions.
- Authentication setup, including optional secret name and token scopes for private contributions.
- How the output branch is created/updated and why it avoids loops.
- How to manually trigger an update and run generation locally.
- How to change intensity levels and light/dark colors.
- How to enable GitHub Pages for the optional dashboard.
- Troubleshooting for API auth/rate-limit/validation errors, publishing failures, stale README images, missing private contributions, and Pages 404s.

11. FINAL VERIFICATION
Before finishing:
- Run the full test suite.
- Generate a sample SVG using representative offline data and verify valid XML, layout, labels, legend, and logarithmic level distribution.
- Verify workflow YAML triggers, permissions, concurrency, and secret handling.
- Verify the README image URL matches the publishing architecture.
- Verify the publish script against a local bare git remote if possible.
- Summarize created/modified files and list any GitHub repository settings or secrets the user still needs to configure.

Most important requirement: whenever a new commit is pushed to the default branch, the contribution heatmap must automatically regenerate and publish an updated visualization visible directly on the profile README.
````
