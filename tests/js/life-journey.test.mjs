import assert from "node:assert/strict";
import test from "node:test";
import {
  activeTitle, apply, archiveCharacter, beginWeeklyBattle, bossAllowance, bossEggForWeek, bosses, bossForWeek, claimWeeklyWin,
  claimWork, companion, consumePotion, emptyProgress, selectedCareer, sharedBossContext, settleMerchantSpend, weeklyStock, potions,
  localDay, nextPromotion, openBattle, profile, restoreProgress, weeklyEncounter, weeklyPath, workRewardLabel, workStatus,
} from "../../src/interfaces/static/life-journey/game.js";
import { findMatches, tileCounts, validMoves } from "../../src/interfaces/static/life-journey/board.js";
import { advancePuzzle, castPuzzle, drinkPuzzlePotion, resolveMerchantOffer, chooseMove, enemyPuzzle, enemySkillChoice, pushPuzzle, skillOptions, startPuzzle } from "../../src/interfaces/static/life-journey/puzzle.js";
import { enemySkillPreview } from "../../src/interfaces/static/life-journey/puzzle-skills.js";

const now = new Date("2026-12-15T12:00:00+07:00");
const { week } = weeklyEncounter(now);
const day = localDay(now);
const todo = { key: "todo:11", title: "Todo", kind: "todo", ready: true, required: true };
const calendar = { key: "calendar:11", title: "Lịch", kind: "calendar", ready: true, required: true };
const snapshot = { day, complete_snapshot: true, items: [todo, calendar] };

test("reward labels show what the selected category actually grants", () => {
  assert.equal(workRewardLabel("general"), "+20 EXP");
  assert.equal(workRewardLabel("work"), "+20 EXP · +10 vàng");
  assert.equal(workRewardLabel("gym"), "+20 EXP · +2 STR · +1 DEX");
  assert.equal(workRewardLabel("work", { category: "work" }), "+20 EXP · +5 vàng");
  assert.equal(workRewardLabel("work", { category: "work", steepXp: true }), "+40 EXP · +5 vàng");
});

test("a small task grants 5 EXP and 2 gold once, including after reload", () => {
  const claimed = claimWork(emptyProgress(), snapshot, todo.key, "small", now);
  assert.equal(workRewardLabel("small"), "+5 EXP · +2 vàng");
  assert.equal(profile(claimed).xp, 5);
  assert.equal(profile(claimed).gold, 2);
  const restored = restoreProgress([...claimed.log].reverse());
  assert.deepEqual(restored, claimed);
  assert.equal(claimWork(restored, snapshot, todo.key, "small", now), null);
});

test("new work rewards coexist with old receipts after reload", () => {
  const old = restoreProgress([{ action: "work_reward", id: "todo:10", day, category: "work", steepXp: true }]);
  assert.equal(profile(old).xp, 40);
  assert.equal(profile(old).gold, 5);
  const next = claimWork(old, snapshot, todo.key, "work", now);
  const restored = restoreProgress([...next.log].reverse());
  assert.deepEqual(restored, next);
  assert.equal(profile(restored).xp, 60);
  assert.equal(profile(restored).gold, 15);
});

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
  assert.equal(profile(second).gold, 10);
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

