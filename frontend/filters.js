/* Filter panel UI wiring: Category/Season/Position/Metric selects, the
 * Teams checklist, the Players fuzzy-search chips, and applyFilters() — the
 * pool-change vs. axes-only vs. threshold-only dispatch logic described in
 * CLAUDE.md's "Pool-change invalidation" section. Extracted from app.js per
 * MODULARIZATION.md v1.3.0 §2/§3 step 8.
 *
 * searchPlayers() lives here rather than in search.js — see search.js's own
 * header comment for why (it needs this module's selectedPlayers state).
 *
 * allTeamCodes() lives in data.js, not here, even though every other Teams-
 * checklist helper is local to this file — render.js's highlightSubtitle()
 * needs it too, and importing it from here would make render.js depend on
 * filters.js while filters.js already depends on render.js (for render()
 * itself), a circular import with no function-body-only escape hatch this
 * time. data.js is a dependency both modules already have.
 */
import { els } from "./dom.js";
import {
  metadata,
  playerPoolCategory,
  playerPoolRecords,
  appliedFilters,
  currentRecords,
  fetchSlice,
  setCurrentSlice,
  setPlayerPool,
  setAppliedFilters,
  currentCategoryMeta,
  appliedCategoryMeta,
  thresholdFieldLabel,
  logoSrc,
  teamSwatch,
  teamName,
  teamLabel,
  teamCodeOfKey,
  LEAGUE,
  allTeamCodes,
  findRecordByPlayer,
  IS_CAREER,
  CAREER_SEASON,
  appliedThreshold,
  pendingThreshold,
} from "./data.js";
import { isTeamCodeActive, twinTeamCode } from "./team-eras.js";
import { searchPlayersExcluding, qualifyingPlayerPool, fullPlayerPool } from "./search.js";
import { CONFERENCES, LINEMATE_POSITIONS } from "./config.js";
import { render } from "./render.js";
import { refreshOpenScoutCards, scoutCards, closeScoutCard, retargetScoutCard } from "./scout-card.js";
import {
  refreshOpenLinemateCards,
  clearLinemateCards,
  linemateCards,
  closeLinemateCard,
  retargetLinemateCard,
} from "./linemate-card.js";
import { workspaceSingles, mergeCards, refreshOpenMergeCards, distinctWorkspacePlayers } from "./merge-card.js";
import { forgetAxes, forgetView, rememberAxes, rememberedAxes, rememberedView, rememberView } from "./preferences.js";
import {
  clearWorkspace,
  showMergeInvalidationConfirm,
  renderPlayerCardsSpace,
  removePinnedPlayers,
} from "./workspace.js";
import {
  evaluatePinnedImpact,
  mayApplyWithoutConfirm,
  impactConfirmMessage,
  partitionByEligibility,
  removedPlayersNotice,
  resolveCarriedRecord,
  meetsThreshold,
  NFL_ALUMNI,
  PROSPECTS,
} from "./pinned-impact.js";

// True right after page load and right after a category switch — both cases
// where the threshold should snap to that category's configured default
// rather than carrying over a value from a different threshold_field scale
// (PR Opp vs Non Spike PB Snaps aren't comparable). Season/position changes
// within the same category leave this false, so the user's value persists.
// If the user manually edits the threshold slider/number while a category
// switch is still pending (not yet Applied), that's an explicit override —
// it clears this flag so applyFilters() doesn't clobber it with the new
// category's default.
export let resetThresholdOnNextRange = true;

// main.js's attachEvents() sets this directly on a category change and on a
// manual threshold edit — same reason every other cross-module write in
// this split goes through a setter, see data.js's header comment.
export function setResetThresholdOnNextRange(v) {
  resetThresholdOnNextRange = v;
}

// Players filter: full player name ("player", not the abbreviated display
// name) → record, in selection order. Live/pending like the Teams
// checklist — edited freely via chips, only takes effect on the chart once
// Apply snapshots it into appliedFilters.players (see currentFilterState()).
export const selectedPlayers = new Map();

// Below-threshold-matches popup (surfaces a name match that exists but
// doesn't clear the current threshold, rather than leaving that
// indistinguishable from "no such player" — see runPlayersSearch()). A
// generous cap since this is a scrollable popup, not the 8-item autocomplete
// dropdown — just enough to keep a single-letter query from dumping the
// whole pool into it. Exported since every Pinned Players search box
// (workspace.js/merge-card.js) reuses the same cap for its own below-
// threshold pass, see those files' run*Search() functions.
export const BELOW_THRESHOLD_TOP_K = 20;
let belowThresholdMatches = [];

export function currentFilterState() {
  return {
    category: els.category.value,
    season: els.season.value,
    position: els.position.value,
    xMetric: els.xMetric.value,
    yMetric: els.yMetric.value,
    threshold: els.thresholdNumber.value,
    // Career only: the second bar and which statuses are lit. Left out on a Season
    // page, so its state keeps its old shape.
    ...(IS_CAREER ? { prospectThreshold: els.thresholdProspectNumber.value, statuses: litStatusesText() } : {}),
    // Joined into a comparable string (not a bare array) so the `!==`
    // check in filtersArePending() works the same way it does for every
    // other primitive-valued control — two different array references
    // would never compare equal even with identical contents.
    teams: selectedTeamCodes().sort().join(","),
    players: Array.from(selectedPlayers.keys()).sort().join(","),
  };
}

// The lit Career statuses as a sorted comma string (comparable with `!==`, like teams).
// Empty while "Enable Status" is off: Status is then out of the highlight union.
export function litStatusesText() {
  if (!els.statusEnabled.checked) return "";

  const lit = [];
  if (els.statusJoined.checked) lit.push(NFL_ALUMNI);
  if (els.statusProspect.checked) lit.push(PROSPECTS);
  return lit.sort().join(",");
}

// One entry per threshold bar: the single bar of a Season page, or the NFL Alumni
// and Prospects pair on the Career page. `status` is what the bar judges
// (undefined on a Season page, where it judges every player).
function thresholdBars() {
  const bars = [{ slider: els.threshold, number: els.thresholdNumber, status: IS_CAREER ? NFL_ALUMNI : undefined }];
  if (IS_CAREER) {
    bars.push({ slider: els.thresholdProspect, number: els.thresholdProspectNumber, status: PROSPECTS });
  }
  return bars;
}

// The configured default of one bar: the season's number, or on Career the one of the bar's status.
function defaultThresholdOf(cat, bar) {
  const key = IS_CAREER ? bar.status : els.season.value;
  return cat.default_thresholds[key] ?? 0;
}

