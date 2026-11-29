import test from "node:test";
import assert from "node:assert/strict";
import { isTeamCodeActive, twinTeamCode } from "../../frontend/team-eras.js";

const ERAS = { OAK: { last: 2019, twin: "LV" }, LV: { first: 2020, twin: "OAK" } };

test("the Raiders are OAK through 2019 and LV from 2020, never both", () => {
  for (const season of [2018, 2019]) {
    assert.equal(isTeamCodeActive(ERAS, "OAK", season), true);
    assert.equal(isTeamCodeActive(ERAS, "LV", season), false);
  }

  for (const season of [2020, 2026]) {
    assert.equal(isTeamCodeActive(ERAS, "OAK", season), false);
    assert.equal(isTeamCodeActive(ERAS, "LV", season), true);
  }
});

test("a code with no era is in every season, and so is every code when the payload has none", () => {
  assert.equal(isTeamCodeActive(ERAS, "BUF", 2018), true);
  assert.equal(isTeamCodeActive(ERAS, "BUF", 2026), true);
  assert.equal(isTeamCodeActive(undefined, "OAK", 2026), true);
});

test("the twin of a moved code is the other code, and a steady team has none", () => {
  assert.equal(twinTeamCode(ERAS, "OAK"), "LV");
  assert.equal(twinTeamCode(ERAS, "LV"), "OAK");
  assert.equal(twinTeamCode(ERAS, "BUF"), null);
  assert.equal(twinTeamCode(undefined, "OAK"), null);
});
