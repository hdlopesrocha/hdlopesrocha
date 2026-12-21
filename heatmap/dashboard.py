"""Self-contained interactive HTML dashboard sharing the SVG data and scale."""

from __future__ import annotations

import json
from typing import Any
from xml.sax.saxutils import escape

from .config import HeatmapConfig
from .model import ContributionData


def _json_for_script(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return (
        text.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _theme_vars(config: HeatmapConfig, theme_name: str) -> str:
    theme = config.theme(theme_name)
    colors = [theme.empty, *theme.ramp]
    declarations = [
        f"--hm-bg: {theme.background};",
        f"--hm-text: {theme.text};",
        f"--hm-muted: {theme.muted};",
        f"--hm-empty: {theme.empty};",
    ]
    for index, color in enumerate(colors):
        declarations.append(f"--hm-l{index}: {color};")
    return " ".join(declarations)


def _theme_css(config: HeatmapConfig) -> str:
    light = _theme_vars(config, "light")
    dark = _theme_vars(config, "dark")
    level_lines = [
        f".cell.hm-l{index}, .legend-box.hm-l{index} "
        f"{{ background: var(--hm-l{index}); }}"
        for index in range(config.levels)
    ]
    return (
        f':root, [data-theme="light"] {{ {light} }}\n'
        f'[data-theme="dark"] {{ {dark} }}\n'
        "@media (prefers-color-scheme: dark) {\n"
        f'  :root:not([data-theme="light"]) {{ {dark} }}\n'
        "}\n" + "\n".join(level_lines)
    )


def render_dashboard(data: ContributionData, config: HeatmapConfig) -> str:
    """Render a single-file interactive dashboard (no external resources)."""

    payload = {
        "data": data.to_dict(),
        "config": config.to_dict(),
    }
    payload_json = _json_for_script(payload)
    title = f"Logarithmic GitHub contribution heatmap \u2014 {data.user}"
    user_html = escape(data.user)
    css_vars = _theme_css(config)

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="auto">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
{css_vars}
:root {{
  --gap: clamp(1px, 0.32vw, 3px);
  --label-w: 28px;
}}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; }}
body {{
  background: var(--hm-bg);
  color: var(--hm-text);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif;
  font-size: 14px;
  line-height: 1.45;
}}
.page {{ max-width: 1020px; margin: 0 auto; padding: 28px 20px 48px; }}
h1 {{ font-size: 24px; line-height: 1.2; margin: 0 0 6px; color: var(--hm-text); }}
h2 {{ font-size: 16px; margin: 0 0 10px; color: var(--hm-text); }}
.subtitle {{ margin: 0 0 20px; color: var(--hm-muted); }}
.muted {{ color: var(--hm-muted); }}
.panel {{
  border: 1px solid var(--hm-empty);
  border-radius: 10px;
  padding: 16px;
  margin-bottom: 16px;
  background: var(--hm-bg);
}}
.controls {{ display: flex; flex-wrap: wrap; gap: 18px 28px; align-items: center; }}
.control-group {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
.control-group > span {{ color: var(--hm-muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; }}
.segmented {{ display: inline-flex; border: 1px solid var(--hm-empty); border-radius: 7px; overflow: hidden; }}
.segmented button {{
  appearance: none; border: 0; background: transparent; color: var(--hm-text);
  font: inherit; font-size: 13px; padding: 6px 10px; cursor: pointer;
}}
.segmented button + button {{ border-left: 1px solid var(--hm-empty); }}
.segmented button:hover {{ background: var(--hm-l0); }}
.segmented button[aria-pressed="true"] {{ background: var(--hm-text); color: var(--hm-bg); font-weight: 600; }}
.calendar-wrap {{ width: 100%; max-width: 900px; }}
#grid {{
  display: grid;
  grid-template-columns: var(--label-w) repeat(53, minmax(0, 1fr));
  grid-template-rows: 18px repeat(7, auto);
  column-gap: var(--gap);
  row-gap: var(--gap);
  width: 100%;
  align-items: stretch;
}}
.weekday-label {{
  display: flex; align-items: center; justify-content: flex-end;
  align-self: center; height: 0; min-height: 0; overflow: visible;
  font-size: 10px; color: var(--hm-muted); white-space: nowrap;
}}
.month-label {{
  font-size: 10px; color: var(--hm-muted); white-space: nowrap;
  align-self: end; line-height: 1; padding-bottom: 2px;
}}
.cell {{
  appearance: none; border: 0; padding: 0; margin: 0;
  width: 100%; aspect-ratio: 1; border-radius: 2px;
  background: var(--hm-l0); cursor: pointer; display: block;
}}
.cell:hover, .cell:focus-visible {{ outline: 2px solid var(--hm-text); outline-offset: 1px; z-index: 1; }}
.cell.placeholder {{ background: transparent; visibility: hidden; cursor: default; pointer-events: none; }}
@media (max-width: 640px) {{
  :root {{ --label-w: 20px; }}
  .weekday-label, .month-label {{ font-size: 8px; }}
  .cell {{ border-radius: 1px; }}
}}
.legend {{ display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 14px; font-size: 12px; color: var(--hm-muted); }}
.legend-box {{ width: 11px; height: 11px; border-radius: 2px; background: var(--hm-l0); display: inline-block; }}
.scale-note {{ margin: 8px 0 0; font-size: 12px; color: var(--hm-muted); }}
.detail {{ margin-top: 12px; min-height: 20px; font-size: 13px; color: var(--hm-text); }}
.stats {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin-bottom: 16px; }}
.stat {{ border: 1px solid var(--hm-empty); border-radius: 10px; padding: 12px 14px; }}
.stat .label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--hm-muted); }}
.stat .value {{ font-size: 22px; font-weight: 600; margin-top: 4px; }}
.stat .sub {{ font-size: 12px; color: var(--hm-muted); margin-top: 2px; }}
.category-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin-top: 12px; }}
.category {{ border: 1px solid var(--hm-empty); border-radius: 8px; padding: 10px 12px; }}
.category .value {{ font-size: 20px; font-weight: 600; }}
.category .label {{ font-size: 12px; color: var(--hm-muted); margin-top: 2px; }}
footer {{ font-size: 12px; color: var(--hm-muted); margin-top: 20px; }}
.tooltip {{
  position: fixed; z-index: 10; pointer-events: none; max-width: 260px;
  background: var(--hm-bg); color: var(--hm-text); border: 1px solid var(--hm-empty);
  border-radius: 6px; padding: 6px 8px; font-size: 12px;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.18); white-space: nowrap;
}}
[hidden] {{ display: none !important; }}
</style>
</head>
<body>
<main class="page">
  <header>
    <h1>Logarithmic contribution heatmap</h1>
    <p class="subtitle">GitHub contribution calendar for <strong>{user_html}</strong> \u00b7 <span id="range-caption"></span></p>
  </header>

  <section class="panel controls" aria-label="Dashboard controls">
    <div class="control-group">
      <span>Intensity</span>
      <div class="segmented" id="scale-control" role="group" aria-label="Intensity scale">
        <button type="button" data-scale="log" aria-pressed="true">Logarithmic</button>
        <button type="button" data-scale="linear" aria-pressed="false">Linear</button>
      </div>
    </div>
    <div class="control-group">
      <span>Theme</span>
      <div class="segmented" id="theme-control" role="group" aria-label="Theme">
        <button type="button" data-theme="auto" aria-pressed="true">Auto</button>
        <button type="button" data-theme="light" aria-pressed="false">Light</button>
        <button type="button" data-theme="dark" aria-pressed="false">Dark</button>
      </div>
    </div>
  </section>

  <section class="panel" aria-label="Contribution calendar">
    <div class="calendar-wrap">
      <div id="grid" role="grid" aria-label="Daily contributions for the last year"></div>
    </div>
    <div class="legend" id="legend" aria-label="Intensity legend"></div>
    <p class="scale-note" id="scale-note"></p>
    <div class="detail" id="day-detail" aria-live="polite">Hover or focus a day to see its exact contribution count.</div>
  </section>

  <section class="stats" id="stats" aria-label="Last year summary"></section>

  <section class="panel">
    <h2>Contribution categories</h2>
    <p class="muted" id="category-note"></p>
    <div class="category-grid" id="categories"></div>
  </section>

  <footer>Source: GitHub GraphQL <code>contributionsCollection.contributionCalendar</code> daily totals. Same data and normalization as <code>heatmap.svg</code>.</footer>