// Slider ceiling of one bar for a category's records at the pending position: the
// largest value of the bar's players, rounded up to ten (Career: of its own status).
function barMax(records, cat, bar) {
  const values = records
    .filter((r) => r.position === els.position.value && (bar.status === undefined || r.status === bar.status))
    .map((r) => r[cat.threshold_field])
    .filter((v) => v != null);
  const maxVal = values.length ? Math.max(...values) : 100;
  return Math.ceil(maxVal / 10) * 10;
}

// The season value the controls hold: a number, or the word Career.
function seasonValue() {
  return IS_CAREER ? CAREER_SEASON : Number(els.season.value);
}

// The Status button's label, like the Teams summary.
export function updateStatusSummary() {
  const joined = els.statusJoined.checked;
  const prospect = els.statusProspect.checked;
  if (!els.statusEnabled.checked) els.statusSummary.textContent = "Off";
  else if (joined && prospect) els.statusSummary.textContent = "All Status";
  else if (joined) els.statusSummary.textContent = NFL_ALUMNI;
  else if (prospect) els.statusSummary.textContent = PROSPECTS;
  else els.statusSummary.textContent = "No Status";

  // The button's name is its visible label, which no longer says "Status".
  els.statusBtn.setAttribute("aria-label", `Status: ${els.statusSummary.textContent}`);
}

export function openStatusDropdown() {
  els.statusDropdown.hidden = false;
  els.statusBtn.setAttribute("aria-expanded", "true");
}

export function closeStatusDropdown() {
  els.statusDropdown.hidden = true;
  els.statusBtn.setAttribute("aria-expanded", "false");
}

// The two bars do not follow the Status Filter: both stay fully usable whatever is lit,
// since a status that is off only dims its players and its bar still counts in the pool.
// With "Enable Status" off the dropdown is shut and greyed; its ticks are kept.
export function syncStatusBars() {
  if (!IS_CAREER) return;
  updateStatusSummary();

  const enabled = els.statusEnabled.checked;
  els.statusBtn.disabled = !enabled;
  if (!enabled) closeStatusDropdown();
}

// True when a pending bar differs from the applied one (either bar on Career).
function thresholdsChanged() {
  return (
    els.thresholdNumber.value !== appliedFilters.threshold ||
    (IS_CAREER && els.thresholdProspectNumber.value !== appliedFilters.prospectThreshold)
  );
}

// The state the pool checks judge, from the applied snapshot: its threshold as a number or pair.
function appliedPoolState() {
  return { ...appliedFilters, threshold: appliedThreshold() };
}

export function selectedTeamCodes() {
  return Array.from(els.teamsChecklist.querySelectorAll("input[type=checkbox]:checked")).map((cb) => cb.value);
}

// Teams and Players combine via union (CLAUDE.md's "Teams and Players
// filters combine via union" section) — a full 32-team selection highlights
// every player regardless of Players, which makes picking a specific player
// on top of it a no-op the user almost certainly didn't intend. Auto-resets
// Teams to none selected in exactly that one case. Deliberately scoped to
// the all-32 case only: a partial selection (even 5 or 31 teams) is a
// legitimate combination the user chose on purpose and must survive a
// player pick untouched — only ever called from the player-pick handler
// below, never from anywhere a partial selection should be left alone.
function resetTeamsIfAllSelected() {
  if (selectedTeamCodes().length !== allTeamCodes().length) return;
  els.teamsChecklist.querySelectorAll("input[type=checkbox]").forEach((cb) => (cb.checked = false));
  markNoTeamsSelected();
  updateTeamsSummary();
}

// `key` is the school's id, or on Career the id plus conference (see data.js).
export function teamOptionRow(key, checked = true) {
  const code = teamCodeOfKey(key);
  const label = document.createElement("label");
  label.className = "team-option";

  const cb = document.createElement("input");
  cb.type = "checkbox";
  cb.value = key;
  cb.checked = checked;

  const logo = document.createElement("img");
  logo.className = "team-option-logo";
  logo.src = logoSrc(code);
  logo.alt = "";
  logo.loading = "lazy";
  logo.onerror = () => logo.replaceWith(teamSwatch(code));

  const text = document.createElement("span");
  text.textContent = teamLabel(code);

  label.append(cb, logo, text);
  return label;
}

// The checklist's groups for a season: [{ title, sections: [{ title, codes }] }].
// The NFL's conferences and divisions are fixed (config.js); a college
// conference changes with the season (realignment), so those groups come from
// the metadata's per-season membership, one section per conference, with the
// schools by name. A conference with no school that season has no group.
// A team that moved and changed its code (OAK, then LV) is listed under the code
// of the chosen season only, from metadata.team_eras.
function teamGroups(season) {
  if (LEAGUE.teamGroups === "static") {
    return Object.entries(CONFERENCES).map(([conference, divisions]) => ({
      title: conference,
      sections: Object.entries(divisions).map(([division, codes]) => ({
        title: division,
        codes: codes.filter((code) => isTeamCodeActive(metadata.team_eras, code, Number(season))),
      })),
    }));
  }

  const conferenceOfTeam = (metadata.team_conferences && metadata.team_conferences[season]) || {};
  return metadata.conference_order
    .map((conference) => ({
      title: conference,
      sections: [
        {
          title: null,
          codes: Object.keys(conferenceOfTeam)
            .filter((code) => conferenceOfTeam[code] === conference)
            .sort((a, b) => teamName(teamCodeOfKey(a)).localeCompare(teamName(teamCodeOfKey(b)))),
        },
      ],
    }))
    .filter((group) => group.sections[0].codes.length > 0);
}

// What the user chose is kept across rebuilds, because a college season lists
// only its own schools. knownTeams/uncheckedTeams hold each seen school's last
// state; selectNewByDefault is whether a school shown for the first time starts
// checked -- the "All Teams" vs "none" mode. It is flipped ONLY by an explicit
// all/none action (the Teams "Select all"/"None" buttons and the player-pick
// auto-clear, through markAllTeamsSelected()/markNoTeamsSelected()), never
// inferred from how many boxes happen to be ticked. Inferring it from the DOM
// used to turn on schools the user never touched: a season whose every visible
// school happened to be ticked read as "All Teams", so moving to a bigger season
// ticked its new schools too.
const uncheckedTeams = new Set();
const knownTeams = new Set();
let selectNewByDefault = true;

// The Teams "None" button and the player-pick auto-clear: nothing is selected
// now, including schools this season does not list and ones not yet seen.
export function markNoTeamsSelected() {
  selectNewByDefault = false;
  knownTeams.forEach((key) => uncheckedTeams.add(key));
}

// The Teams "Select all" button: every school is selected, including ones not
// yet seen.
export function markAllTeamsSelected() {
  selectNewByDefault = true;
  uncheckedTeams.clear();
}

// A header for a group of teams in the checklist: a small box in the same gold
// as the team ticks (ticked, half-ticked or empty to match the group), then the
// group's name. It is a role="checkbox" button, not an <input>, so the code that
// reads the team ticks never counts it.
const groupToggleBoxes = new WeakMap();