test("weekly draws stay within the class tier and starting a guard locks its boss across promotion and reload", () => {
  const initial = emptyProgress();
  assert.equal(bosses.length, 60);
  assert.equal(new Set(bosses.map(({ id }) => id)).size, bosses.length);
  assert.equal(new Set(bosses.map(({ title }) => title)).size, bosses.length);
  const guardIds = new Set();
  for (const rank of [0, 1, 2, 3, 4]) {
    const state = { ...initial, rank };
    const draws = Array.from({ length: 120 }, (_, offset) => bossForWeek(week + offset, state));
    assert.ok(draws.every((boss) => boss.tier === rank));
    assert.equal(new Set(draws.map(({ id }) => id)).size, 12);
    assert.equal(new Set(draws.map(({ skills }) => skills[0])).size, 12);
    assert.deepEqual(draws.map((_, offset) => bossForWeek(week + offset, state)), draws);
    draws.forEach((boss, offset) => {
      const [first, second, last] = weeklyPath(week + offset, state);
      assert.equal(last, boss);
      assert.notEqual(first.id, second.id);
      guardIds.add(first.id);
      guardIds.add(second.id);
    });
  }
  assert.equal(guardIds.size, 84);
  let progress = initial;
  for (let id = 1; id <= 72; id += 1) {
    progress = apply(progress, "work_reward", `todo:${id}`, { day, category: "general" });
  }
  const lineup = weeklyPath(week, progress).slice(0, 2).map(({ id }) => id);
  const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
  const selected = started.battle.bossId;
  progress = apply(started.progress, "enlist", "warden");
  assert.equal(openBattle(progress, now).bossId, selected);
  const reloaded = restoreProgress([...progress.log].reverse());
  assert.equal(openBattle(reloaded, now).bossId, selected);
  assert.deepEqual(weeklyPath(week, reloaded).slice(0, 2).map(({ id }) => id), lineup);
  assert.equal(bossForWeek(week + 1, progress).tier, 1);
  const legacy = restoreProgress([{ action: "guard_attempt_1", id: week }]);
  assert.equal(bossForWeek(week, legacy).id, bossForWeek(week).id);

  const savedId = ["librarian", "guardian", "hunter"].find((id) => id !== selected);
  assert.equal(apply(initial, "guard_attempt_1", week, { bossId: savedId }), null);
  const savedAttempt = { action: "guard_attempt_1", id: week, bossId: savedId };
  const restored = restoreProgress([savedAttempt]);
  assert.equal(bossForWeek(week, restored).id, savedId);
  assert.equal(bossAllowance(restored, week).remaining, 2);
  assert.deepEqual(weeklyPath(week, restored).slice(0, 2), bossForWeek(week, restored).guardPools.map(([guard]) => guard));
  assert.equal(restoreProgress([{ ...savedAttempt, bossId: `${savedId}-1` }]).log.length, 0);
});

test("the weekly lineup survives a loss and a guard win, with distinct guard IDs per stage", () => {
  const initial = emptyProgress();
  const path = weeklyPath(week, initial);
  const ids = path.slice(0, 2).map(({ id }) => id);
  const started = beginWeeklyBattle(initial, openBattle(initial, now), now);
  assert.deepEqual(started.progress.log[0].guardIds, ids);
  assert.equal(bossAllowance(started.progress, week).remaining, 2);
  assert.equal(claimWeeklyWin(started.progress, { ...started.battle, outcome: "lost" }), null);

  const replayed = restoreProgress([...started.progress.log].reverse());
  assert.equal(openBattle(replayed, now).id, ids[0]);
  const retry = beginWeeklyBattle(replayed, openBattle(replayed, now), now);
  assert.equal(bossAllowance(retry.progress, week).remaining, 1);
  const won = claimWeeklyWin(retry.progress, { ...retry.battle, outcome: "won" });
  assert.equal(bossAllowance(won, week).remaining, 2);
  const second = openBattle(won, now);
  assert.equal(second.id, ids[1]);
  assert.equal(second.stage, 1);
  assert.deepEqual(startPuzzle(second, 123).actors.enemy.skillIds, second.opponent.skills ?? ["enemy-bolt"]);
  assert.deepEqual(restoreProgress([...won.log].reverse()), won);

  const swapped = { ...started.progress.log[0], guardIds: ids.toReversed() };
  assert.equal(restoreProgress([swapped]).log.length, 0);
  assert.equal(apply(initial, swapped.action, swapped.id, swapped), null);
});