</main>
<div class="tooltip" id="tooltip" role="tooltip" hidden></div>

<script id="heatmap-payload" type="application/json">{payload_json}</script>
<script>
(function () {{
  "use strict";
  var PAYLOAD = JSON.parse(document.getElementById("heatmap-payload").textContent);
  var DATA = PAYLOAD.data;
  var CONFIG = PAYLOAD.config;
  var LEVELS = CONFIG.levels;
  var DAYS = DATA.days.slice().sort(function (a, b) {{ return a.date < b.date ? -1 : a.date > b.date ? 1 : 0; }});
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var WEEKDAY_MARKS = [[1, "Mon"], [3, "Wed"], [5, "Fri"]];
  var state = {{ scale: "log", theme: "auto" }};

  var scaleControl = document.getElementById("scale-control");
  var themeControl = document.getElementById("theme-control");
  var gridEl = document.getElementById("grid");
  var legendEl = document.getElementById("legend");
  var scaleNoteEl = document.getElementById("scale-note");
  var detailEl = document.getElementById("day-detail");
  var statsEl = document.getElementById("stats");
  var categoriesEl = document.getElementById("categories");
  var categoryNoteEl = document.getElementById("category-note");
  var rangeCaptionEl = document.getElementById("range-caption");
  var tooltipEl = document.getElementById("tooltip");

  function parseDate(iso) {{
    var parts = iso.split("-").map(Number);
    return new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  }}
  function addDays(date, delta) {{
    var copy = new Date(date.getTime());
    copy.setUTCDate(copy.getUTCDate() + delta);
    return copy;
  }}
  function weekStart(date) {{
    return addDays(date, -date.getUTCDay());
  }}
  function formatDate(date) {{
    return MONTHS[date.getUTCMonth()] + " " + date.getUTCDate() + ", " + date.getUTCFullYear();
  }}
  function formatIsoDate(iso) {{
    return formatDate(parseDate(iso));
  }}
  function plural(count) {{
    return count + " contribution" + (count === 1 ? "" : "s");
  }}
  function normalized(count, maxCount, scale) {{
    if (count <= 0 || maxCount <= 0) return 0;
    if (scale === "linear") return count / maxCount;
    return Math.log1p(count) / Math.log1p(maxCount);
  }}
  function levelFor(count, maxCount) {{
    if (count <= 0 || maxCount <= 0) return 0;
    var positive = LEVELS - 1;
    var intensity = normalized(count, maxCount, state.scale);
    return Math.max(1, Math.min(positive, Math.ceil(intensity * positive)));
  }}
  function setPressed(container, attribute, value) {{
    var buttons = container.querySelectorAll("button");
    for (var i = 0; i < buttons.length; i += 1) {{
      buttons[i].setAttribute("aria-pressed", buttons[i].getAttribute(attribute) === String(value) ? "true" : "false");
    }}
  }}
  function makeEl(tag, className, text) {{
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }}
  function updateDetail(day, level, maxCount) {{
    var intensity = normalized(day.count, maxCount, state.scale);
    var one = day.count === 1 ? "" : "s";
    detailEl.textContent = formatIsoDate(day.date) + ": " + day.count + " contribution" + one +
      " \u00b7 level " + level + "/" + (LEVELS - 1) +
      " \u00b7 " + (intensity * 100).toFixed(1) + "% " + (state.scale === "log" ? "logarithmic" : "linear") + " intensity";
  }}
  function positionTooltip(x, y) {{
    var left = Math.min(window.innerWidth - tooltipEl.offsetWidth - 8, x + 12);
    var top = Math.min(window.innerHeight - tooltipEl.offsetHeight - 8, y + 12);
    tooltipEl.style.left = Math.max(8, left) + "px";
    tooltipEl.style.top = Math.max(8, top) + "px";
  }}
  function showTooltipAt(x, y, day) {{
    tooltipEl.textContent = formatIsoDate(day.date) + ": " + plural(day.count);
    tooltipEl.hidden = false;
    positionTooltip(x, y);
  }}
  function hideTooltip() {{
    tooltipEl.hidden = true;
  }}
  function renderCategories() {{
    categoriesEl.textContent = "";
    var categories = DATA.categories;
    var total = DATA.total_contributions;
    var ordered = [
      ["commits", "Commits"],
      ["pull_requests", "Pull requests"],
      ["issues", "Issues"],
      ["code_reviews", "Code reviews"],
      ["restricted", "Restricted"]
    ];
    var sum = 0;
    ordered.forEach(function (entry) {{
      var value = Number(categories[entry[0]] || 0);
      sum += value;
      var card = makeEl("div", "category");
      card.appendChild(makeEl("div", "value", String(value)));
      card.appendChild(makeEl("div", "label", entry[1]));
      categoriesEl.appendChild(card);
    }});
    var other = Math.max(0, total - sum);
    if (other > 0) {{
      var otherCard = makeEl("div", "category");
      otherCard.appendChild(makeEl("div", "value", String(other)));
      otherCard.appendChild(makeEl("div", "label", "Other / unclassified"));
      categoriesEl.appendChild(otherCard);
    }}
    categoryNoteEl.textContent = "Totals returned by GitHub for " + formatIsoDate(DATA.range.from) +
      " to " + formatIsoDate(DATA.range.to) + ". GitHub does not expose a per-day category breakdown in contributionCalendar, so the calendar shows exact daily totals rather than inventing category splits.";
  }}
  function renderLegend() {{
    legendEl.textContent = "";
    legendEl.appendChild(makeEl("span", "", "Less"));
    for (var i = 0; i < LEVELS; i += 1) {{
      var box = makeEl("span", "legend-box hm-l" + i);
      box.setAttribute("aria-label", "Level " + i);
      legendEl.appendChild(box);
    }}
    legendEl.appendChild(makeEl("span", "", "More \u00b7 " + (state.scale === "log" ? "logarithmic scale" : "linear scale")));
  }}
  function renderStats(days, maxCount, weekCount) {{
    statsEl.textContent = "";
    var total = days.reduce(function (sum, day) {{ return sum + day.count; }}, 0);
    var entries = [
      ["Last year", String(total), "contributions"],
      ["Peak day", String(maxCount), "contributions"],
      ["Days shown", String(days.length), weekCount + " week" + (weekCount === 1 ? "" : "s")],
      ["Date range", days.length ? formatIsoDate(days[0].date) : "-", days.length ? "to " + formatIsoDate(days[days.length - 1].date) : "-"]
    ];
    entries.forEach(function (entry) {{
      var card = makeEl("div", "stat");
      card.appendChild(makeEl("div", "label", entry[0]));
      card.appendChild(makeEl("div", "value", entry[1]));
      card.appendChild(makeEl("div", "sub", entry[2]));
      statsEl.appendChild(card);
    }});
  }}
  function render() {{
    var days = DAYS;
    if (!days.length) {{
      gridEl.textContent = "";
      legendEl.textContent = "";
      statsEl.textContent = "";
      scaleNoteEl.textContent = "No contribution days available.";
      return;
    }}
    var maxCount = days.reduce(function (maximum, day) {{ return Math.max(maximum, day.count); }}, 0);
    var firstDate = parseDate(days[0].date);
    var lastDate = parseDate(days[days.length - 1].date);
    var minWeek = weekStart(firstDate);
    var maxWeek = weekStart(lastDate);
    var weekCount = Math.round((maxWeek.getTime() - minWeek.getTime()) / 604800000) + 1;

    rangeCaptionEl.textContent = formatIsoDate(days[0].date) + " \u2013 " + formatIsoDate(days[days.length - 1].date);

    gridEl.textContent = "";
    gridEl.style.gridTemplateColumns = "var(--label-w) repeat(" + weekCount + ", minmax(0, 1fr))";

    WEEKDAY_MARKS.forEach(function (entry) {{
      var weekday = makeEl("div", "weekday-label", entry[1]);
      weekday.setAttribute("aria-hidden", "true");
      weekday.style.gridColumn = "1";
      weekday.style.gridRow = String(entry[0] + 2);
      gridEl.appendChild(weekday);
    }});

    var previousMonthKey = null;
    var lastLabelColumn = null;
    for (var monthCol = 0; monthCol < weekCount; monthCol += 1) {{
      var anchor = monthCol === 0 ? firstDate : addDays(minWeek, monthCol * 7);
      var key = anchor.getUTCFullYear() * 12 + anchor.getUTCMonth();
      if (key === previousMonthKey) continue;
      previousMonthKey = key;
      if (lastLabelColumn !== null && monthCol - lastLabelColumn < 2) continue;
      var label = makeEl("div", "month-label", MONTHS[anchor.getUTCMonth()]);
      label.setAttribute("aria-hidden", "true");
      label.style.gridColumn = String(monthCol + 2);
      label.style.gridRow = "1";
      gridEl.appendChild(label);
      lastLabelColumn = monthCol;
    }}

    var byKey = new Map();
    days.forEach(function (day) {{
      var date = parseDate(day.date);
      var col = Math.round((weekStart(date).getTime() - minWeek.getTime()) / 604800000);
      byKey.set(col + ":" + date.getUTCDay(), day);
    }});
    for (var col = 0; col < weekCount; col += 1) {{
      for (var row = 0; row < 7; row += 1) {{
        var day = byKey.get(col + ":" + row);
        if (!day) {{
          var slot = makeEl("div", "cell placeholder");
          slot.setAttribute("aria-hidden", "true");
          slot.style.gridColumn = String(col + 2);
          slot.style.gridRow = String(row + 2);
          gridEl.appendChild(slot);
          continue;
        }}
        var level = levelFor(day.count, maxCount);
        var cell = makeEl("button", "cell hm-l" + level);
        cell.type = "button";
        cell.dataset.date = day.date;
        cell.dataset.count = String(day.count);
        cell.dataset.level = String(level);
        cell.style.gridColumn = String(col + 2);
        cell.style.gridRow = String(row + 2);
        cell.setAttribute("aria-label", formatIsoDate(day.date) + ": " + plural(day.count));
        (function (currentDay, currentLevel) {{
          cell.addEventListener("pointerenter", function (event) {{
            showTooltipAt(event.clientX, event.clientY, currentDay);
            updateDetail(currentDay, currentLevel, maxCount);
          }});
          cell.addEventListener("pointermove", function (event) {{
            positionTooltip(event.clientX, event.clientY);
          }});
          cell.addEventListener("pointerleave", hideTooltip);
          cell.addEventListener("focus", function () {{
            var rect = cell.getBoundingClientRect();
            showTooltipAt(rect.left + rect.width / 2, rect.top, currentDay);
            updateDetail(currentDay, currentLevel, maxCount);
          }});
          cell.addEventListener("blur", hideTooltip);
          cell.addEventListener("click", function () {{
            updateDetail(currentDay, currentLevel, maxCount);
          }});
        }})(day, level);
        gridEl.appendChild(cell);
      }}
    }}

    renderLegend();
    scaleNoteEl.textContent = "Scale: " + (state.scale === "log"
      ? "logarithmic I(c) = log(1 + c) / log(1 + c_max)"
      : "linear I(c) = c / c_max") +
      " \u00b7 c_max = " + maxCount + " \u00b7 " + LEVELS + " levels (0 = no contributions).";
    renderStats(days, maxCount, weekCount);
    detailEl.textContent = "Hover or focus a day to see its exact contribution count.";
    hideTooltip();
  }}

  scaleControl.addEventListener("click", function (event) {{
    var target = event.target.closest("button[data-scale]");
    if (!target) return;
    state.scale = target.dataset.scale;
    setPressed(scaleControl, "data-scale", state.scale);
    render();
  }});
  themeControl.addEventListener("click", function (event) {{
    var target = event.target.closest("button[data-theme]");
    if (!target) return;
    state.theme = target.dataset.theme;
    document.documentElement.setAttribute("data-theme", state.theme);
    setPressed(themeControl, "data-theme", state.theme);
  }});

  renderCategories();
  render();
}})();
</script>
</body>
</html>
"""
