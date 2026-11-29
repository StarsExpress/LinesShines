/* The NFL TPS Proportion % baseline: one dashed yellow line on the college charts.
 *
 * The server sends the value as `metadata.nfl_tps_proportion_baseline` (the average, over the NFL
 * seasons, of the median TPS Proportion % of each team's busiest center; database/nfl_baseline.py).
 * Only the college metadata carries it, so the NFL Season page never has a value to draw. The line
 * goes on every axis whose metric is TPS Proportion %, and that axis range always covers it.
 *
 * Pure (no DOM, no fetch), so tests/js/nfl_baseline.test.mjs can run it under Node.
 */

import { DISPLAY_DECIMALS } from "./config.js";

export const NFL_BASELINE_METRIC = "TPS Proportion %";
export const NFL_BASELINE_LABEL = "NFL Baseline";
export const NFL_BASELINE_COLOR = "#e8c15e"; // The gold of style.css's --flag-gold-bright; the median lines are grey.
export const NFL_BASELINE_NOTE =
  "NFL Baseline = the average, over the NFL seasons, of the median TPS Proportion % of each team's center with the most Non Spike PB Snaps.";

// Plotly pads an autoranged axis; an axis widened by hand gets this share of its span on each end to look alike.
const RANGE_PADDING_FRACTION = 0.05;

const LINE_FONT = { color: NFL_BASELINE_COLOR, size: 10, family: "IBM Plex Mono, monospace" };

/** The baseline the metadata carries, or null (the NFL page, or before the NFL ingestion stored it). */
export function nflBaselineOf(metadata) {
  const value = metadata && metadata.nfl_tps_proportion_baseline;

  return Number.isFinite(value) ? value : null;
}

/**
 * The range that makes an axis cover the baseline, or null when the axis can stay on autorange.
 * Only the data's own min and max are checked: a baseline inside them is on the chart already.
 */
export function baselineAxisRange(values, baseline, reversed = false) {
  const finiteValues = values.filter((value) => Number.isFinite(value));

  if (baseline === null || finiteValues.length === 0) return null;

  const lowest = Math.min(...finiteValues);
  const highest = Math.max(...finiteValues);

  if (baseline >= lowest && baseline <= highest) return null;

  const low = Math.min(lowest, baseline);
  const high = Math.max(highest, baseline);
  const padding = (high - low) * RANGE_PADDING_FRACTION;
  const range = [low - padding, high + padding];

  return reversed ? range.reverse() : range;
}

/** The axis settings for `layout.xaxis` / `layout.yaxis`: the widened range, or the usual autorange. */
export function axisRangeSettings(range, reversed) {
  if (range) return { range, autorange: false };

  return { autorange: reversed ? "reversed" : true };
}

/** The line and its label for every axis whose metric is TPS Proportion %; empty lists when there is none. */
export function nflBaselineOverlays({ xKey, yKey, baseline }) {
  const shapes = [];
  const annotations = [];

  if (baseline === null) return { shapes, annotations };

  const text = `${NFL_BASELINE_LABEL}: ${baseline.toFixed(DISPLAY_DECIMALS)}`;
  const line = { color: NFL_BASELINE_COLOR, width: 1.5, dash: "dash" };

  if (xKey === NFL_BASELINE_METRIC) {
    shapes.push({ type: "line", xref: "x", yref: "paper", x0: baseline, x1: baseline, y0: 0, y1: 1, line });
    // Inside the plot, bottom corner beside the line, one text line above the X median label so the two never overlap.
    annotations.push({
      x: baseline,
      xanchor: "left",
      xshift: 4,
      y: 0,
      yref: "paper",
      yanchor: "bottom",
      yshift: 18,
      text,
      showarrow: false,
      font: LINE_FONT,
    });
  }

  if (yKey === NFL_BASELINE_METRIC) {
    shapes.push({ type: "line", xref: "paper", yref: "y", x0: 0, x1: 1, y0: baseline, y1: baseline, line });
    // Above the line in the right corner; the Y median label takes the left corner.
    annotations.push({
      x: 1,
      xref: "paper",
      xanchor: "right",
      y: baseline,
      yanchor: "bottom",
      yshift: 3,
      text,
      showarrow: false,
      font: LINE_FONT,
    });
  }

  return { shapes, annotations };
}