test("boss preview uses the same HP, Sấm costs and effects as its combat actor", () => {
  let progress = emptyProgress();
  progress = apply(apply(progress, "weekly_guard_1", week), "weekly_guard_2", week);
  const setup = openBattle(progress, now);
  const boss = setup.opponent;
  const battle = startPuzzle(setup, 123);
  assert.equal(battle.actors.enemy.maxHp, boss.hp);
  assert.equal(battle.actors.enemy.stats.dex, boss.stats.dex);
  assert.deepEqual(battle.actors.enemy.skillIds, boss.skills);
  for (const id of ["enemy-bolt", "enemy-bulwark", "enemy-gale"]) {
    const controlled = {
      ...battle, current: "enemy", actors: {
        ...battle.actors, enemy: { ...battle.actors.enemy, skillIds: [id], bolts: 3 },
      },
    };
    const skill = enemySkillPreview([id], boss.stats)[0];
    const result = castPuzzle(controlled, id);
    assert.equal(result.actors.enemy.bolts, 3 - skill.cost);
    if (id === "enemy-bolt") assert.equal(result.pending.enemy[0].amount, 2 + Math.floor(boss.stats.int / 2));
    if (id === "enemy-bulwark") assert.equal(result.actors.enemy.shield, 2 + boss.stats.vit);
    if (id === "enemy-gale") assert.equal(result.actors.enemy.dodge, 1);
  }
});

test("new boss skills use the shown costs and apply their own combat effects", () => {
  const checks = {
    "enemy-regrow": (battle) => assert.equal(battle.actors.enemy.roundRecovery, 5),
    "enemy-hex": (battle) => assert.equal(battle.actors.player.pressure, 3),
    "enemy-shell": (battle) => assert.equal(battle.actors.enemy.ward, 1),
    "enemy-siege": (battle) => assert.equal(battle.pending.enemy[0].amount, 6),
    "enemy-drain": (battle) => assert.equal(battle.actors.player.bolts, 1),
    "enemy-siphon": (battle) => {
      assert.equal(battle.actors.enemy.roundRecovery, 2);
      assert.equal(battle.pending.enemy[0].amount, 3);
    },
    "enemy-riposte": (battle) => {
      assert.equal(battle.actors.enemy.dodge, 1);
      assert.equal(battle.actors.enemy.riposte, 3);
    },
    "enemy-execute": (battle) => assert.equal(battle.pending.enemy[0].amount, 7),
    "enemy-tide": (battle) => {
      assert.equal(battle.actors.enemy.roundRecovery, 2);
      assert.equal(battle.actors.enemy.shield, 3);
    },
  };
  for (const boss of bosses.filter(({ tier }) => tier === 0)) {
    const [id] = boss.skills;
    if (!checks[id]) continue;
    const setup = { ...openBattle(emptyProgress(), now), opponent: boss, enemyMax: boss.hp };
    const battle = startPuzzle(setup, 123);
    battle.current = "enemy";
    Object.assign(battle.actors.enemy, { bolts: 6, hp: 8 });
    Object.assign(battle.actors.player, { bolts: 3, hp: 9 });
    const [skill] = skillOptions(battle, "enemy");
    assert.ok(skill.ready);
    assert.equal(enemySkillChoice(battle).id, id);
    const result = enemyPuzzle(battle);
    assert.equal(result.actors.enemy.bolts, 6 - skill.cost);
    checks[id](result);
    assert.equal(castPuzzle(result, id), result);
    battle.actors.enemy.bolts = skill.cost - 1;
    assert.equal(castPuzzle(battle, id), battle);
  }
});

test("boss families favor different matches on the same board", () => {
  const setup = openBattle(emptyProgress(), now);
  const options = { ...setup, stage: 2 };
  const battles = ["hunter", "guardian", "librarian"].map((id) => {
    const boss = bosses.find((entry) => entry.id === id);
    const battle = startPuzzle({ ...options, opponent: boss, enemyMax: boss.hp }, 21);
    battle.current = "enemy";
    battle.actors.enemy.stats = { ...options.attributes };
    return battle;
  });
  const moves = battles.map((battle) => chooseMove(battle));
  assert.deepEqual(moves.map(({ counts }) => counts), [
    { sword: 3, shield: 0, heart: 0, bolt: 0 },
    { sword: 0, shield: 3, heart: 0, bolt: 0 },
    { sword: 0, shield: 0, heart: 0, bolt: 3 },
  ]);
});


