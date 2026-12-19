import { classes } from './skills.js';
import { bosses, drawBoss, drawGuards } from './bosses.js';

import { companionAbilities, drawHatchRank, equipment, equipmentPositions, hatchRanks } from './equipment.js';
import { careerBases, careerBranches, coinTossPrice, merchantSupplies } from './career.js';
import { mimicSkillOptions } from './puzzle-skills.js';

export { bosses, classes };

export const stats = {
  int: { label: 'Trí tuệ', icon: '✦', help: 'Mỗi mốc 6 INT tăng hiệu quả kỹ năng phép và một số kỹ năng chiến thuật. Ví dụ Tia Sấm thêm 1 sát thương, Thiên Lôi thêm 2.' },
  str: { label: 'Sức mạnh', icon: '◆', help: 'Mỗi mốc 10 STR tăng 1 sát thương cho đợt ghép Kiếm đầu tiên trong lượt. Kỹ năng cận chiến cũng tăng sức mạnh theo các mốc này.' },
  dex: { label: 'Linh hoạt', icon: '❖', help: 'Bên có DEX cao hơn đi trước. Nếu bằng nhau, game bốc thăm. Kỹ năng dùng DEX mạnh thêm ở mỗi mốc 5 DEX. Tỉ lệ né đòn Kiếm bắt đầu từ 1% và tăng thêm 1 điểm phần trăm mỗi 3 DEX, tối đa 10%. Mỗi đợt Kiếm bốc né riêng sau khi xét Chặn và Né từ kỹ năng.' },
  vit: { label: 'Thể lực', icon: '♥', help: 'Nhân vật có 18 HP cơ bản. Mỗi mốc 5 VIT cộng 2 HP, đến tối đa 38 HP từ VIT. VIT cũng tăng Giáp của Dựng khiên.' },
  cha: { label: 'Thần thái', icon: '★', help: 'Ghép một dãy từ 4 ô trở lên gây Áp lực, làm yếu đợt Kiếm kế tiếp của đối thủ. Áp lực từ ghép ô bắt đầu ở 1, tăng thêm 1 mỗi mốc 10 CHA và tối đa 10. Tỉ lệ thu phục lính bắt đầu từ 5%, tăng 5 điểm phần trăm mỗi mốc 3 CHA và tối đa 75%.' },
  spi: { label: 'Tâm linh', icon: '☾', help: 'Mỗi mốc 4 SPI tăng 1 HP cho đợt ghép ô Hồi máu đầu tiên trong lượt. SPI cũng tăng hồi máu của Dưỡng thương và Giáp của Ấn hộ mệnh.' },
};

export const promotionLevels = [10, 30, 60, 120];
export const guardGold = 3;
export const bossEggDropChance = 2;
const bossEggId = (week) => `${week}:boss`;
export const opponentTrials = [
  { id: 'mica-gecko', family: 'mirror', stage: 0, label: 'Lính đánh liên hoàn' },
  { id: 'silver-fencer', family: 'mirror', stage: 1, label: 'Lính phản kích' },
  { id: 'forge', family: 'forge', stage: 2, label: 'Boss công phá' },
  { id: 'guardian', family: 'guardian', stage: 2, label: 'Boss hộ giáp' },
  { id: 'librarian', family: 'librarian', stage: 2, label: 'Boss pháp sư' },
  { id: 'shell', family: 'shell', stage: 2, label: 'Boss vỏ giáp' },
  { id: 'mirror', family: 'mirror', stage: 2, label: 'Boss đổi thế' },
  { id: 'apex', family: 'apex', stage: 2, label: 'Boss gây Độc' },
  { id: 'fang', family: 'fang', stage: 2, label: 'Boss gây Xuất huyết' },
  { id: 'hex', family: 'hex', stage: 2, label: 'Boss gây Câm lặng' },
  { id: 'sand-viper', family: 'apex', stage: 1, label: 'Lính gây Độc' },
  { id: 'velvet-bat', family: 'fang', stage: 1, label: 'Lính gây Xuất huyết' },
  { id: 'silence-quill', family: 'librarian', stage: 1, label: 'Lính gây Câm lặng' },
];
const trialGuardCatalog = bosses.filter(({ tier }) => tier === 0).flatMap(({ guardPools }) => guardPools.flat());
export const careerTrialPets = ['wolf-scout', 'pearl-shell', 'spring-eel', 'river-otter', 'sand-viper', 'velvet-bat', 'silence-quill']
  .map((id) => trialGuardCatalog.find((guard) => guard.id === id));
const baseBossAttempts = 3;
const legacyXpPerLevel = 20;
export const levelUpPoints = (level) => 1 + Math.floor(level / 20);
const xpToNext = (level) => 100 + 15 * (level - 1);
const xpForLevel = (level) => {
  const steps = level - 1;
  return 100 * steps + 15 * steps * (steps - 1) / 2;
};

export const workRewards = {
  general: { title: 'Việc thường', xp: 20 },
  small: { title: 'Việc nhỏ', xp: 5, gold: 2 },
  study: { title: 'Học tập / nghiên cứu', xp: 20, gains: { int: 2 } },
  work: { title: 'Công việc', xp: 20, gold: 10 },
  gym: { title: 'Tập luyện', xp: 20, gains: { str: 2, dex: 1 } },
  recovery: { title: 'Nghỉ ngơi / hồi phục', xp: 20, gains: { vit: 2 } },
  care: { title: 'Chăm sóc / kết nối', xp: 10, gains: { cha: 2 } },
  reflection: { title: 'Đời sống tinh thần', xp: 20, gains: { spi: 2 } },
};

const workRewardVersion = 2;