function createGroupToggle(className, text, label) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `teams-group-toggle ${className}`;
  button.setAttribute("role", "checkbox");
  button.setAttribute("aria-checked", "false");
  button.setAttribute("aria-label", label);

  const box = document.createElement("span");
  box.className = "teams-group-box";
  box.setAttribute("aria-hidden", "true");

  const name = document.createElement("span");
  name.textContent = text;

  button.append(box, name);
  return button;
}

function syncGroupToggle(button) {
  const boxes = groupToggleBoxes.get(button) || [];
  const ticked = boxes.filter((cb) => cb.checked).length;
  const state = ticked === 0 ? "false" : ticked === boxes.length ? "true" : "mixed";
  button.setAttribute("aria-checked", state);
}

// Clicking selects every box of the group, or clears them when all are ticked.
// Other groups are left alone.
function bindGroupToggle(button, boxes) {
  groupToggleBoxes.set(button, boxes);
  syncGroupToggle(button);
  button.addEventListener("click", () => {
    const allChecked = boxes.every((cb) => cb.checked);
    boxes.forEach((cb) => (cb.checked = !allChecked));
    updateTeamsSummary();
    updatePendingState();
  });
}

export function populateTeamsChecklist(season) {
  // Capture the individual ticks the user made on the outgoing season's boxes
  // (those fire no event the sets listen to). An explicit all/none action has
  // already updated the sets through the markers above.
  els.teamsChecklist.querySelectorAll("input[type=checkbox]").forEach((cb) => {
    [cb.value, twinTeamCode(metadata.team_eras, cb.value)].filter(Boolean).forEach((code) => {
      knownTeams.add(code);
      if (cb.checked) uncheckedTeams.delete(code);
      else uncheckedTeams.add(code);
    });
  });
  els.teamsChecklist.innerHTML = "";

  const bySeason = LEAGUE.teamGroups === "by_season";
  els.teamsDropdown.classList.toggle("teams-dropdown--by-season", bySeason);

  teamGroups(season).forEach(({ title, sections }) => {
    const column = document.createElement("div");
    column.className = "teams-column";

    // The conference header (and the NFL's division headers) are buttons that
    // select a whole group, or clear it when every team in it is already ticked.
    const columnHeader = createGroupToggle("teams-column-header", title, `Toggle all of ${title}`);
    column.appendChild(columnHeader);

    const groupBoxes = [];
    sections.forEach((section) => {
      const group = document.createElement("div");
      group.className = "teams-division";
      const sectionBoxes = [];

      let divisionHeader = null;
      if (section.title) {
        divisionHeader = createGroupToggle(
          "teams-division-header",
          section.title,
          `Toggle all of ${title} ${section.title}`
        );
        group.appendChild(divisionHeader);
      }

      // Codes are already listed in order within each section above.
      section.codes.forEach((code) => {
        const key = String(code);
        const checked = knownTeams.has(key) ? !uncheckedTeams.has(key) : selectNewByDefault;
        const row = teamOptionRow(code, checked);
        const box = row.querySelector("input");
        sectionBoxes.push(box);
        groupBoxes.push(box);
        group.appendChild(row);
      });
      if (divisionHeader) bindGroupToggle(divisionHeader, sectionBoxes);
      column.appendChild(group);
    });

    bindGroupToggle(columnHeader, groupBoxes);
    els.teamsChecklist.appendChild(column);
  });

  updateTeamsSummary();
}

export function updateTeamsSummary() {
  els.teamsChecklist.querySelectorAll(".teams-group-toggle").forEach(syncGroupToggle);
  const selected = selectedTeamCodes();
  const total = allTeamCodes().length;
  if (selected.length === total) els.teamsSummary.textContent = "All Teams";
  else if (selected.length === 0) els.teamsSummary.textContent = "No Teams";
  else if (selected.length === 1) els.teamsSummary.textContent = teamName(teamCodeOfKey(selected[0]));
  else els.teamsSummary.textContent = `${selected.length} Teams`;
}

export function openTeamsDropdown() {
  els.teamsDropdown.hidden = false;
  els.teamsBtn.setAttribute("aria-expanded", "true");
}

export function closeTeamsDropdown() {
  els.teamsDropdown.hidden = true;
  els.teamsBtn.setAttribute("aria-expanded", "false");
}

// Players filter's own search — no point suggesting a chip that already
// exists, so it excludes whatever's already selected there.
export function searchPlayers(query, pool, topK = 8) {
  return searchPlayersExcluding(query, pool, new Set(selectedPlayers.keys()), topK);
}

export function renderPlayerChips() {
  els.playersChips.innerHTML = "";
  selectedPlayers.forEach((record, key) => {
    const label = record.abbr_name || record.player;
    const chip = document.createElement("span");
    chip.className = "player-chip";

    const text = document.createElement("span");
    text.textContent = label;

    const removeBtn = document.createElement("button");

    removeBtn.type = "button";
    removeBtn.className = "player-chip-remove";
    removeBtn.setAttribute("aria-label", `Remove ${label}`);
    removeBtn.textContent = "×";
    removeBtn.addEventListener("click", () => {
      selectedPlayers.delete(key);
      renderPlayerChips();
      updatePendingState();
    });

    chip.append(text, removeBtn);
    els.playersChips.appendChild(chip);
  });
  updatePlayersSummary();
}

// Mirrors updateTeamsSummary() — the collapsed button's label, shown while
// .players-panel is closed so the chip list itself never has to fit inside
// the collapsed button (see the control-players sizing comment above .control-players).
export function updatePlayersSummary() {
  const count = selectedPlayers.size;
  if (count === 0) els.playersSummary.textContent = "No Players";
  else if (count === 1) {
    const [[, record]] = selectedPlayers;
    els.playersSummary.textContent = record.abbr_name || record.player;
  } else els.playersSummary.textContent = `${count} Players`;
}

export function openPlayersPanel() {
  els.playersPanel.hidden = false;
  els.playersBtn.setAttribute("aria-expanded", "true");
  els.playersInput.focus();
}

export function closePlayersPanel() {
  els.playersPanel.hidden = true;
  els.playersBtn.setAttribute("aria-expanded", "false");
  hidePlayersDropdown();
}

export function hidePlayersDropdown() {
  els.playersDropdown.hidden = true;
  els.playersDropdown.innerHTML = "";
}

