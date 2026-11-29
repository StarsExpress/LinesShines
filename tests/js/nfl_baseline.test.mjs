// INVARIANT #19 on a Season page: the NFL TPS Proportion % baseline is drawn only when the metadata carries it
// (the college pages' do, the NFL page's never does), only on an axis whose metric is TPS Proportion %, and that
// axis range covers it. Drives the real `render()` against a recording `Plotly`, like highlight_union.test.mjs.
// The browser-free twin of tests/test_nfl_baseline.py's route tests, run by `npm run test:js`.

import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryMetadata, installBrowser } from "./support/browser_stub.mjs";

installBrowser();

const data = await import("../../frontend/data.js");
const { els } = await import("../../frontend/dom.js");
const { render } = await import("../../frontend/render.js");
const { NFL_BASELINE_COLOR, NFL_BASELINE_NOTE, baselineAxisRange, nflBaselineOf } =
  await import("../../frontend/nfl-baseline.js");

const TPS_PROPORTION = "TPS Proportion %";

// TPS Proportion % runs 30 to 50 over five players; every one clears the threshold of 100 snaps.
const PROPORTIONS = [30, 35, 40, 45, 50];

// What render() handed to Plotly: the layout, and which shapes and annotations are the baseline's.
function drawn({ baseline, xMetric = TPS_PROPORTION, yMetric = "TPS PBE", notes = false }) {
  const metadata = {
    pass_block: categoryMetadata({ thresholdField: "Non Spike PB Snaps", metricKeys: [TPS_PROPORTION, "TPS PBE"] }),
    teams: {},
  };

  if (baseline !== undefined) metadata.nfl_tps_proportion_baseline = baseline;

  data.setMetadata(metadata);
  data.setCurrentSlice(
    PROPORTIONS.map((proportion, i) => ({
      player: `Player ${i}`,
      abbr_name: `P. ${i}`,
      team: "AAA",
      position: "C",
      "Non Spike PB Snaps": 300,
      [TPS_PROPORTION]: proportion,
      "TPS PBE": 70 + i,
    })),
    "pass_block"
  );
  data.setAppliedFilters({
    category: "pass_block",
    season: "2025",
    position: "C",
    xMetric,
    yMetric,
    threshold: "100",
    teams: "",
    players: "",
  });
  els.metricNotesToggle.checked = notes;
  globalThis.Plotly.reactCalls.length = 0;
  render();

  const [, , layout] = globalThis.Plotly.reactCalls.at(-1);

  return {
    layout,
    lines: layout.shapes.filter((shape) => shape.line.color === NFL_BASELINE_COLOR),
    labels: layout.annotations.filter((annotation) => annotation.font?.color === NFL_BASELINE_COLOR),
  };
}

test("without a baseline in the metadata (the NFL page) nothing is drawn and the axes autorange", () => {
  const { layout, lines, labels } = drawn({});

  assert.equal(lines.length, 0);
  assert.equal(labels.length, 0);
  assert.equal(layout.xaxis.autorange, true);
  assert.equal(layout.xaxis.range, undefined);
});

test("a null baseline (the NFL ingestion has not stored it yet) draws nothing", () => {
  const { lines, labels } = drawn({ baseline: null });

  assert.equal(lines.length, 0);
  assert.equal(labels.length, 0);
});

test("a baseline on the X axis is one dashed vertical line with its label", () => {
  const { lines, labels } = drawn({ baseline: 46 });

  assert.equal(lines.length, 1);
  assert.deepEqual(
    { type: lines[0].type, xref: lines[0].xref, x0: lines[0].x0, x1: lines[0].x1, dash: lines[0].line.dash },
    { type: "line", xref: "x", x0: 46, x1: 46, dash: "dash" }
  );
  assert.equal(labels.length, 1);
  assert.equal(labels[0].text, "NFL Baseline: 46.0");
});