function workRewardFor({ category, steepXp, rewardVersion }) {
  const reward = workRewards[category];
  const olderWork = category === 'work' && rewardVersion !== workRewardVersion;
  return {
    ...reward,
    xp: steepXp === true ? (olderWork ? 40 : reward.xp) : legacyXpPerLevel,
    gold: olderWork ? 5 : reward.gold,
  };
}

export function workRewardLabel(category, receipt = { category, steepXp: true, rewardVersion: workRewardVersion }) {
  const reward = workRewardFor(receipt);
  return [
    `+${reward.xp} EXP`,
    ...Object.entries(reward.gains ?? {}).map(([key, value]) => `+${value} ${key.toUpperCase()}`),
    ...(reward.gold ? [`+${reward.gold} vàng`] : []),
  ].join(' · ');
}

export const items = [
  { id: 'notebook', title: 'Sổ tay học giả', icon: '📓', stat: 'int', boost: 3, cost: 25 },
  { id: 'gloves', title: 'Găng tay tập luyện', icon: '🥊', stat: 'str', boost: 3, cost: 25 },
  { id: 'boots', title: 'Giày lướt gió', icon: '🥾', stat: 'dex', boost: 3, cost: 25 },
];

export const potions = [
  { id: 'small-potion', title: 'Bình máu nhỏ', heal: 8, price: 45 },
  { id: 'medium-potion', title: 'Bình máu trung', heal: 16, price: 85 },
  { id: 'large-potion', title: 'Bình máu lớn', heal: 28, price: 150 },
];

const shopPrices = [25, 55, 100, 180, 320];

export const chestTiers = [
  { title: 'Rương đồng', rarity: 'common', chance: 60, gold: 35, xp: 60 },
  { title: 'Rương bạc', rarity: 'uncommon', chance: 25, gold: 55, xp: 90 },
  { title: 'Rương vàng', rarity: 'rare', chance: 10, gold: 80, xp: 130 },
  { title: 'Rương hắc thiết', rarity: 'very-rare', chance: 4, gold: 115, xp: 180 },
  { title: 'Rương vương giả', rarity: 'legendary', chance: 1, gold: 160, xp: 250 },
];

export function drawChestTier(roll) {
  if (!Number.isFinite(roll) || roll < 0 || roll >= 1) return -1;
  let cutoff = 0;
  return chestTiers.findIndex(({ chance }) => {
    cutoff += chance;
    return roll < cutoff / 100;
  });
}

export function drawBossEggStage(roll) {
  if (!Number.isFinite(roll) || roll < 0 || roll >= bossEggDropChance / 100) return undefined;
  return roll < bossEggDropChance / 200 ? 0 : 1;
}

export function weeklyStock(week) {
  if (!Number.isSafeInteger(week) || week < 0) return [];
  return chestTiers.map(({ rarity }, tier) => {
    const pool = equipment.filter((item) => item.rarity === rarity);
    const seed = Math.imul(week ^ (tier * 7919), 0x45d9f3b);
    const index = (Math.imul(seed ^ (seed >>> 16), 0x45d9f3b) >>> 0) % pool.length;
    return { ...pool[index], price: shopPrices[tier] };
  });
}

const dayMs = 86_400_000;
const localDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: 'numeric', day: 'numeric',
});
const weekDisplay = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric',
});

export function bossForWeek(week, progress) {
  if (!Number.isSafeInteger(week) || week < 0) return null;
  if (!progress) return bosses[week % 3];
  const locked = (progress.sharedPath?.week === week && progress.sharedPath.bossId) || progress.weeklyBosses[week];
  return locked ? bosses.find(({ id }) => id === locked) : drawBoss(week, progress.rank);
}

export function weeklyPath(week, progress) {
  const boss = bossForWeek(week, progress);
  if (!boss) return [];
  const lineup = (progress?.sharedPath?.week === week && progress.sharedPath.guardIds) || progress?.weeklyLineups?.[week];
  if (lineup) return [...boss.guardPools.map((pool, stage) => pool.find(({ id }) => id === lineup[stage])), boss];
  // Older logs lock the boss but predate randomized guard lineups.
  const guards = !progress || progress.weeklyBosses[week] ? boss.guardPools.map(([guard]) => guard) : drawGuards(boss, week);
  return [...guards, boss];
}

export function weeklyStage(progress, week) {
  const local = progress.weeklyWins.includes(week) ? 3 : progress.weeklyGuards[week] ?? 0;
  return Math.max(local, progress.sharedPath?.week === week ? progress.sharedPath.stage : 0);
}

function savedPath(progress, week) {
  const bossId = progress.weeklyBosses[week];
  const archived = progress.archivedPaths?.[week];
  const local = { ...progress, sharedPath: null };
  const stage = weeklyStage(local, week);
  if (!bossId || (archived && archived.stage > stage)) return archived;
  const guardIds = weeklyPath(week, local).slice(0, 2).map(({ id }) => id);
  return { week, bossId, guardIds, stage, guards: progress.weeklyGuards[week] ?? 0 };
}

function furthestPath(progresses, week) {
  return progresses.reduce((latest, progress) => {
    const path = savedPath(progress, week);
    return path && (!latest || path.stage > latest.stage) ? path : latest;
  }, null);
}

function validSavedPath(path) {
  if (!path || !Number.isSafeInteger(path.week) || path.week < 0 || ![0, 1, 2, 3].includes(path.stage) ||
      ![0, 1, 2].includes(path.guards) || path.guards > path.stage || !Array.isArray(path.guardIds) ||
      path.guardIds.length !== 2) return false;
  const boss = bosses.find(({ id }) => id === path.bossId);
  return Boolean(boss?.guardPools.every((pool, stage) => pool.some(({ id }) => id === path.guardIds[stage])));
}