export function renderPlayersDropdown(matches) {
  els.playersDropdown.innerHTML = "";
  if (!matches.length && !belowThresholdMatches.length) {
    hidePlayersDropdown();
    return;
  }

  // Sits above the first normal candidate, not among them — it opens a
  // popup rather than picking a player, so it's styled/behaves distinctly
  // from a .player-option row. Renders only when there's at least one
  // below-threshold match; N mirrors whatever runPlayersSearch() just found.
  if (belowThresholdMatches.length > 0) {
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "below-threshold-toggle";
    toggle.textContent = `Below Threshold Matches (${belowThresholdMatches.length})`;
    toggle.addEventListener("click", () =>
      openBelowThresholdPopup(belowThresholdMatches, metadata[playerPoolCategory], (value, record) => {
        quickSetPlayersThreshold(value, record);
        runPlayersSearch();
      })
    );
    els.playersDropdown.appendChild(toggle);
  }

  matches.forEach((record) => {
    const opt = document.createElement("button");
    opt.type = "button";
    opt.className = "player-option";

    // Full name here (unlike the abbreviated chip label) — the dropdown is
    // a disambiguation UI where "Anderson" alone could mean several
    // players, so the full name plus team logo carries more identifying
    // context than the compact "W. Anderson Jr." the chip uses once picked.
    const name = document.createElement("span");
    name.className = "player-option-name";
    name.textContent = record.player;

    const team = document.createElement("span");
    team.className = "player-option-team";

    const logo = document.createElement("img");
    logo.className = "player-option-logo";
    logo.src = logoSrc(record.team);
    logo.alt = "";
    logo.loading = "lazy";
    logo.onerror = () => logo.replaceWith(teamSwatch(record.team));

    const code = document.createElement("span");
    code.textContent = teamLabel(record.team);

    team.append(logo, code);
    opt.append(name, team);
    opt.addEventListener("click", () => {
      selectedPlayers.set(record.player, record);
      resetTeamsIfAllSelected();
      renderPlayerChips();
      updatePendingState();
      els.playersInput.focus();
      // Keep the query text and dropdown alive instead of clearing/closing —
      // searchPlayers() already excludes just-picked players, so re-running
      // it surfaces the next-best matches for the same query (e.g. picking
      // "Chris Jones" out of a "Jones" search leaves DaQuan/Travis Jones in
      // the list) without the user having to retype the query per pick.
      runPlayersSearch();
    });

    els.playersDropdown.appendChild(opt);
  });

  els.playersDropdown.hidden = false;
}

export function runPlayersSearch() {
  const query = els.playersInput.value.trim();
  if (!query) {
    belowThresholdMatches = [];
    hidePlayersDropdown();
    return;
  }

  // Two independent passes, not one filtered afterward — searchPlayers()
  // over qualifyingPlayerPool() stays exactly as it was (the normal
  // dropdown's ranking must not shift just because this feature exists, see
  // fullPlayerPool()'s header comment). This second pass runs the same
  // fuzzy matcher against the unfiltered pool and keeps only what didn't
  // already clear the bar, so it can never overlap with the normal results.
  if (playerPoolCategory) {
    const cat = metadata[playerPoolCategory];
    const threshold = pendingThreshold();
    const fullMatches = searchPlayers(query, fullPlayerPool(), BELOW_THRESHOLD_TOP_K);
    belowThresholdMatches = fullMatches.filter((r) => !meetsThreshold(r, cat.threshold_field, threshold));
  } else {
    belowThresholdMatches = [];
  }

  renderPlayersDropdown(searchPlayers(query, qualifyingPlayerPool()));
}

// Single static overlay, repopulated per open — same convention as
// #merge-edit-overlay (see its header comment in index.html): no
// outside-click dismissal, closes only via its own Close button (wired once
// in main.js's attachEvents()). Shared by every search box with a below-
// threshold concept (the Players filter here, plus every Pinned Players
// search box in workspace.js/merge-card.js) rather than one popup per box —
// there's only ever one threshold control to quick-set regardless of which
// box's dropdown the toggle was clicked from. `matches` and `cat` are
// whatever that box's own run*Search() just computed; `onSetThreshold(value)`
// is called on the Set Threshold click, before the popup closes — it owns
// BOTH committing the value (setThresholdTo() for the Players filter's own
// pending-only behavior, applyThresholdImmediately() for every Pinned
// Players box, see that function's comment) AND re-running that box's own
// search afterward. Deliberately left entirely to the caller rather than
// hardcoded here, since the two commit strategies differ per caller and this
// popup has no business knowing which one applies.
export function openBelowThresholdPopup(matches, cat, onSetThreshold) {
  els.belowThresholdList.innerHTML = "";

  matches.forEach((record) => {
    const row = document.createElement("div");
    row.className = "below-threshold-row";

    const info = document.createElement("div");
    info.className = "below-threshold-row-info";

    const name = document.createElement("span");
    name.className = "player-option-name";
    name.textContent = record.player;

    const team = document.createElement("span");
    team.className = "player-option-team";
    const logo = document.createElement("img");
    logo.className = "player-option-logo";
    logo.src = logoSrc(record.team);
    logo.alt = "";
    logo.loading = "lazy";
    logo.onerror = () => logo.replaceWith(teamSwatch(record.team));
    const code = document.createElement("span");
    code.textContent = teamLabel(record.team);
    team.append(logo, code);

    const value = document.createElement("span");
    value.className = "below-threshold-row-value";
    value.textContent = `${record[cat.threshold_field]} ${cat.threshold_field}`;

    // Name on its own line (never truncated), team and snap count beneath.
    info.append(name, team, value);

    const setBtn = document.createElement("button");
    setBtn.type = "button";
    setBtn.className = "below-threshold-row-btn";
    setBtn.textContent = "Set Threshold";
    setBtn.addEventListener("click", () => {
      // Query text is left untouched (nothing in this flow writes to the
      // triggering box's own input) — onSetThreshold's own rerun surfaces
      // the just-qualified player the same way retyping the query would.
      onSetThreshold(record[cat.threshold_field], record);
      closeBelowThresholdPopup();
    });

    row.append(info, setBtn);
    els.belowThresholdList.appendChild(row);
  });

  els.belowThresholdOverlay.hidden = false;
}

export function closeBelowThresholdPopup() {
  els.belowThresholdOverlay.hidden = true;
  els.belowThresholdList.innerHTML = "";
}

// Clamp-and-sync core shared by setThresholdTo() (pending-only, Players
// filter) and applyThresholdImmediately() (commits immediately, Pinned
// Players — see below) — the filter is an inclusive `>=` (see
// qualifyingPlayerPool()), so a candidate's own metric value is already the
// minimum threshold that surfaces them, no off-by-one adjustment needed.
// Mirrors the manual slider/number-input handlers in main.js's attachEvents()
// (sync both controls, clamp to range, mark the value as an explicit
// override) rather than reimplementing that logic per caller. Neither
// caller's own appliedFilters/pool-refresh handling lives here — that's each
// one's own job, since they differ (stay pending vs. commit now).
function syncThresholdControls(value, record) {
  // On Career the bar that moves is the one of the player's own status.
  const bar = thresholdBars().find((b) => b.status === (record && record.status)) || thresholdBars()[0];
  const min = Number(bar.slider.min);
  const max = Number(bar.slider.max);
  const step = Number(bar.slider.step) || 1;
  const clamped = Math.min(Math.max(value, min), max);

  bar.number.value = clamped;
  // Slider snaps to the nearest step just to keep the handle in sync
  // visually — filtering itself reads the number input's value (the exact
  // value), same split as the manual number-input handler in main.js.
  bar.slider.value = min + Math.round((clamped - min) / step) * step;
  setResetThresholdOnNextRange(false);
}

