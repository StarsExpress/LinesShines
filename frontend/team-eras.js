/* A team that moved and changed its code: the Raiders were OAK until 2019 and LV from 2020.
 *
 * The server sends `metadata.team_eras` ({ OAK: { last: 2019, twin: "LV" }, LV: { first: 2020,
 * twin: "OAK" } }, from teams/nfl.py) on the NFL page only. The Teams checklist lists a team under
 * the code that was in use in the chosen season, and a tick on one code carries over to its twin.
 *
 * Pure (no DOM, no fetch), so tests/js/team_eras.test.mjs can run it under Node.
 */

/** Whether a team code was in use in a season; a code with no era was used in every season. */
export function isTeamCodeActive(teamEras, code, season) {
  const era = (teamEras && teamEras[code]) || {};

  return (era.first ?? season) <= season && season <= (era.last ?? season);
}

/** The other code of a franchise that moved, or null. */
export function twinTeamCode(teamEras, code) {
  const era = teamEras && teamEras[code];

  return era ? era.twin : null;
}