function joinWeeklyPath(progress, path) {
  const { week, bossId, guardIds, stage } = path;
  if (stage === 3 || progress.weeklyWins.includes(week)) return null;
  return { ...progress, weeklyBosses: { ...progress.weeklyBosses, [week]: bossId },
    weeklyLineups: { ...progress.weeklyLineups, [week]: guardIds },
    weeklyGuards: { ...progress.weeklyGuards, [week]: stage },
    log: [{ action: 'join_weekly_path', path }, ...progress.log] };
}

export function localDay(now = new Date()) {
  const { year, month, day } = Object.fromEntries(localDate.formatToParts(now).map(({ type, value }) => [type, value]));
  return Date.UTC(Number(year), Number(month) - 1, Number(day)) / dayMs;
}

const weekOf = (day) => Math.floor((day + 3) / 7);

export function workStatus(progress, snapshot) {
  const required = snapshot.items.filter((item) => item.required);
  const completed = required.filter((item) => item.ready &&
    (progress.claims[item.key] ?? progress.sharedClaims?.[item.key]) === snapshot.day).length;
  return { completed, total: required.length, full: snapshot.complete_snapshot && required.length > 0 && required.length === completed };
}

function characterBossUsage(progress, week) {
  return {
    used: (progress.weeklyAttempts[week] ?? 0) + (progress.archivedAttempts?.[week] ?? 0),
    bonus: Boolean(progress.archivedBonusWeeks?.includes(week)) || progress.completeDays.some((day) => weekOf(day) === week),
  };
}

export function sharedBossContext(current, others, now = new Date(), currentIndex = 0) {
  const week = weekOf(localDay(now));
  const usage = others.map((progress) => characterBossUsage(progress, week));
  const all = [...others];
  all.splice(currentIndex, 0, current);
  const sharedClaims = Object.assign({}, ...others.map((one) => ({ ...one.archivedClaims, ...one.claims })));
  return { ...current, sharedClaims, sharedPath: furthestPath(all, week), sharedBoss: { week,
    used: usage.reduce((sum, entry) => sum + entry.used, 0),
    bonus: usage.some((entry) => entry.bonus) } };
}

export function bossAllowance(progress, week) {
  const local = characterBossUsage(progress, week);
  const shared = progress.sharedBoss?.week === week ? progress.sharedBoss : null;
  const bonus = local.bonus || Boolean(shared?.bonus);
  const used = local.used + (shared?.used ?? 0);
  const total = baseBossAttempts + Number(bonus);
  return { used, total, bonus, remaining: Math.max(0, total - used) };
}

export function archiveCharacter(progress) {
  const archivedAttempts = { ...progress.archivedAttempts };
  for (const [week, used] of Object.entries(progress.weeklyAttempts)) {
    if (used > 0) archivedAttempts[week] = (archivedAttempts[week] ?? 0) + used;
  }
  const archivedBonusWeeks = [...new Set([...(progress.archivedBonusWeeks ?? []), ...progress.completeDays.map(weekOf)])];
  const archivedPaths = { ...progress.archivedPaths };
  for (const id of Object.keys(progress.weeklyBosses)) {
    const path = savedPath(progress, Number(id));
    if (path && (!archivedPaths[id] || path.stage > archivedPaths[id].stage)) archivedPaths[id] = path;
  }
  return { action: 'archived_character', archivedAttempts, archivedBonusWeeks, archivedPaths,
    archivedClaims: { ...progress.archivedClaims, ...progress.claims } };
}

const workKey = /^(todo|calendar):[1-9]\d{0,15}$/;

export function weeklyEncounter(now = new Date(), progress) {
  const week = weekOf(localDay(now));
  const monday = week * 7 - 3;
  return {
    week,
    boss: bossForWeek(week, progress),
    range: `${weekDisplay.format(monday * dayMs)} – ${weekDisplay.format((monday + 6) * dayMs)}`,
  };
}

export function emptyProgress() {
  return {
    claims: {}, completeDays: [], owned: [], equipped: {}, legacyGear: [], potions: {}, companions: {},
    petId: null, titleId: undefined, won: [], weeklyWins: [], weeklyBosses: {}, weeklyLineups: {},
    weeklyGuards: {}, weeklyAttempts: {}, weeklyAttemptStage: {}, weeklyChests: {},
    classId: null, rank: 0, careerBase: null, careerBranch: null, careerChoice: null, careerUltimate: false, statPoints: 0, log: [],
  };
}

export function companion(progress, id) {
  const entry = progress.companions[id];
  if (!entry) return null;
  const guard = trialGuardCatalog.find(({ id }) => id === entry.guardId) ?? weeklyPath(entry.week, { ...progress, sharedPath: null })[entry.stage];
  if (!guard) return null;
  return { id, ...entry, guard, ...(entry.rank === null ? {} : companionAbilities(guard, entry.rank)) };
}

export function bossEggForWeek(progress, week) {
  return companion(progress, bossEggId(week));
}

export function activeTitle(progress) {
  const titleId = progress.titleId === undefined ? progress.won.at(-1) : progress.titleId;
  return bosses.find(({ id }) => id === titleId);
}

function equipInFreeSlot(progress, { id, position }) {
  return progress.equipped[position] ? progress.equipped : { ...progress.equipped, [position]: id };
}

export function vocationName(progress) {
  const modern = selectedCareer(progress);
  if (modern) return modern.branch?.title ?? modern.base.title;
  const entry = classes.find(({ id }) => id === progress.classId);
  return entry?.title ?? 'Tân thủ';
}

export function selectedCareer(progress, opponent, attributes, mimicSkillId) {
  const base = careerBases.find(({ id }) => id === progress.careerBase);
  if (!base) return null;
  const branch = careerBranches.find(({ id }) => id === progress.careerBranch);
  const level = progress.careerUltimate ? 120 : progress.careerChoice ? 60 : branch ? 30 : 10;
  const selection = { base, branch, choice: progress.careerChoice, level };
  if (branch?.id !== 'mimic' || !opponent) return selection;
  const mimicOptions = mimicSkillOptions(opponent, attributes);
  const mimic = mimicSkillId === undefined ? mimicOptions[0] : mimicOptions.find(({ id }) => id === mimicSkillId);
  return { ...selection, mimicOptions, mimic };
}