// Sets the threshold to exactly `value`, staged as a pending edit like the
// manual slider/number-input handlers — the chart/Pinned Players search
// pools don't see it until Apply. Deliberately does NOT call
// runPlayersSearch() itself — every existing caller of this same clamp/sync/
// prune sequence (the manual handlers) leaves that to whatever's calling it,
// since a threshold edit doesn't always happen with the Players dropdown
// open.
export function setThresholdTo(value) {
  syncThresholdControls(value);
  prunePlayerSelections();
  updatePendingState();
}

// Pinned Players' own "Set Threshold" behavior (Below Threshold Matches,
// triggered from the Single Cards add-search or the Merge Create/Edit
// popups) — unlike setThresholdTo() above, this commits the new threshold
// immediately instead of staging it for the next Apply click. Pinned
// Players was never an Apply-gated area of the UI to begin with (Single/
// Merge Cards already take effect the moment you pick a player — see
// addPlayerToSingleCards()/submitCreateMergePopup()), so leaving a below-
// threshold quick-set stuck behind a full Apply — with its pool-change
// confirm and its Merge-Card-clearing side effect (see CLAUDE.md's
// "Pool-change invalidation") — forced a "back out of the Create/Edit
// popup, Apply, reopen the popup, redo the search" loop just to pull in one
// player below the bar. No refetch is needed either way — currentRecords
// already holds every threshold value (see data.js) — so this writes
// straight into appliedFilters (a threshold-only merge, every other
// currently-Applied field — category/season/position/axes/Teams/Players —
// is left exactly as it was, even if some of THOSE have their own unrelated
// pending edit sitting unapplied in the drawer right now) and refreshes
// every already-open card in place instead of invalidating the Workspace
// the way a normal Apply's threshold change does.
export function applyThresholdImmediately(value, record) {
  syncThresholdControls(value, record);
  commitPendingThreshold();
}

// Commits whatever is now in els.thresholdNumber into appliedFilters (a
// threshold-only merge) and refreshes the open cards in place. Shared by
// applyThresholdImmediately() and quickSetPlayersThreshold().
function commitPendingThreshold() {
  // Read back els.thresholdNumber.value (a string) rather than restating
  // `clamped` here, so appliedFilters.threshold is byte-for-byte what
  // currentFilterState() would have produced — that's what keeps
  // filtersArePending() from lighting the Apply button for a threshold that
  // in fact just got committed.
  setAppliedFilters({
    ...appliedFilters,
    threshold: els.thresholdNumber.value,
    ...(IS_CAREER ? { prospectThreshold: els.thresholdProspectNumber.value } : {}),
  });
  prunePlayerSelections();
  render();
  reconcileCarriedCards();
  refreshOpenScoutCards();
  refreshOpenLinemateCards();
  refreshOpenMergeCards();
  updatePendingState();
}

// The Players filter's Below Threshold "Set Threshold". Takes the Pinned
// Players fast lane (commit straight into appliedFilters, no confirm) only
// when the pending pool fields (season/category/position) equal the applied
// ones — otherwise the new threshold would be judged against a pool the chart
// isn't showing, so it just stays staged for Apply like every other pending
// edit. Teams / Players / axes edits don't matter here: Teams only highlights,
// and the commit is a threshold-only merge that leaves every other pending
// field untouched. Even then it must pass evaluatePinnedImpact(); "reset"
// (a pinned player would fall under the bar) also falls back to staging, so
// the normal Apply flow shows its usual confirm.
function quickSetPlayersThreshold(value, record) {
  syncThresholdControls(value, record);
  prunePlayerSelections();
  const poolMatchesApplied =
    els.category.value === appliedFilters.category &&
    els.season.value === appliedFilters.season &&
    els.position.value === appliedFilters.position;
  if (poolMatchesApplied && playerPoolCategory === appliedFilters.category) {
    const impact = evaluatePinnedImpact(
      appliedPoolState(),
      pendingPoolState(),
      distinctWorkspacePlayers(),
      playerPoolRecords,
      metadata[appliedFilters.category].threshold_field,
      openComparisons()
    );
    if (mayApplyWithoutConfirm(impact.outcome)) {
      commitPendingThreshold();
      return;
    }
  }
  updatePendingState();
}

function openComparisons() {
  return Array.from(mergeCards.values(), (e) => ({ id: e.id, memberKeys: e.memberKeys }));
}

// The final category/season/position/threshold combination the controls
// would apply right now (threshold already clamped by the controls).
function pendingPoolState() {
  return {
    category: els.category.value,
    season: els.season.value,
    position: els.position.value,
    threshold: pendingThreshold(),
  };
}

// After the applied slice/threshold moved but the Workspace was kept: re-point
// every surviving card at the player's row in the NEW applied slice (a player
// can change team between seasons), and drop floating cards whose player no
// longer exists at the applied position or clears the threshold (an unpinned
// plot-click card is the only kind that can be left over). Pinned players are
// guaranteed to resolve — evaluatePinnedImpact() checked them first.
function reconcileCarriedCards() {
  const field = appliedCategoryMeta().threshold_field;
  const threshold = appliedThreshold();
  // Pinned players are judged at the applied position only.
  const resolve = (name) => {
    const r = currentRecords.find((x) => x.player === name && x.position === appliedFilters.position);
    return r && meetsThreshold(r, field, threshold) ? r : null;
  };
  // A Player Card opened from a Linemate Card's "Card" button, and a Linemate
  // Card anchored on such a player, can belong to a teammate at another
  // position on the same line, so those follow the player along the whole line.
  const linePositions = LINEMATE_POSITIONS[appliedFilters.category] || [appliedFilters.position];
  const resolveOnLine = (name, entry) =>
    resolveCarriedRecord(currentRecords, name, entry.record.position, linePositions, threshold, field);
  Array.from(scoutCards.entries()).forEach(([key, entry]) => {
    const r = resolveOnLine(key, entry);
    if (r) retargetScoutCard(entry, r);
    else closeScoutCard(key);
  });
  Array.from(linemateCards.entries()).forEach(([key, entry]) => {
    const r = resolveOnLine(key, { record: entry.anchorRecord });
    if (r) retargetLinemateCard(entry, r);
    else closeLinemateCard(key);
  });
  workspaceSingles.forEach((_, key) => {
    const r = resolve(key);
    if (r) workspaceSingles.set(key, r);
  });
}