const replay = (progress) => restoreProgress([...progress.log].reverse());
const syntheticWork = (count, steepXp = false) => restoreProgress(Array.from({ length: count }, (_, index) => ({
  action: "work_reward", id: `todo:${index + 1}`, day, category: "work", ...(steepXp ? { steepXp } : {}),
})));

test("approved branches unlock on the actual character and replay without changing career mid-progression", () => {
  assert.equal(apply(syntheticWork(8), "career_base", "guardian"), null);
  assert.equal(apply(apply(syntheticWork(28), "career_base", "guardian"), "career_branch", "engineer"), null);
  for (const [base, branch, choice, ultimate] of [
    ["guardian", "engineer", "machine-guard", "career-overload"],
    ["monk", "druid", "druid-feral", "career-dual-form"],
    ["scholar", "mimic", "mimic-resonance", "career-greater-echo"],
  ]) {
    let progress = apply(syntheticWork(119), "career_base", base);
    assert.equal(apply(progress, "career_base", "swordsman"), null);
    assert.equal(apply(progress, "career_branch", "paladin"), null);
    progress = apply(progress, "career_branch", branch);
    progress = apply(progress, "career_choice", choice);
    assert.equal(selectedCareer(progress).level, 60);
    progress = apply(progress, "career_ultimate", branch);
    assert.equal(bossForWeek(week, progress).tier, 4);
    const lineup = weeklyPath(week, progress);
    for (let index = 0; index < 2; index++) {
      const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
      progress = claimWeeklyWin(started.progress, { ...started.battle, outcome: "won" });
    }
    const battle = startPuzzle(openBattle(progress, now), 44);
    assert.equal(battle.opponent.id, lineup[2].id);
    assert.equal(battle.actors.player.career.branch.id, branch);
    const skill = skillOptions(battle, "player").find(({ id }) => id === ultimate);
    assert.ok(skill, ultimate);
    if (branch === "mimic" && battle.career.mimic) {
      assert.equal(skill.cost, battle.career.mimic.cost + 3);
      assert.equal(openBattle(progress, now, "unknown"), null);
    }
    assert.deepEqual(replay(progress), progress);
  }
});

test("guard eggs and boss chest rewards survive reload and unopened chests expire", () => {
  let progress = emptyProgress();
  for (let stage = 0; stage < 2; stage++) {
    const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
    progress = claimWeeklyWin(started.progress, { ...started.battle, outcome: "won", captured: stage === 0 });
  }
  const eggId = `${week}:0`;
  const originalGuard = weeklyPath(week, progress)[0];
  assert.equal(companion(progress, eggId).rank, null);
  progress = apply(progress, "hatch_pet", eggId, { roll: 0.99 });
  assert.equal(companion(progress, eggId).rarity, "legendary");
  progress = apply(progress, "equip_pet", eggId);
  assert.equal(startPuzzle(openBattle(progress, now), 19).actors.player.petSkill.id, companion(progress, eggId).skill.id);
  const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
  progress = apply(started.progress, "weekly_boss", week, { chestRoll: 0, eggRoll: 0 });
  assert.equal(bossEggForWeek(progress, week).guard.id, originalGuard.id);
  assert.equal(progress.weeklyChests[week].tier, 0);
  assert.equal(apply(progress, "open_chest", week, { now: new Date("2026-12-22T12:00:00+07:00") }), null);
  progress = apply(progress, "open_chest", week, { now, itemRoll: 0 });
  assert.ok(progress.owned.includes(progress.weeklyChests[week].reward.itemId));
  assert.equal(apply(progress, "open_chest", week, { now }), null);
  const title = activeTitle(progress);
  assert.ok(title.badge);
  progress = apply(progress, "wear_title", null);
  assert.equal(activeTitle(progress), undefined);
  assert.deepEqual(replay(progress), progress);
});

test("legacy purchase effects survive reload, and the modern shop equips only one item per slot", () => {
  let progress = apply(syntheticWork(40), "buy", "notebook");
  assert.equal(profile(progress).int, 6);
  const offer = weeklyStock(week).find(({ id }) => id !== "notebook" && id !== "gloves" && id !== "boots");
  assert.equal(weeklyStock(week).length, 5);
  progress = apply(progress, "buy_weekly", offer.id, { now, week });
  assert.ok(progress.owned.includes(offer.id));
  if (offer.position === "held") assert.notEqual(progress.equipped.held, offer.id);
  const legacyStats = profile(progress);
  progress = apply(progress, "equip", null, { position: "held" });
  assert.equal(profile(progress).int, legacyStats.int - 3);
  assert.deepEqual(replay(progress), progress);
});

