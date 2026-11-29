// INVARIANT #19 on the Career page: the same baseline line, from the Career metadata. Its own file because the
// page is fixed once per process.

import assert from "node:assert/strict";
import { test } from "node:test";

import { categoryMetadata, installBrowser } from "./support/browser_stub.mjs";

installBrowser({ career: true });

const data = await import("../../frontend/data.js");
const { render } = await import("../../frontend/render.js");
const { NFL_BASELINE_COLOR } = await import("../../frontend/nfl-baseline.js");

const TPS_PROPORTION = "TPS Proportion %";

function drawn(baseline) {
  data.setMetadata({
    pass_rush: categoryMetadata(),
    pass_block: categoryMetadata({ thresholdField: "Non Spike PB Snaps", metricKeys: [TPS_PROPORTION, "TPS PBE"] }),
    team_conferences: {},
    nfl_tps_proportion_baseline: baseline,
  });
  data.setCurrentSlice(
    [30, 40, 50].map((proportion, i) => ({
      player: `Player ${i}`,
      abbr_name: `P. ${i}`,
      status: "Joined NFL",
      team: "AAA",
      conference: "C",
      position: "C",
      "Non Spike PB Snaps": 500,
      [TPS_PROPORTION]: proportion,
      "TPS PBE": 70 + i,
    })),
    "pass_block"
  );
  data.setAppliedFilters({
    category: "pass_block",
    season: "Career",
    position: "C",
    xMetric: TPS_PROPORTION,
    yMetric: "TPS PBE",
    threshold: "100",
    prospectThreshold: "100",
    teams: "",
    players: "",
    statuses: "",
  });
  globalThis.Plotly.reactCalls.length = 0;
  render();

  const [, , layout] = globalThis.Plotly.reactCalls.at(-1);

  return layout.shapes.filter((shape) => shape.line.color === NFL_BASELINE_COLOR);
}

test("the Career chart draws the baseline from its metadata on a TPS Proportion % axis", () => {
  const lines = drawn(46);

  assert.equal(lines.length, 1);
  assert.equal(lines[0].x0, 46);
});

test("the Career chart draws nothing while the baseline is null", () => {
  assert.equal(drawn(null).length, 0);
});