// One neutral, non-blocking toast shared by every notice. Several messages
// raised together are joined into one, so a later notice never replaces an
// earlier one before it can be read.
let noticeTimer = null;
// `warning` switches to the yellow variant, for notices about something being removed.
function showNotice(messages, { warning = false } = {}) {
  const text = messages.filter(Boolean).join(" ");
  if (!text) return;
  let el = document.getElementById("pinned-refresh-notice");
  if (!el) {
    el = document.createElement("div");
    el.id = "pinned-refresh-notice";
    el.className = "pinned-refresh-notice";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.classList.toggle("is-warning", warning);
  el.classList.add("is-visible");
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => el.classList.remove("is-visible"), 4000);
}

const pinnedRefreshNotice = (season) => `Pinned players updated to ${season} season data.`;

// Keeps the selected players who are still eligible and drops the rest, using
// the same eligibility rule as the Pinned Players invalidation
// (partitionByEligibility()), judged against the pending position and the
// current (already clamped) threshold. Call it only when a value has been
// COMMITTED: a slider release or number change, an Apply, a Set Threshold,
// or a category/season/position change via updatePlayerPool(). Never while a
// value is still being dragged or typed. A removed selection is not restored
// if the value moves back. Tells the user who was removed (toast) unless
// `notify` is false, in which case the caller shows the message itself.
// Returns the display names of the removed players.
export function prunePlayerSelections({ notify = true } = {}) {
  const hasPool = Boolean(playerPoolCategory);
  const { removed } = partitionByEligibility(
    Array.from(selectedPlayers.keys()),
    hasPool ? playerPoolRecords : [],
    els.position.value,
    pendingThreshold(),
    hasPool ? metadata[playerPoolCategory].threshold_field : null
  );
  if (!removed.length) return [];

  const names = removed.map((key) => {
    const record = selectedPlayers.get(key);
    return (record && (record.abbr_name || record.player)) || key;
  });
  removed.forEach((key) => selectedPlayers.delete(key));
  renderPlayerChips();
  if (notify) showNotice([removedPlayersNotice(names)], { warning: true });
  return names;
}

export function filtersArePending() {
  if (!appliedFilters) return false;
  const current = currentFilterState();
  return Object.keys(current).some((key) => current[key] !== appliedFilters[key]);
}

// Lights up the Apply button whenever any batched control (category,
// season, position, either axis, or threshold) holds a value the chart
// hasn't been rendered with yet — the only feedback the user gets now that
// none of these re-render on their own.
export function updatePendingState() {
  els.applyBtn.classList.toggle("pending", filtersArePending());
}

export function populateCategoryDependentControls() {
  const cat = currentCategoryMeta();

  // Positions
  els.position.innerHTML = "";
  Object.entries(cat.positions).forEach(([code, label]) => {
    const opt = document.createElement("option");
    opt.value = code;
    opt.textContent = `${label}`;
    els.position.appendChild(opt);
  });

  // Seasons (already sorted desc by the API) — rebuilding the <select>'s
  // options resets its value to whichever option lands first (the newest
  // season) unless we explicitly restore the previous selection, so a
  // category switch doesn't silently drag Season back to default along with
  // it. Only restored when the prior season still exists for the new
  // category; otherwise the browser's own first-option default stands.
  // cat.seasons holds numbers (straight from /api/metadata's JSON), but a
  // <select>'s own .value is always a string — String(s) here is what makes
  // the .includes() comparison below actually match.
  const previousSeason = els.season.value;
  els.season.innerHTML = "";
  cat.seasons.forEach((s) => {
    const opt = document.createElement("option");
    opt.value = s;
    opt.textContent = s;
    els.season.appendChild(opt);
  });
  if (cat.seasons.map(String).includes(previousSeason)) els.season.value = previousSeason;

  // Metrics
  // A metric flagged `chartable: false` (Batted Pass Rate) is ranked on the cards but never plotted.
  const metricKeys = Object.keys(cat.metrics).filter((key) => cat.metrics[key].chartable !== false);
  [els.xMetric, els.yMetric].forEach((select) => {
    select.innerHTML = "";
    metricKeys.forEach((m) => {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      select.appendChild(opt);
    });
  });
  chooseDefaultAxes(metricKeys);
  applyRememberedAxes();

  els.thresholdFieldLabel.textContent = thresholdFieldLabel(cat);
  els.thresholdProspectFieldLabel.textContent = thresholdFieldLabel(cat);
}

// The chartable metrics of the category now selected.
function chartableMetricKeys() {
  const metrics = currentCategoryMeta().metrics;
  return Object.keys(metrics).filter((key) => metrics[key].chartable !== false);
}

// The curated pair of the category now selected. Each branch checks both metrics exist, so a
// renamed metric never throws.
function chooseDefaultAxes(metricKeys) {
  const { x, y } = defaultAxes(els.category.value, metricKeys);
  els.xMetric.value = x;
  els.yMetric.value = y;
}

function defaultAxes(category, metricKeys) {
  // Distinct defaults, mirroring the pipeline's canonical query pairs.
  // Anything else falls back to generic non-TPS-vs-TPS heuristic.
  if (category === "pass_rush" && metricKeys.includes("Win Rate") && metricKeys.includes("TPS PRP")) {
    return { x: "Win Rate", y: "TPS PRP" };
  }

  if (category === "pass_block" && metricKeys.includes("TPS Proportion %") && metricKeys.includes("TPS PBE")) {
    return { x: "TPS Proportion %", y: "TPS PBE" };
  }

  return {
    x: metricKeys.find((m) => !m.startsWith("TPS")) || metricKeys[0],
    y: metricKeys.find((m) => m.startsWith("TPS")) || metricKeys[1] || metricKeys[0],
  };
}

// Called when the axes are applied. A pair that is just the category's default is not stored
// (the entry is dropped), so "remembered" always means "different from the default" and a later
// change of the curated default still reaches everyone who never chose anything else.
export function rememberAppliedAxes() {
  const { category, position, xMetric, yMetric } = currentFilterState();
  const fallback = defaultAxes(category, chartableMetricKeys());

  if (xMetric === fallback.x && yMetric === fallback.y) forgetAxes(category, position);
  else rememberAxes(category, position, xMetric, yMetric);
}

function hasOption(select, value) {
  return [...select.options].some((option) => option.value === value);
}

// Called when the filters are applied. The first category with its first position is what the page
// opens on anyway, so that pair is dropped instead of stored; a later change of what comes first
// then still reaches everyone who never chose anything else.
export function rememberAppliedView() {
  const { category, position } = currentFilterState();
  const firstCategory = els.category.options[0].value;
  const firstPosition = Object.keys(currentCategoryMeta().positions)[0];

  if (category === firstCategory && position === firstPosition) forgetView();
  else rememberView(category, position);
}

