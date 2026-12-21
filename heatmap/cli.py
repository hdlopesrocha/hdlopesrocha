"""Command line interface for fetching, rendering and writing the heatmap."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping

from .config import ConfigError, HeatmapConfig, load_config
from .dashboard import render_dashboard
from .github import GitHubFetchError, fetch_contributions
from .hourly import fetch_hourly_commits
from .hourly_svg import render_hourly_svg
from .model import (
    ContributionData,
    DataValidationError,
    parse_data_dict,
)
from .svg import render_svg

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = "config/heatmap.json"
DEFAULT_OUT_DIR = "dist"
DEFAULT_USER = "hdlopesrocha"
DATE_RANGE_DAYS = 365


def _parse_cli_date(value: str) -> dt.date:
    try:
        return dt.date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"invalid date {value!r}; expected YYYY-MM-DD"
        ) from exc


def build_outputs(data: ContributionData, config: HeatmapConfig) -> dict[str, str]:
    """Build all generated artifacts in memory before writing anything."""

    data_json = json.dumps(data.to_dict(), ensure_ascii=False, indent=2) + "\n"
    return {
        "heatmap.svg": render_svg(data, config),
        "hourly-90d.svg": render_hourly_svg(data, config, days=90),
        "data.json": data_json,
        "index.html": render_dashboard(data, config),
        ".nojekyll": "",
    }


def write_outputs(out_dir: str | Path, outputs: Mapping[str, str]) -> None:
    """Atomically write generated artifacts into ``out_dir``."""

    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)
    staged: list[tuple[str, Path, Path]] = []
    try:
        for name, content in outputs.items():
            if not name or "/" in name or "\\" in name or name in {".", ".."}:
                raise ValueError(f"Invalid output filename: {name!r}")
            fd, temp_name = tempfile.mkstemp(prefix=f".{name}.", dir=destination)
            temp_path = Path(temp_name)
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            os.chmod(temp_path, 0o644)
            staged.append((name, temp_path, destination / name))
        for _, temp_path, final_path in staged:
            os.replace(temp_path, final_path)
        staged.clear()
    finally:
        for _, temp_path, _ in staged:
            try:
                temp_path.unlink()
            except OSError:
                pass


def _default_user() -> str:
    return (
        os.environ.get("HEATMAP_USER")
        or os.environ.get("GITHUB_REPOSITORY_OWNER")
        or DEFAULT_USER
    )


def _write_step_summary(
    data: ContributionData, config: HeatmapConfig, out_dir: str
) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "## Contribution heatmap updated",
        "",
        f"- **User:** `{data.user}`",
        f"- **Range:** {data.start_date.isoformat()} to {data.end_date.isoformat()}",
        f"- **Total contributions:** {data.total}",
        f"- **Peak day:** {data.max_count}",
        f"- **Hourly commit buckets:** {len(data.hourly_commits)} "
        f"({sum(bucket.count for bucket in data.hourly_commits)} commits)",
        f"- **Scale:** logarithmic, {config.levels} levels",
        f"- **Output directory:** `{out_dir}`",
        "",
    ]
    try:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError as exc:  # pragma: no cover - diagnostic only
        logger.warning("Could not write step summary: %s", exc)


def _run_update(args: argparse.Namespace) -> int:
    config = load_config(args.config)

    login = (args.user or "").strip()
    if not login:
        raise ValueError("A GitHub username is required (--user or HEATMAP_USER)")
    token = os.environ.get("CONTRIBUTIONS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""

    today = dt.datetime.now(dt.timezone.utc).date()
    to_date = args.to_date or today
    from_date = args.from_date or (to_date - dt.timedelta(days=DATE_RANGE_DAYS - 1))
    if from_date > to_date:
        raise ValueError("--from must not be after --to")
    if (to_date - from_date).days > 365:
        raise ValueError("Date range must not exceed 365 days")

    data = fetch_contributions(login, token, from_date, to_date)
    hourly_commits = fetch_hourly_commits(
        login, token, from_date, to_date, data.commit_repositories
    )
    data = dataclasses.replace(data, hourly_commits=hourly_commits)
    outputs = build_outputs(data, config)
    write_outputs(args.out_dir, outputs)
    logger.info(
        "Fetched %d contributions for %s (%s to %s, peak %d/day) and "
        "%d commits across %d hourly buckets; wrote %s to %s",
        data.total,
        data.user,
        data.start_date.isoformat(),
        data.end_date.isoformat(),
        data.max_count,
        sum(bucket.count for bucket in data.hourly_commits),
        len(data.hourly_commits),
        ", ".join(sorted(outputs)),
        args.out_dir,
    )
    _write_step_summary(data, config, args.out_dir)
    return 0


def _run_render(args: argparse.Namespace) -> int:
    config = load_config(args.config)
    try:
        raw = json.loads(Path(args.data).read_text(encoding="utf-8"))
    except OSError as exc:
        raise DataValidationError(f"Could not read data file {args.data}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise DataValidationError(f"Invalid JSON in {args.data}: {exc}") from exc
    data = parse_data_dict(raw)
    outputs = build_outputs(data, config)
    write_outputs(args.out_dir, outputs)
    logger.info(
        "Rendered %s contributions for %s (%s to %s) to %s",
        data.total,
        data.user,
        data.start_date.isoformat(),
        data.end_date.isoformat(),
        args.out_dir,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m heatmap",
        description="Generate a logarithmic GitHub contribution heatmap SVG and dashboard.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    update = subparsers.add_parser(
        "update", help="Fetch contributions from GitHub GraphQL and generate outputs"
    )
    update.add_argument(
        "--user",
        default=_default_user(),
        help="GitHub login whose contribution calendar to fetch",
    )
    update.add_argument(
        "--from",
        dest="from_date",
        type=_parse_cli_date,
        default=None,
        help="First date to fetch (YYYY-MM-DD, default: 365 days ending at --to)",
    )
    update.add_argument(
        "--to",
        dest="to_date",
        type=_parse_cli_date,
        default=None,
        help="Last date to fetch (YYYY-MM-DD, default: today UTC)",
    )
    update.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to heatmap config JSON (default: {DEFAULT_CONFIG_PATH})",
    )
    update.add_argument(
        "--out-dir",
        default=DEFAULT_OUT_DIR,
        help=f"Directory for generated files (default: {DEFAULT_OUT_DIR})",
    )
    update.set_defaults(handler=_run_update)

    render = subparsers.add_parser(
        "render", help="Render heatmap outputs from an existing data.json file"
    )
    render.add_argument("--data", required=True, help="Path to canonical data.json")
    render.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to heatmap config JSON (default: {DEFAULT_CONFIG_PATH})",
    )
    render.add_argument(
        "--out-dir",
        default=DEFAULT_OUT_DIR,
        help=f"Directory for generated files (default: {DEFAULT_OUT_DIR})",
    )
    render.set_defaults(handler=_run_render)
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (ConfigError, DataValidationError, GitHubFetchError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