test("the vertical line's label is horizontal, inside the plot's bottom corner, stacked above the X median label", () => {
  const { layout, labels } = drawn({ baseline: 46 });
  const xMedianLabel = layout.annotations.find(
    (annotation) => annotation.text.startsWith("Median") && annotation.y === 0
  );

  assert.equal(labels[0].textangle, undefined);
  assert.deepEqual(
    { x: labels[0].x, y: labels[0].y, yref: labels[0].yref, yanchor: labels[0].yanchor },
    { x: 46, y: 0, yref: "paper", yanchor: "bottom" }
  );
  assert.equal(xMedianLabel.yanchor, "bottom");
  assert.ok(labels[0].yshift > xMedianLabel.yshift);
});

test("a baseline on the Y axis is one dashed horizontal line", () => {
  const { lines, labels } = drawn({ baseline: 46, xMetric: "TPS PBE", yMetric: TPS_PROPORTION });

  assert.equal(lines.length, 1);
  assert.deepEqual({ yref: lines[0].yref, y0: lines[0].y0, y1: lines[0].y1 }, { yref: "y", y0: 46, y1: 46 });
  assert.equal(labels.length, 1);
});

test("with TPS Proportion % on neither axis nothing is drawn", () => {
  const { lines, labels } = drawn({ baseline: 46, xMetric: "TPS PBE", yMetric: "TPS PBE" });

  assert.equal(lines.length, 0);
  assert.equal(labels.length, 0);
});

test("the baseline never replaces the median lines", () => {
  const { layout } = drawn({ baseline: 46 });

  assert.equal(layout.shapes.length, 3);
});

test("a baseline inside the data leaves the axis on autorange", () => {
  const { layout } = drawn({ baseline: 46 });

  assert.equal(layout.xaxis.autorange, true);
  assert.equal(layout.xaxis.range, undefined);
});

test("a baseline above the data widens the X range to cover it", () => {
  const { layout } = drawn({ baseline: 60 });

  assert.equal(layout.xaxis.autorange, false);
  assert.ok(layout.xaxis.range[0] < 30 && layout.xaxis.range[1] > 60, `got ${layout.xaxis.range}`);
});

test("a baseline below the data widens the range the other way", () => {
  const { layout } = drawn({ baseline: 20, xMetric: "TPS PBE", yMetric: TPS_PROPORTION });

  assert.equal(layout.yaxis.autorange, false);
  assert.ok(layout.yaxis.range[0] < 20 && layout.yaxis.range[1] > 50, `got ${layout.yaxis.range}`);
  assert.equal(layout.xaxis.autorange, true);
});

test("the metric note names the baseline only while a line is drawn and the notes are on", () => {
  const noteTexts = (options) =>
    drawn(options)
      .layout.annotations.map((annotation) => annotation.text)
      .filter((text) => text.includes(NFL_BASELINE_NOTE));

  assert.equal(noteTexts({ baseline: 46, notes: true }).length, 1);
  assert.equal(noteTexts({ baseline: 46, notes: false }).length, 0);
  assert.equal(noteTexts({ baseline: 46, notes: true, xMetric: "TPS PBE" }).length, 0);
  assert.equal(noteTexts({ notes: true }).length, 0);
});

test("nflBaselineOf takes only a finite number", () => {
  assert.equal(nflBaselineOf({ nfl_tps_proportion_baseline: 46 }), 46);
  assert.equal(nflBaselineOf({ nfl_tps_proportion_baseline: null }), null);
  assert.equal(nflBaselineOf({}), null);
  assert.equal(nflBaselineOf(null), null);
});

test("baselineAxisRange: inside or on the edge of the data needs no range, outside widens, nulls are ignored", () => {
  assert.equal(baselineAxisRange([30, 50], 40), null);
  assert.equal(baselineAxisRange([30, 50], 50), null);
  assert.equal(baselineAxisRange([], 40), null);
  assert.equal(baselineAxisRange([30, 50], null), null);

  const widened = baselineAxisRange([null, 30, Number.NaN, 50], 70);

  assert.ok(widened[0] < 30 && widened[1] > 70);
  assert.deepEqual(baselineAxisRange([30, 50], 70, true), [...baselineAxisRange([30, 50], 70)].reverse());
});