// The first load's version of populateCategoryDependentControls(): the category and position
// remembered for this View are chosen before the first slice is fetched, so the page never loads
// the default slice and then a second one. The order is category, position, then that pair's axes.
// A remembered value the page no longer offers is ignored.
export function populateControlsForFirstLoad() {
  const remembered = rememberedView();
  if (remembered && hasOption(els.category, remembered.category)) els.category.value = remembered.category;

  populateCategoryDependentControls();

  if (remembered && hasOption(els.position, remembered.position)) {
    els.position.value = remembered.position;
    // Not the previous position's pair: a position with nothing remembered shows its category default.
    chooseDefaultAxes(chartableMetricKeys());
    applyRememberedAxes();
  }
}

// Puts the X / Y pair remembered for the category and position now selected over the defaults.
// Nothing happens when none is remembered, or when either metric is no longer offered (a
// metric that was renamed or dropped), so the axes stay as they are.
export function applyRememberedAxes() {
  const remembered = rememberedAxes(els.category.value, els.position.value);
  if (!remembered) return;

  const metricKeys = chartableMetricKeys();
  if (!metricKeys.includes(remembered.x) || !metricKeys.includes(remembered.y)) return;

  els.xMetric.value = remembered.x;
  els.yMetric.value = remembered.y;
}

export async function loadCurrentSlice() {
  const category = els.category.value;
  const season = seasonValue();
  // setCurrentSlice() replaces the original's direct `currentRecords =`/
  // `currentSliceCategory =` assignments — data.js owns that state now, and
  // ES modules don't let an importer reassign an imported `let` (see
  // data.js's header comment). Same two assignments, same order, same
  // timing.
  setCurrentSlice(await fetchSlice(category, season), category);
  updateThresholdRange();
}

// Mirrors loadCurrentSlice(), but for whatever category/season the controls
// are pending on right now, and never touches currentRecords/
// currentSliceCategory/updateThresholdRange — those stay reserved for the
// last Applied slice the chart is actually showing. Fired on every
// category/season/position change (see attachEvents()) so the Players
// dropdown always searches the position currently selected, e.g. switching
// from ED to DI immediately drops ED-only players like Derick Hall from the
// suggestions and starts surfacing DI players like Dexter Lawrence instead,
// without waiting for Apply. Also keeps the threshold number box's clamp
// ceiling live via updatePendingThresholdMax() below — see that function's
// own comment for why.
export async function updatePlayerPool() {
  const category = els.category.value;
  const season = seasonValue();
  // setPlayerPool() — see the comment in loadCurrentSlice() above.
  setPlayerPool(await fetchSlice(category, season), category);
  updatePendingThresholdMax();
  prunePlayerSelections();
  runPlayersSearch();
}

// Live counterpart to updateThresholdRange()'s max calculation below, but
// sourced from playerPoolRecords (the pending category/season/position's
// already-fetched data, kept live by updatePlayerPool() above) instead of
// currentRecords (Apply-gated). Two independent reasons this function
// reassigns .max/.value, checked in priority order below:
//
// 1. resetThresholdOnNextRange is still true — a Category switch or an
//    ongoing↔historical Season switch is still pending. A Category switch
//    already ran resetThresholdToCategoryDefault() synchronously (a rough
//    placeholder — it can only grow .max just far enough to fit the new
//    default off whatever pending data was already on hand, not this
//    slice's real max); a Season switch deliberately skips that synchronous
//    call entirely (see main.js's season "change" handler) and leaves
//    *everything* pending until here. Either way, this is the first point
//    where this slice's real fetched data is actually available, so it's
//    where the real default+max get applied, together, in one write. Doing
//    both atomically — rather than a value now / max later two-step — is
//    what avoids ever rendering a wrong intermediate frame: the old
//    two-step version could pin the slider handle at the far-right edge
//    for however long the fetch took (whenever the placeholder max landed
//    right on the new value) and then visibly snap back once corrected.
// 2. No reset is pending, but the current value no longer fits the newly
//    computed max — a real, if smaller, correction (e.g. Position swapped
//    into a narrower pool). Falls back to this season's configured default
//    rather than the raw pool max (see the comment inline below).
//
// Neither case touches .max for a swap that changes nothing (e.g. one
// historical season to another, sharing DEFAULT_THRESHOLDS' one static
// value) — a native range input's handle position is purely value/max, so
// touching .max unconditionally on every pending swap (the very first
// version of this function) visibly slid the bar even when the number box
// read identically before and after. Guarded on playerPoolCategory rather
// than els.category.value for the same race-safety reason
// runPlayersSearch()/openBelowThresholdPopup() above read it that way — an
// in-flight fetch for a category the user has since changed away from
// shouldn't get read as if it were current.
function updatePendingThresholdMax() {
  if (!playerPoolCategory) return;
  const cat = metadata[playerPoolCategory];

  // Each bar is judged alone (a Season page has one, the Career page two).
  thresholdBars().forEach((bar) => {
    const max = barMax(playerPoolRecords, cat, bar);

    if (resetThresholdOnNextRange) {
      const defaultValue = defaultThresholdOf(cat, bar);
      bar.slider.max = max;
      bar.number.max = max;
      bar.slider.value = Math.min(Math.max(defaultValue, 0), max);
      bar.number.value = bar.slider.value;
      return;
    }

    // Read the number box's own current value *before* touching .max below —
    // a native <input type="range">'s value auto-clamps to a lowered max the
    // instant it's assigned, so checking the slider's value afterward would
    // silently compare against an already-corrected number and skip clamping
    // the number box. The number box has no such auto-clamp, so it's the only
    // reliable "what was actually set before this ran" source here.
    const currentValue = Number(bar.number.value);
    if (currentValue > max) {
      const defaultValue = defaultThresholdOf(cat, bar);
      const fallback = Math.min(Math.max(defaultValue, 0), max);
      bar.slider.max = max;
      bar.number.max = max;
      bar.slider.value = fallback;
      bar.number.value = fallback;
    }
  });
}