test("merchant payments and potions debit the weekly inventory once and never debit practice", () => {
  let progress = apply(syntheticWork(59), "career_base", "emissary");
  progress = apply(progress, "career_branch", "merchant");
  progress = apply(progress, "career_choice", "big-spend");
  const balance = profile(progress).gold;
  progress = apply(progress, "buy_potion", "small-potion");
  assert.equal(profile(progress).gold, balance - 40);
  const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
  progress = started.progress;
  const battle = startPuzzle(started.battle, 4);
  battle.current = "player";
  battle.actors.player.hp -= 3;
  const afterPotion = drinkPuzzlePotion(battle, potions[0]);
  assert.ok(afterPotion.potionUsed);
  progress = consumePotion(progress, battle, "small-potion");
  assert.equal(consumePotion(progress, battle, "small-potion"), null);
  const tossed = castPuzzle(afterPotion, "career-coin");
  assert.ok(tossed.merchantOffer);
  const paid = settleMerchantSpend(progress, afterPotion, tossed);
  assert.equal(profile(paid).gold, profile(progress).gold - 10);
  assert.equal(settleMerchantSpend(paid, afterPotion, tossed), null);
  const spent = resolveMerchantOffer(tossed, "big-spend");
  const doublePaid = settleMerchantSpend(paid, tossed, spent);
  assert.equal(profile(doublePaid).gold, profile(progress).gold - 20);
  assert.equal(settleMerchantSpend(doublePaid, tossed, { ...spent, practice: true }), doublePaid);
  assert.deepEqual(replay(doublePaid), doublePaid);
});


test("new rewards follow the demo EXP curve and unlock careers at the advertised level", () => {
  const progress = syntheticWork(2, true);
  const cared = apply(progress, "work_reward", "todo:3", { day, category: "care" });
  assert.equal(profile(cared).level, 1);
  assert.equal(profile(cared).levelXp, 90);
  assert.equal(profile(cared).threshold, 100);
  const studied = apply(cared, "work_reward", "todo:4", { day, category: "study" });
  assert.equal(profile(studied).level, 2);
  assert.equal(profile(studied).levelXp, 10);
  assert.equal(profile(studied).threshold, 115);
  assert.deepEqual(replay(studied), studied);

  const beforeCareer = syntheticWork(35, true);
  assert.equal(nextPromotion(beforeCareer).remainingXp, 40);
  assert.equal(apply(beforeCareer, "career_base", "guardian"), null);
  const afterCareer = apply(syntheticWork(36, true), "career_base", "guardian");
  assert.equal(profile(afterCareer).level, 10);
  assert.equal(profile(afterCareer).threshold, 235);
  assert.equal(apply(apply(syntheticWork(224, true), "career_base", "guardian"), "career_branch", "engineer"), null);
  const afterBranch = apply(apply(syntheticWork(225, true), "career_base", "guardian"), "career_branch", "engineer");
  assert.equal(profile(afterBranch).level, 30);
  assert.equal(profile(afterBranch).levelXp, 10);
  assert.equal(profile(afterBranch).threshold, 535);
});

