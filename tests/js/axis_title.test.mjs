// The axis title's direction word (frontend/render.js's `axisTitle`): the metric's name and unit,
// then what moving along the axis means and which way that is. The word is read off the metric's
// own flags rather than stored per metric — `neutral` → "Higher", `context` → "Harder Task", everything
// else → "Better" — because "Better" is always the right or up end: a lower-is-better metric's axis
// is reversed. The last test drives the real `render()` against the recording `Plotly` to check the
// titles actually reach the layout, like nfl_baseline.test.mjs.

import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryMetadata, installBrowser } from "./support/browser_stub.mjs";

installBrowser();

const data = await import("../../frontend/data.js");
const { els } = await import("../../frontend/dom.js");
const { axisTitle, render } = await import("../../frontend/render.js");

const TPS_PROPORTION = "TPS Proportion %";

test("a rate that measures the job says Better, and right on X reads as up on Y", () => {
  const winRate = { unit: "%", higher_is_better: true };

  assert.equal(axisTitle("Win Rate", winRate, "x"), "Win Rate (%): Better → Right");
  assert.equal(axisTitle("Win Rate", winRate, "y"), "Win Rate (%): Better → Up");
});

test("a lower-is-better metric still says Better, because its axis is reversed", () => {
  const allowedPressure = { unit: "%", higher_is_better: false };

  assert.equal(axisTitle("Allowed Pressure %", allowedPressure, "x"), "Allowed Pressure %: Better → Right");
});

test("the two neutral metrics say Higher, never Better", () => {
  const passCovPercent = { unit: "%", higher_is_better: true, neutral: true };

  assert.equal(axisTitle("Pass Cov Percent", passCovPercent, "x"), "Pass Cov Percent (%): Higher → Right");
  assert.equal(axisTitle("TPS Pass Cov Percent", passCovPercent, "y"), "TPS Pass Cov Percent (%): Higher → Up");
});

test("TPS Proportion % says Harder Task", () => {
  const tpsProportion = { unit: "%", higher_is_better: true, context: true };

  assert.equal(axisTitle(TPS_PROPORTION, tpsProportion, "x"), "TPS Proportion %: Harder Task → Right");
});

test("the unit is added once and never twice", () => {
  assert.equal(axisTitle("Havoc Rate", { unit: "%" }, "x"), "Havoc Rate (%): Better → Right");
  assert.equal(axisTitle("PRP", { unit: "" }, "x"), "PRP: Better → Right");
  assert.equal(axisTitle(TPS_PROPORTION, { unit: "%" }, "x"), "TPS Proportion %: Better → Right");
});

test("a metric with no metadata still reads Better", () => {
  assert.equal(axisTitle("PRP", undefined, "x"), "PRP: Better → Right");
});

test("render() puts the hint on both axis titles", () => {
  const metadata = {
    pass_block: categoryMetadata({
      thresholdField: "Non Spike PB Snaps",
      metricKeys: [TPS_PROPORTION, "TPS PBE"],
    }),
    teams: {},
  };
  metadata.pass_block.metrics[TPS_PROPORTION].context = true;
  metadata.pass_block.metrics[TPS_PROPORTION].unit = "%";

  data.setMetadata(metadata);
  data.setCurrentSlice(
    [0, 1, 2].map((i) => ({
      player: `Player ${i}`,
      abbr_name: `P. ${i}`,
      team: "AAA",
      position: "C",
      "Non Spike PB Snaps": 300,
      [TPS_PROPORTION]: 40 + i,
      "TPS PBE": 70 + i,
    })),
    "pass_block"
  );
  data.setAppliedFilters({
    category: "pass_block",
    season: "2025",
    position: "C",
    xMetric: TPS_PROPORTION,
    yMetric: "TPS PBE",
    threshold: "100",
    teams: "",
    players: "",
  });
  els.metricNotesToggle.checked = false;
  globalThis.Plotly.reactCalls.length = 0;
  render();

  const [, , layout] = globalThis.Plotly.reactCalls.at(-1);

  assert.equal(layout.xaxis.title.text, "TPS Proportion %: Harder Task → Right");
  assert.equal(layout.yaxis.title.text, "TPS PBE: Better → Up");
});