export function shopPrice(progress, item, buying) {
  const listPrice = buying ? item.price : shopPrices[chestTiers.findIndex(({ rarity }) => rarity === item.rarity)];
  const merchant = progress.careerBranch === 'merchant';
  return buying ? Math.floor(listPrice * (merchant ? 90 : 100) / 100) :
    Math.floor(Math.floor(listPrice / 2) * (merchant ? 110 : 100) / 100);
}

export function nextPromotion(progress) {
  const entry = classes.find(({ id }) => id === progress.classId);
  const nextLevel = promotionLevels[progress.rank];
  if (nextLevel === undefined) return null;
  const requiredXp = xpForLevel(nextLevel);
  return { level: nextLevel, skill: entry?.skills[progress.rank], requiredXp, remainingXp: Math.max(0, requiredXp - profile(progress).xp) };
}

export function restoreProgress(entries) {
  if (!Array.isArray(entries)) return emptyProgress();
  return entries.reduce((state, entry) => {
    if (entry?.action === 'archived_character' && !state.log.length) {
      const { archivedAttempts, archivedBonusWeeks, archivedPaths, archivedClaims } = entry;
      if (!archivedAttempts || typeof archivedAttempts !== 'object' || Array.isArray(archivedAttempts) ||
          !Object.entries(archivedAttempts).every(([week, used]) => /^\d+$/.test(week) && Number.isSafeInteger(used) && used > 0) ||
          !Array.isArray(archivedBonusWeeks) || !archivedBonusWeeks.every((week) => Number.isSafeInteger(week) && week >= 0) ||
          !archivedPaths || typeof archivedPaths !== 'object' || Array.isArray(archivedPaths) ||
          !Object.entries(archivedPaths).every(([week, path]) => validSavedPath(path) && String(path.week) === week) ||
          !archivedClaims || typeof archivedClaims !== 'object' || Array.isArray(archivedClaims) ||
          !Object.entries(archivedClaims).every(([key, day]) => workKey.test(key) && Number.isSafeInteger(day) && day >= 0)) return state;
      return { ...state, archivedAttempts, archivedBonusWeeks, archivedPaths, archivedClaims, log: [entry] };
    }
    if (entry?.action === 'join_weekly_path' && validSavedPath(entry.path)) return joinWeeklyPath(state, entry.path) ?? state;
    return applyEvent(state, entry?.action, entry?.id, entry, true) ?? state;
  }, emptyProgress());
}

export function claimWork(progress, snapshot, key, category, now = new Date()) {
  if (snapshot.day !== localDay(now) || !snapshot.items.some((item) => item.key === key && item.ready)) return null;
  const result = apply(progress, 'work_reward', key, { day: snapshot.day, category });
  if (!result) return null;
  return workStatus(result, snapshot).full ? apply(result, 'work_day', snapshot.day) ?? result : result;
}

export function recommendations(progress) {
  const gains = Object.fromEntries(Object.keys(stats).map((stat) => [stat, 0]));
  const done = progress.log.filter(({ action }) => action === 'work_reward')
    .map(({ category }) => workRewards[category]);
  for (const quest of done) {
    for (const [stat, amount] of Object.entries(quest.gains ?? {})) gains[stat] += amount;
  }
  return classes.map((entry) => {
    const score = entry.stats.reduce((sum, stat) => sum + gains[stat], 0);
    const evidence = done.filter((quest) => entry.stats.some((stat) => quest.gains?.[stat]));
    return { entry, score, evidence, gains };
  }).filter(({ score }) => score > 0).sort((a, b) => b.score - a.score).slice(0, 3);
}

export function profile(progress) {
  let legacyXp = 0;
  const total = { xp: 0, gold: 0, int: 3, str: 3, dex: 3, vit: 2, cha: 1, spi: 1 };
  for (const item of equipment) {
    if (progress.equipped[item.position] !== item.id) continue;
    const legacy = progress.legacyGear.includes(item.id) && items.find(({ id }) => id === item.id);
    total[item.stat] += legacy ? legacy.boost : item.boost;
  }
  const pet = companion(progress, progress.petId);
  if (pet?.skill) total[pet.stat] += pet.boost;
  for (const event of progress.log) {
    if (event.action === 'allocate_stat') total[event.id] += 1;
    if (event.action === 'work_reward') {
      const quest = workRewardFor(event);
      if (event.steepXp) total.xp += quest.xp;
      else legacyXp += quest.xp;
      total.gold += quest.gold ?? 0;
      for (const [stat, amount] of Object.entries(quest.gains ?? {})) total[stat] += amount;
    }
    if (event.action === 'open_chest') {
      const { reward } = progress.weeklyChests[event.id];
      total.gold += reward.gold;
      if (event.steepXp) total.xp += reward.xp;
      else legacyXp += reward.xp;
    }
    if (event.action === 'buy') total.gold -= items.find(({ id }) => id === event.id).cost;
    if (['buy_weekly', 'buy_potion', 'merchant_spend'].includes(event.action)) total.gold -= event.price;
    if (event.action === 'sell_gear') total.gold += event.price;
    if (event.action === 'weekly_boss' && !event.chest) total.gold += bossForWeek(event.id, progress).gold;
    if (event.action === 'weekly_guard_1' || event.action === 'weekly_guard_2') total.gold += guardGold;
  }
  // Map the old level and the filled fraction of its EXP bar once before adding new rewards.
  let level = 1 + Math.floor(legacyXp / legacyXpPerLevel);
  total.xp += xpForLevel(level) + Math.floor(legacyXp % legacyXpPerLevel * xpToNext(level) / legacyXpPerLevel);
  while (total.xp >= xpForLevel(level + 1)) level += 1;
  return { ...total, statPoints: progress.statPoints, level, levelXp: total.xp - xpForLevel(level), threshold: xpToNext(level) };
}