test("old journal preserves class, level and EXP bar, then new rewards add at the new rate", () => {
  let progress = apply(syntheticWork(9), "enlist", "warden");
  assert.equal(profile(progress).level, 10);
  assert.equal(profile(progress).levelXp, 0);
  assert.equal(profile(progress).gold, 45);
  for (let stage = 0; stage < 2; stage++) {
    const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
    progress = claimWeeklyWin(started.progress, { ...started.battle, outcome: "won" });
  }
  const started = beginWeeklyBattle(progress, openBattle(progress, now), now);
  progress = apply(started.progress, "weekly_boss", week, { chestRoll: 0, eggRoll: 0 });
  const opened = apply(progress, "open_chest", week, { now, itemRoll: 0 });
  assert.equal(profile(opened).level, 10);
  assert.equal(profile(opened).levelXp, 60);
  assert.deepEqual(replay(opened), opened);
  const oldJournal = [...opened.log].reverse().map(({ steepXp, ...entry }) => entry);
  progress = restoreProgress(oldJournal);
  assert.equal(profile(progress).level, 13);
  assert.equal(profile(progress).levelXp, 0);
  assert.equal(progress.classId, "warden");
  assert.equal(progress.rank, 1);
  assert.equal(profile(progress).gold, profile(opened).gold);
  const updated = apply(progress, "work_reward", "todo:10", { day, category: "work" });
  assert.equal(profile(updated).level, 13);
  assert.equal(profile(updated).levelXp, 20);
  assert.equal(profile(updated).threshold, 280);
  assert.deepEqual(replay(updated), updated);
});


test("real rewards belong to the claiming character, with one claim and one weekly bonus across the roster", () => {
  const blank = emptyProgress();
  const a = claimWork(sharedBossContext(blank, [], now), snapshot, todo.key, "care", now);
  const availableToB = sharedBossContext(blank, [a], now);
  assert.equal(claimWork(availableToB, snapshot, todo.key, "work", now), null);
  assert.equal(profile(a).cha, 3);
  assert.equal(profile(availableToB).cha, 1);
  const b = claimWork(availableToB, snapshot, calendar.key, "work", now);
  assert.equal(profile(b).gold, 10);
  assert.equal(profile(a).gold, 0);
  assert.equal(bossAllowance(sharedBossContext(a, [b], now), week).total, 4);
  const archived = restoreProgress([archiveCharacter(a)]);
  assert.equal(profile(archived).xp, 0);
  const afterDeletion = sharedBossContext(b, [archived], now);
  assert.equal(claimWork(afterDeletion, snapshot, todo.key, "work", now), null);
});

test("sequential weekly fights share the locked opponents and debit the roster, while rewards remain personal", () => {
  const blank = emptyProgress();
  const view = (current, others) => sharedBossContext(current, others, now);
  const start = (progress) => beginWeeklyBattle(progress, openBattle(progress, now), now);
  const first = start(view(blank, []));
  const a = replay(claimWeeklyWin(first.progress, { ...first.battle, outcome: "won", captured: true }));
  const second = start(view(blank, [a]));
  assert.equal(second.battle.stage, 1);
  assert.equal(second.battle.bossId, first.battle.bossId);
  const b = replay(claimWeeklyWin(second.progress, { ...second.battle, outcome: "won" }));
  assert.equal(bossAllowance(view(blank, [a, b]), week).used, 0);
  assert.ok(companion(a, `${week}:0`));
  assert.equal(companion(b, `${week}:0`), null);
  const bossStart = start(view(blank, [a, b]));
  assert.equal(bossStart.battle.stage, 2);
  const c = replay(claimWeeklyWin(bossStart.progress, { ...bossStart.battle, outcome: "won" }));
  assert.ok(c.weeklyChests[week]);
  const archived = restoreProgress([archiveCharacter(c)]);
  const after = view(a, [b, archived]);
  assert.equal(bossAllowance(after, week).used, 1);
  assert.equal(openBattle(after, now), null);
  assert.equal(after.weeklyChests[week], undefined);
});

test("level points from new real rewards persist and can be allocated once", () => {
  let progress = emptyProgress();
  for (let index = 1; index <= 5; index++) {
    progress = apply(progress, "work_reward", `todo:${index}`, { day, category: "general" });
  }
  assert.equal(profile(progress).level, 2);
  assert.equal(profile(progress).statPoints, 1);
  assert.equal(profile(replay(progress)).statPoints, 1);
  const spent = apply(progress, "allocate_stat", "str");
  assert.equal(profile(spent).str, 4);
  assert.equal(profile(spent).statPoints, 0);
  assert.equal(apply(spent, "allocate_stat", "str"), null);
  assert.deepEqual(replay(spent), spent);
});
