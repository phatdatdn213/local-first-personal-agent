import assert from "node:assert/strict";
import test from "node:test";
import {
  apply, beginWeeklyBattle, bossAllowance, claimWeeklyWin, claimWork, emptyProgress,
  localDay, openBattle, profile, restoreProgress, weeklyEncounter, workStatus,
} from "../../src/interfaces/static/life-journey/game.js";
import { findMatches, tileCounts, validMoves } from "../../src/interfaces/static/life-journey/board.js";
import { advancePuzzle, pushPuzzle, startPuzzle } from "../../src/interfaces/static/life-journey/puzzle.js";

const now = new Date("2026-12-15T12:00:00+07:00");
const { week } = weeklyEncounter(now);
const day = localDay(now);
const todo = { key: "todo:11", title: "Todo", kind: "todo", ready: true, required: true };
const calendar = { key: "calendar:11", title: "Lịch", kind: "calendar", ready: true, required: true };
const snapshot = { day, complete_snapshot: true, items: [todo, calendar] };

test("live snapshot gates confirmation, duplicate rewards and the weekly bonus", () => {
  const state = emptyProgress();
  assert.equal(profile(state).xp, 0);
  assert.equal(apply(state, "demo_xp", 10), null);
  assert.equal(claimWork(state, snapshot, "todo:19", "work", now), null);
  assert.equal(claimWork(state, { ...snapshot, day: day - 1 }, todo.key, "work", now), null);
  assert.equal(claimWork(state, { ...snapshot, items: [{ ...todo, ready: false }] }, todo.key, "work", now), null);
  const first = claimWork(state, snapshot, todo.key, "study", now);
  assert.equal(profile(first).int, 5);
  assert.equal(claimWork(first, snapshot, todo.key, "work", now), null);
  assert.equal(workStatus(first, snapshot).completed, 1);
  assert.equal(bossAllowance(first, week).total, 3);
  const second = claimWork(first, snapshot, calendar.key, "work", now);
  assert.equal(profile(second).gold, 5);
  assert.equal(profile(second).xp, 40);
  assert.equal(bossAllowance(second, week).total, 4);
  assert.equal(bossAllowance(second, week + 1).total, 3);
  assert.deepEqual(restoreProgress([...second.log].reverse()), second);
});

test("no empty or truncated day can unlock a bonus", () => {
  const state = emptyProgress();
  assert.equal(workStatus(state, { ...snapshot, items: [] }).full, false);
  const claim = claimWork(state, { ...snapshot, items: [todo], complete_snapshot: false }, todo.key, "work", now);
  assert.equal(bossAllowance(claim, week).total, 3);
});

test("integrated board starts balanced and settles a real move against the weekly guard", () => {
  const initial = emptyProgress();
  const preview = startPuzzle(openBattle(initial, now), 123);
  assert.deepEqual(Object.values(tileCounts(preview.grid.board)).sort(), [6, 6, 6, 7]);
  assert.equal(findMatches(preview.grid.board).cells.length, 0);
  const started = beginWeeklyBattle(initial, preview, now);
  assert.equal(bossAllowance(started.progress, week).remaining, 2);
  const pushed = pushPuzzle(started.battle, validMoves(started.battle.grid.board)[0]);
  assert.equal(pushed.phase, "skill");
  assert.deepEqual(tileCounts([...pushed.grid.board, ...pushed.grid.bag]), {
    sword: 10, shield: 10, heart: 10, bolt: 10,
  });
  assert.equal(advancePuzzle(pushed).current, "enemy");
  assert.equal(claimWeeklyWin(started.progress, pushed), null);
});