function buildBattle(progress, id, enemyMax, practice) {
  return {
    id, practice, classId: progress.classId, rank: progress.rank, attributes: profile(progress),
    pet: companion(progress, progress.petId), potions: progress.potions,
    vocation: vocationName(progress), maxHp: 0, enemyMax, outcome: 'active',
  };
}

export function openBattle(progress, now = new Date(), mimicSkillId) {
  const { week } = weeklyEncounter(now);
  const stage = weeklyStage(progress, week);
  const opponent = weeklyPath(week, progress)[stage];
  if (!opponent || !bossAllowance(progress, week).remaining) return null;
  const boss = bossForWeek(week, progress);
  const hp = stage === 2 ? boss.hp : 8 + 2 * (stage + boss.tier);
  const setup = buildBattle(progress, opponent.id, hp, false);
  const career = selectedCareer(progress, opponent, setup.attributes, mimicSkillId);
  if (mimicSkillId !== undefined && !career?.mimic) return null;
  return { ...setup, career, week, stage, opponent, bossId: boss.id };
}

const opponentHp = (stage, boss) => stage === 2 ? boss.hp : 8 + 2 * (stage + boss.tier);

export function openOpponentTrial(progress, id) {
  const trial = opponentTrials.find((entry) => entry.id === id);
  if (!trial) return null;
  const { family, stage } = trial;
  const bossId = progress.rank ? `${family}-${progress.rank}` : family;
  const boss = bosses.find((entry) => entry.id === bossId);
  const opponent = stage === 2 ? boss : boss.guardPools[stage].find((entry) => entry.id === id);
  return { ...buildBattle(progress, opponent.id, opponentHp(stage, boss), true), stage, opponent };
}

export function openCareerTrial(progress, { baseId, branchId, choiceId, level, opponentId, trialPetId = 'equipped', trialPetRank = 2, mimicSkillId }) {
  const rank = promotionLevels.indexOf(level) + 1;
  const base = careerBases.find(({ id }) => id === baseId);
  const branch = rank >= 2 ? careerBranches.find(({ id, base: parent }) => id === branchId && parent === baseId) : null;
  const choice = rank >= 3 ? branch?.choices.find(({ id }) => id === choiceId) : null;
  if (!rank || !base || (rank >= 2 && !branch) || (rank >= 3 && !choice)) return null;
  const sample = careerTrialPets.find(({ id }) => id === trialPetId);
  if (sample ? !Number.isInteger(trialPetRank) || !hatchRanks[trialPetRank] : !['equipped', 'none'].includes(trialPetId)) return null;
  const pet = sample ? { guard: sample, ...companionAbilities(sample, trialPetRank) } :
    trialPetId === 'equipped' ? companion(progress, progress.petId) : null;
  const setup = openOpponentTrial({ ...progress, rank, classId: null, petId: null }, opponentId);
  if (!setup) return null;
  const attributes = { ...setup.attributes, vit: Math.max(setup.attributes.vit, 5 * rank) };
  attributes[base.stat] = Math.max(attributes[base.stat], [10, 18, 28, 36][rank - 1]);
  if (branch) attributes[branch.stat] = Math.max(attributes[branch.stat], [0, 8, 16, 24][rank - 1]);
  if (pet?.skill) attributes[pet.stat] += pet.boost;
  const mimicOptions = branch?.id === 'mimic' ? mimicSkillOptions(setup.opponent, attributes) : [];
  const mimic = mimicSkillId === undefined ? mimicOptions[0] : mimicOptions.find(({ id }) => id === mimicSkillId);
  if (branch?.id === 'mimic' && mimicSkillId !== undefined && !mimic) return null;
  return {
    ...setup, attributes, pet, vocation: branch?.title ?? base.title,
    career: { base, branch, choice: choice?.id, level, ...(branch?.id === 'mimic' ? { mimic, mimicOptions } : {}) },
  };
}

export function beginWeeklyBattle(progress, battle, now = new Date()) {
  if (battle.practice) return { progress, battle };
  const { week } = weeklyEncounter(now);
  const stage = weeklyStage(progress, week);
  const path = weeklyPath(week, progress);
  if (battle.week !== week || battle.stage !== stage || path[stage]?.id !== battle.id ||
      path[2]?.id !== battle.bossId) return null;
  if (battle.outcome !== 'active' || battle.attempt) return null;
  const action = ['guard_attempt_1', 'guard_attempt_2', 'boss_attempt'][stage];
  const guardIds = progress.weeklyBosses[week] || progress.sharedPath?.week === week ? undefined : path.slice(0, 2).map(({ id }) => id);
  const next = apply(progress, action, week, { bossId: battle.bossId, guardIds });
  return next ? { progress: next, battle: { ...battle, potions: next.potions, attempt: next.weeklyAttempts[week] } } : null;
}

export function claimWeeklyWin(progress, battle) {
  if (battle.practice || battle.outcome !== 'won' || weeklyStage(progress, battle.week) !== battle.stage ||
      weeklyPath(battle.week, progress)[battle.stage]?.id !== battle.id ||
      bossForWeek(battle.week, progress)?.id !== battle.bossId) return null;
  if (!battle.attempt || progress.weeklyAttempts[battle.week] !== battle.attempt ||
      progress.weeklyAttemptStage[battle.week] !== battle.stage) return null;
  const action = ['weekly_guard_1', 'weekly_guard_2', 'weekly_boss'][battle.stage];
  return apply(progress, action, battle.week, { captured: battle.captured });
}