export function updateThresholdRange() {
  const cat = currentCategoryMeta();
  const resetting = resetThresholdOnNextRange;

  thresholdBars().forEach((bar) => {
    // currentRecords holds every position in the category (see fetchSlice) —
    // barMax() scopes to the pending position (and, on Career, to the bar's
    // status), otherwise switching to a smaller-pool position would inherit a
    // max sized for a bigger one.
    const max = barMax(currentRecords, cat, bar);

    bar.slider.min = 0;
    bar.slider.step = 5;
    bar.number.min = 0;

    // .max is only reassigned inside the two branches below, not
    // unconditionally up front: the bar must not move unless the value
    // actually needs to (see updatePendingThresholdMax()).
    if (resetting) {
      const defaultValue = defaultThresholdOf(cat, bar);
      bar.slider.max = max;
      bar.number.max = max;
      bar.slider.value = Math.min(Math.max(defaultValue, 0), max);
    } else if (Number(bar.slider.value) > max) {
      // The user's value no longer fits: fall back to the configured default
      // rather than the new slice's raw max.
      const defaultValue = defaultThresholdOf(cat, bar);
      bar.slider.max = max;
      bar.number.max = max;
      bar.slider.value = Math.min(Math.max(defaultValue, 0), max);
    }
    // else: the current value still fits and nothing forced a reset, so the bar stays.

    bar.number.value = bar.slider.value;
  });

  if (resetting) resetThresholdOnNextRange = false;
}

// Fired immediately on a Category switch only (main.js's attachEvents()) —
// unlike every other Season/Position case in updateThresholdRange() above,
// which only clamps the user's existing value. A Category switch needs an
// *instant* correction because the outgoing and incoming threshold scales
// aren't comparable at all (PR Opp vs Non Spike PB Snaps) — leaving the
// outgoing category's number on screen even for the beat it'd take a fetch
// to resolve would be actively misleading (wrong units, not just a stale
// number). A Season switch has no such units mismatch, so it doesn't call
// this — see main.js's season "change" handler and
// updatePendingThresholdMax()'s matching branch for why it waits for real
// fetched data instead of guessing a placeholder here (guessing was tried;
// it could pin the slider at the far-right edge for however long the fetch
// took, then visibly snap back once corrected). Always snaps to the new
// category's configured default for whatever season is currently selected
// (see config/thresholds.py's resolve_default_threshold — a season may carry a static
// or dynamic default) and never tries to preserve whatever the user had
// set beforehand. The accurate slider max (which needs the new category's
// fetched data) still gets corrected as soon as it's available via
// updatePendingThresholdMax(), and again at Apply time via
// loadCurrentSlice()/updateThresholdRange() — this only fixes what's on
// screen immediately, as a rough placeholder. Sets both the slider and the
// number input together so they can never fall out of sync with each
// other, same as every other place both controls change at once.
export function resetThresholdToCategoryDefault() {
  const cat = currentCategoryMeta();

  thresholdBars().forEach((bar) => {
    const defaultValue = defaultThresholdOf(cat, bar);

    // The outgoing category's slider max may be smaller than the incoming
    // default (e.g. a narrow DL pool's max sitting below OL's default) —
    // extend it so the browser doesn't silently clamp the value we're about
    // to set. loadCurrentSlice() overwrites this with the real max at Apply.
    if (Number(bar.slider.max) < defaultValue) {
      bar.slider.max = defaultValue;
      bar.number.max = defaultValue;
    }

    bar.slider.value = defaultValue;
    bar.number.value = defaultValue;
  });
}

export function closeFiltersDrawer() {
  els.filtersDrawer.classList.remove("open");
  els.filtersToggle.setAttribute("aria-expanded", "false");
}

// The one entry point that turns pending control values into what's
// actually plotted — fires on Apply click or Enter in the threshold field,
// batching however many of category/season/position/axes/threshold the
// user changed since the last apply into a single fetch + render.
export async function applyFilters() {
  const sliceChanged =
    els.category.value !== appliedFilters.category ||
    els.season.value !== appliedFilters.season ||
    els.position.value !== appliedFilters.position;
  const seasonChanged = els.season.value !== appliedFilters.season;
  const pinned = distinctWorkspacePlayers();
  const workspaceNonEmpty = workspaceSingles.size > 0 || mergeCards.size > 0;

  // Same category + position, so whether pinned players carry over depends on
  // data: make sure playerPoolRecords is the pending season's slice (memoized
  // by sliceCache — the same fetch loadCurrentSlice() would make) and the
  // threshold control already holds the clamped/defaulted value for it
  // (updatePendingThresholdMax() runs inside updatePlayerPool()).
  if (
    els.category.value === appliedFilters.category &&
    els.position.value === appliedFilters.position &&
    (els.season.value !== appliedFilters.season || thresholdsChanged())
  ) {
    await updatePlayerPool();
  }

  // Judge the FINAL combination about to be applied, not each edit on its own
  // (see pinned-impact.js and CLAUDE.md's "Pool-change invalidation"). Axes /
  // Teams / Players never participate — none affect positionPool().
  const impact = evaluatePinnedImpact(
    appliedPoolState(),
    pendingPoolState(),
    pinned,
    playerPoolRecords,
    metadata[els.category.value].threshold_field,
    openComparisons()
  );
  const outcome = impact.outcome;

  if (outcome === "reset" || outcome === "partial") {
    if (workspaceNonEmpty) {
      const label = (key) => {
        const r = findRecordByPlayer(key);
        return (r && (r.abbr_name || r.player)) || key;
      };
      const proceed = await showMergeInvalidationConfirm(impactConfirmMessage(impact, label));
      if (!proceed) return; // Cancel aborts entirely — pending controls stay lit, nothing is fetched or cleared.
    }
    if (outcome === "reset") {
      clearWorkspace();
      if (sliceChanged) clearLinemateCards();
    } else {
      // Only the players who don't fit go; survivors are re-pointed at the
      // new slice by reconcileCarriedCards() below, same as a "refresh".
      removePinnedPlayers(impact);
    }
  }

  if (sliceChanged) {
    await loadCurrentSlice(); // may also reset/clamp the threshold controls
  }

  // A season/position/category switch (or a threshold edit that slipped in
  // without a live prune) can leave stale chips pointing at players outside
  // the new qualifying pool — drop them before snapshotting into
  // appliedFilters so the chart never highlights a player who isn't there.
  // The toast is held back so it can be joined with the pinned-players one.
  const removedByApply = prunePlayerSelections({ notify: false });
  // setAppliedFilters() replaces the original's direct `appliedFilters =`
  // assignment — see the comment in loadCurrentSlice() above for why.
  setAppliedFilters(currentFilterState());
  rememberAppliedAxes();
  rememberAppliedView();
  closeFiltersDrawer();
  render();
  // Carry surviving cards to the applied slice, then refresh their numbers
  // against it. All no-ops after a "reset" (everything already closed), and
  // for a pure axes-only Apply (a card's stat rows don't depend on which
  // metrics are plotted).
  reconcileCarriedCards();
  refreshOpenScoutCards();
  refreshOpenLinemateCards();
  refreshOpenMergeCards();
  renderPlayerCardsSpace();
  showNotice(
    [
      removedPlayersNotice(removedByApply),
      seasonChanged && (outcome === "refresh" || outcome === "partial") && pinned.size
        ? pinnedRefreshNotice(appliedFilters.season)
        : "",
    ],
    { warning: removedByApply.length > 0 }
  );
  updatePendingState();
}