export function consumePotion(progress, battle, id) {
  if (!battle || battle.outcome !== 'active' || battle.current !== 'player' || battle.potionUsed ||
      battle.actors.player.stunned || !progress.potions[id] || !potions.some((potion) => potion.id === id)) return null;
  const { week, stage, attempt } = battle;
  return battle.practice ? progress : apply(progress, 'use_potion', id, { week, stage, attempt });
}

export function settleMerchantSpend(progress, previous, next) {
  const price = previous.actors.player.merchantGold - next.actors.player.merchantGold;
  if (next.practice || !Number.isFinite(price) || price <= 0) return progress;
  const { week, stage, attempt, round } = previous;
  const step = previous.merchantOffer ? 'offer' : 'cast';
  return apply(progress, 'merchant_spend', round, { week, stage, attempt, step, price });
}

export function openPractice(progress, classId = null, rank = 0) {
  if (classId === null) return buildBattle({ ...progress, classId: null, rank: 0 }, 'practice', 10, true);
  if (profile(progress).level < promotionLevels[0] || !classes.some(({ id }) => id === classId)) return null;
  if (!Number.isInteger(rank) || rank < 1 || rank > promotionLevels.length) return null;
  if (progress.classId && (progress.classId !== classId || rank > progress.rank)) return null;
  return buildBattle({ ...progress, classId, rank }, 'practice', 24, true);
}


function recordWeeklyBoss(progress, week, action, { chestTier, eggStage }) {
  const boss = bossForWeek(week, progress);
  if (!boss || progress.weeklyWins.includes(week)) return null;
  return {
    ...progress, weeklyWins: [...progress.weeklyWins, week],
    won: [...progress.won.filter((won) => won !== boss.id), boss.id],
    ...(chestTier !== undefined ? { weeklyChests: { ...progress.weeklyChests, [week]: { tier: chestTier, reward: null } } } : {}),
    ...(eggStage !== undefined ? { companions: { ...progress.companions,
      [bossEggId(week)]: { week, stage: eggStage, guardId: weeklyPath(week, progress)[eggStage].id, rank: null, source: 'boss' },
    } } : {}),
    log: [{ action, id: week,
      ...(chestTier !== undefined ? { chest: true, chestTier } : {}),
      ...(eggStage !== undefined ? { eggStage } : {}),
    }, ...progress.log],
  };
}

const supplyPrices = new Set(Array.from({ length: 11 }, (_, bonus) => merchantSupplies(bonus * 6))
  .flatMap((supplies) => supplies.map(({ price }) => price)));

export function apply(progress, action, id, details = {}) {
  const path = progress.sharedPath;
  if (path?.week === id && ['guard_attempt_1', 'guard_attempt_2', 'boss_attempt'].includes(action)) {
    if (path.stage === 3) return null;
    const local = savedPath(progress, id);
    if (local?.bossId !== path.bossId || local.stage !== path.stage ||
        local.guardIds.some((guard, index) => guard !== path.guardIds[index])) {
      progress = joinWeeklyPath(progress, path);
      if (!progress) return null;
    }
  }
  return applyEvent(progress, action, id, details, false);
}

function xpCurveEvent(details, replay) {
  return !replay || details.steepXp === true ? { steepXp: true } : {};
}

function applyEvent(progress, action, id, details, replay) {
  const next = reduceEvent(progress, action, id, details, replay);
  if (!next || !['work_reward', 'open_chest'].includes(action) || (replay && details.levelPointReward !== 2)) return next;
  const before = profile(progress).level;
  const after = profile(next).level;
  if (after <= before) return next;
  let levelPoints = 0;
  for (let level = before + 1; level <= after; level += 1) levelPoints += levelUpPoints(level);
  const [event, ...history] = next.log;
  return { ...next, statPoints: next.statPoints + levelPoints,
    log: [{ ...event, levelPointReward: 2, levelPoints }, ...history] };
}

function reduceEvent(progress, action, id, details, replay) {
  if (action === 'allocate_stat') {
    if (!Object.hasOwn(stats, id) || progress.statPoints < 1) return null;
    return { ...progress, statPoints: progress.statPoints - 1, log: [{ action, id }, ...progress.log] };
  }
  if (action === 'hatch_pet') {
    const egg = companion(progress, id);
    if (egg?.rank !== null) return null;
    const rank = replay ? details.rank : drawHatchRank(Math.floor((details.roll ?? Math.random()) * 100));
    if (!Number.isInteger(rank) || !hatchRanks[rank]) return null;
    return {
      ...progress, companions: { ...progress.companions, [id]: { ...progress.companions[id], rank } },
      log: [{ action, id, rank }, ...progress.log],
    };
  }
  if (action === 'equip_pet') {
    if (id === progress.petId || (id !== null && !companion(progress, id)?.skill)) return null;
    return { ...progress, petId: id, log: [{ action, id }, ...progress.log] };
  }
  if (action === 'buy_weekly' || action === 'buy_potion') {
    const isGear = action === 'buy_weekly';
    const { week } = details;
    const item = isGear ? equipment.find((entry) => entry.id === id) : potions.find((entry) => entry.id === id);
    if (!item || (isGear && progress.owned.includes(id))) return null;
    if (isGear && (!Number.isSafeInteger(week) || week < 0 || (!replay && week !== weeklyEncounter(details.now, progress).week))) return null;
    const offer = isGear ? weeklyStock(week).find((entry) => entry.id === id) : item;
    const price = replay ? details.price : offer && shopPrice(progress, offer, true);
    if (!Number.isSafeInteger(price) || price <= 0 || profile(progress).gold < price) return null;
    return {
      ...progress,
      ...(isGear ? { owned: [...progress.owned, id], equipped: equipInFreeSlot(progress, item) } :
        { potions: { ...progress.potions, [id]: (progress.potions[id] ?? 0) + 1 } }),
      log: [{ action, id, price, ...(isGear ? { week } : {}) }, ...progress.log],
    };
  }
  if (action === 'use_potion') {
    const { week, stage, attempt } = details;
    if (!potions.some((item) => item.id === id) || !progress.potions[id] || !Number.isSafeInteger(week) ||
        !Number.isInteger(attempt) || attempt < 1 || ![0, 1, 2].includes(stage) ||
        weeklyStage(progress, week) !== stage || progress.weeklyAttemptStage[week] !== stage ||
        progress.weeklyAttempts[week] !== attempt ||
        progress.log.some((event) => event.action === action && event.week === week && event.stage === stage && event.attempt === attempt)) return null;
    return {
      ...progress, potions: { ...progress.potions, [id]: progress.potions[id] - 1 },
      log: [{ action, id, week, stage, attempt }, ...progress.log],
    };
  }
  if (action === 'equip') {
    const { position } = details;
    if (typeof position !== 'string' || !Object.hasOwn(equipmentPositions, position) || progress.equipped[position] === id ||
        (id !== null && (!progress.owned.includes(id) || !equipment.some((item) => item.id === id && item.position === position)))) return null;
    return {
      ...progress, equipped: { ...progress.equipped, [position]: id },
      log: [{ action, id, position }, ...progress.log],
    };
  }
  if (action === 'wear_title') {
    if (progress.titleId === id || (id !== null && !progress.won.includes(id))) return null;
    return { ...progress, titleId: id, log: [{ action, id }, ...progress.log] };
  }
  if (action === 'sell_gear') {
    const item = equipment.find((entry) => entry.id === id);
    if (!item || !progress.owned.includes(id)) return null;
    const price = shopPrice(progress, item, false);
    const equipped = progress.equipped[item.position] === id ?
      { ...progress.equipped, [item.position]: null } : progress.equipped;
    return { ...progress, equipped, owned: progress.owned.filter((owned) => owned !== id),
      legacyGear: progress.legacyGear.filter((owned) => owned !== id),
      log: [{ action, id, price }, ...progress.log] };
  }
  if (action === 'merchant_spend') {
    const { week, stage, attempt, price, step } = details;
    if (progress.careerBranch !== 'merchant' || !Number.isSafeInteger(week) || ![0, 1, 2].includes(stage) ||
        !Number.isSafeInteger(attempt) || attempt < 1 || !Number.isSafeInteger(id) || id < 1 ||
        (step === 'cast' ? price !== coinTossPrice : step !== 'offer' ||
          (progress.careerChoice === 'big-spend' ? price !== coinTossPrice :
            progress.careerChoice !== 'supply' || !supplyPrices.has(price))) || profile(progress).gold < price ||
        weeklyStage(progress, week) !== stage || progress.weeklyAttemptStage[week] !== stage ||
        progress.weeklyAttempts[week] !== attempt || progress.log.some((event) => event.action === action &&
          event.week === week && event.stage === stage && event.attempt === attempt && event.id === id && event.step === step)) return null;
    return { ...progress, log: [{ action, id, week, stage, attempt, step, price }, ...progress.log] };
  }
  if (['career_base', 'career_branch', 'career_choice', 'career_ultimate'].includes(action)) {
    const { level } = profile(progress);
    const career = selectedCareer(progress);
    let change;
    let rank;
    if (action === 'career_base' && !career && level >= 10 && careerBases.some((entry) => entry.id === id)) {
      change = { careerBase: id };
      rank = 1;
    }
    if (action === 'career_branch' && career && !career.branch && level >= 30 &&
        careerBranches.some((entry) => entry.id === id && entry.base === career.base.id)) {
      change = { careerBranch: id };
      rank = 2;
    }
    if (action === 'career_choice' && career?.branch && !career.choice && level >= 60 &&
        career.branch.choices.some((entry) => entry.id === id)) {
      change = { careerChoice: id };
      rank = 3;
    }
    if (action === 'career_ultimate' && career?.choice && !progress.careerUltimate && level >= 120 && id === career.branch.id) {
      change = { careerUltimate: true };
      rank = 4;
    }
    return change ? { ...progress, ...change, rank: Math.max(progress.rank, rank),
      log: [{ action, id }, ...progress.log] } : null;
  }
  if (action === 'work_reward') {
    const { day, category } = details;
    if (!Number.isSafeInteger(day) || day < 0 || typeof id !== 'string' ||
        !workKey.test(id) || typeof category !== 'string' ||
        !Object.hasOwn(workRewards, category) || Object.hasOwn(progress.claims, id) ||
        (!replay && Object.hasOwn(progress.sharedClaims ?? {}, id))) return null;
    const rewardVersion = category === 'work' && (!replay || details.rewardVersion === workRewardVersion)
      ? { rewardVersion: workRewardVersion } : {};
    const curve = category === 'small' ? { steepXp: true } : xpCurveEvent(details, replay);
    return {
      ...progress, claims: { ...progress.claims, [id]: day },
      log: [{ action, id, day, category, ...curve, ...rewardVersion }, ...progress.log],
    };
  }
  if (action === 'work_day') {
    if (!Number.isSafeInteger(id) || !Object.values(progress.claims).includes(id) || progress.completeDays.includes(id)) return null;
    return { ...progress, completeDays: [...progress.completeDays, id], log: [{ action, id }, ...progress.log] };
  }
  const attemptStage = ['guard_attempt_1', 'guard_attempt_2', 'boss_attempt'].indexOf(action);
  if (attemptStage !== -1) {
    const allowance = bossAllowance(progress, id);
    const sharedBonus = replay ? details.sharedBonus === true :
      allowance.bonus && !characterBossUsage(progress, id).bonus;
    const restoredBonus = replay && sharedBonus && allowance.used < baseBossAttempts + 1;
    if (!bossForWeek(id) || weeklyStage(progress, id) !== attemptStage || (!allowance.remaining && !restoredBonus)) return null;
    const savedBoss = replay && bosses.find((boss) => boss.id === details.bossId && boss.tier === progress.rank);
    const expectedBoss = progress.weeklyBosses[id] ?? (details.bossId === undefined ?
      bossForWeek(id).id : savedBoss?.id ?? bossForWeek(id, progress).id);
    if (details.bossId !== undefined && details.bossId !== expectedBoss) return null;
    const { guardIds } = details;
    let lineup;
    if (guardIds !== undefined) {
      if (attemptStage !== 0 || progress.weeklyBosses[id] || details.bossId === undefined ||
          !Array.isArray(guardIds) || guardIds.length !== 2) return null;
      const boss = savedBoss || bossForWeek(id, progress);
      const allowed = replay ? boss.guardPools : drawGuards(boss, id).map((guard) => [guard]);
      if (!allowed.every((pool, stage) => pool.some((guard) => guard.id === guardIds[stage]))) return null;
      lineup = [...guardIds];
    }
    return {
      ...progress, weeklyAttempts: { ...progress.weeklyAttempts, [id]: (progress.weeklyAttempts[id] ?? 0) + 1 },
      weeklyBosses: { ...progress.weeklyBosses, [id]: expectedBoss },
      ...(lineup ? { weeklyLineups: { ...progress.weeklyLineups, [id]: lineup } } : {}),
      weeklyAttemptStage: { ...progress.weeklyAttemptStage, [id]: attemptStage },
      log: [{ action, id, ...(details.bossId ? { bossId: expectedBoss } : {}), ...(lineup ? { guardIds: lineup } : {}), ...(sharedBonus ? { sharedBonus: true } : {}) }, ...progress.log],
    };
  }
  if (action === 'weekly_guard_1' || action === 'weekly_guard_2') {
    const expected = action === 'weekly_guard_1' ? 0 : 1;
    if (!bossForWeek(id) || weeklyStage(progress, id) !== expected) return null;
    const reserved = progress.weeklyAttemptStage[id] === expected && progress.weeklyAttempts[id] > 0;
    const captured = details.captured === true;
    if (captured && !reserved) return null;
    const refunded = reserved ? {
      weeklyAttempts: { ...progress.weeklyAttempts, [id]: progress.weeklyAttempts[id] - 1 },
      weeklyAttemptStage: { ...progress.weeklyAttemptStage, [id]: null },
    } : {};
    return {
      ...progress, ...refunded, weeklyGuards: { ...progress.weeklyGuards, [id]: expected + 1 },
      weeklyBosses: { ...progress.weeklyBosses, [id]: progress.weeklyBosses[id] ?? bossForWeek(id).id },
      companions: captured ? { ...progress.companions, [`${id}:${expected}`]: { week: id, stage: expected, guardId: weeklyPath(id, progress)[expected].id, rank: null } } : progress.companions,
      log: [{ action, id, ...(captured ? { captured } : {}) }, ...progress.log],
    };
  }
  if (action === 'weekly_boss') {
    if (weeklyStage(progress, id) !== 2) return null;
    const chestTier = replay ? (details.chest === true ? details.chestTier : undefined) : drawChestTier(details.chestRoll ?? Math.random());
    if ((!replay || details.chest === true) && !chestTiers[chestTier]) return null;
    const eggStage = replay ? details.eggStage : drawBossEggStage(details.eggRoll ?? Math.random());
    if (eggStage !== undefined && ![0, 1].includes(eggStage)) return null;
    return recordWeeklyBoss(progress, id, action, { chestTier, eggStage });
  }
  if (action === 'open_chest') {
    if (!Number.isSafeInteger(id)) return null;
    const chest = progress.weeklyChests[id];
    if (chest?.reward !== null) return null;
    if (!replay && id !== weeklyEncounter(details.now, progress).week) return null;
    const { gold, xp, rarity } = chestTiers[chest.tier];
    const pool = equipment.filter((item) => item.rarity === rarity);
    const gear = replay ? pool.find((item) => item.id === details.itemId) :
      pool[Math.floor((details.itemRoll ?? Math.random()) * pool.length)];
    if (!gear) return null;
    const duplicate = progress.owned.includes(gear.id);
    return {
      ...progress, owned: duplicate ? progress.owned : [...progress.owned, gear.id],
      equipped: duplicate ? progress.equipped : equipInFreeSlot(progress, gear),
      weeklyChests: { ...progress.weeklyChests, [id]: {
        ...chest, reward: { gold: gold + (duplicate ? 25 : 0), xp, itemId: gear.id, duplicate },
      } },
      log: [{ action, id, itemId: gear.id, ...xpCurveEvent(details, replay) }, ...progress.log],
    };
  }
  if (action === 'enlist') {
    if ((!replay && progress.careerBase) || progress.classId || profile(progress).level < promotionLevels[0] || !classes.some((entry) => entry.id === id)) return null;
    return { ...progress, classId: id, rank: 1, log: [{ action, id }, ...progress.log] };
  }
  if (action === 'promote') {
    const next = nextPromotion(progress);
    if ((!replay && progress.careerBase) || !next || id !== next.level || !progress.classId || next.remainingXp !== 0) return null;
    return { ...progress, rank: progress.rank + 1, log: [{ action, id }, ...progress.log] };
  }
  if (action !== 'buy') return null;
  const entry = items.find((candidate) => candidate.id === id);
  if (!entry || progress.owned.includes(id) || profile(progress).gold < entry.cost) return null;
  return {
    ...progress,
    owned: [...progress.owned, id],
    equipped: equipInFreeSlot(progress, equipment.find((item) => item.id === id)),
    legacyGear: [...progress.legacyGear, id],
    log: [{ action, id }, ...progress.log],
  };
}
