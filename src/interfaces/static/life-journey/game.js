import { classes } from './skills.js';

export { classes };

export const stats = {
  int: { label: 'Trí tuệ', icon: '✦' },
  str: { label: 'Sức mạnh', icon: '◆' },
  dex: { label: 'Linh hoạt', icon: '❖' },
  vit: { label: 'Thể lực', icon: '♥' },
  cha: { label: 'Thần thái', icon: '★' },
  spi: { label: 'Tâm linh', icon: '☾' },
};

export const promotionLevels = [10, 30, 60, 120];
export const guardGold = 3;
const baseBossAttempts = 3;
const xpPerLevel = 20;

export const workRewards = {
  general: { title: 'Việc thường', xp: 20 },
  study: { title: 'Học tập / nghiên cứu', xp: 20, gains: { int: 2 } },
  work: { title: 'Công việc', xp: 20, gold: 5 },
  gym: { title: 'Tập luyện', xp: 20, gains: { str: 2, dex: 1 } },
  recovery: { title: 'Nghỉ ngơi / hồi phục', xp: 20, gains: { vit: 2 } },
  care: { title: 'Chăm sóc / kết nối', xp: 20, gains: { cha: 2 } },
  reflection: { title: 'Đời sống tinh thần', xp: 20, gains: { spi: 2 } },
};

export const items = [
  { id: 'notebook', title: 'Sổ tay học giả', icon: '📓', stat: 'int', boost: 3, cost: 25 },
  { id: 'gloves', title: 'Găng tay tập luyện', icon: '🥊', stat: 'str', boost: 3, cost: 25 },
  { id: 'boots', title: 'Giày lướt gió', icon: '🥾', stat: 'dex', boost: 3, cost: 25 },
];

export const bosses = [
  { id: 'librarian', title: 'Thủ thư mê cung', icon: '🦉', gold: 25, badge: 'Người giải mê cung', description: 'Tìm đường qua những câu đố trong thư viện cổ.' },
  { id: 'guardian', title: 'Hộ vệ đá', icon: '🗿', gold: 25, badge: 'Người phá đá', description: 'Phá thế thủ của hộ vệ trấn giữ cổng thành.' },
  { id: 'hunter', title: 'Kẻ săn gió', icon: '🐺', gold: 25, badge: 'Người đuổi gió', description: 'Bắt kịp dấu chân biến mất giữa rừng sương.' },
];

const guards = {
  librarian: [
    { id: 'ink-scout', title: 'Trinh sát mực', sprite: 'hunter' },
    { id: 'archive-sentinel', title: 'Gác đền cổ thư', sprite: 'guardian' },
  ],
  guardian: [
    { id: 'stone-scout', title: 'Trinh sát đá', sprite: 'hunter' },
    { id: 'gate-sentinel', title: 'Lính gác thành', sprite: 'guardian' },
  ],
  hunter: [
    { id: 'wolf-scout', title: 'Sói trinh sát', sprite: 'hunter' },
    { id: 'wind-scout', title: 'Chim canh gió', sprite: 'librarian' },
  ],
};

const dayMs = 86_400_000;
const localDate = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: 'numeric', day: 'numeric',
});
const weekDisplay = new Intl.DateTimeFormat('vi-VN', {
  timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric',
});

export function bossForWeek(week) {
  if (!Number.isSafeInteger(week) || week < 0) return null;
  return bosses[week % bosses.length];
}

export function weeklyPath(week) {
  const boss = bossForWeek(week);
  return boss ? [...guards[boss.id], { ...boss, sprite: boss.id }] : [];
}

export function weeklyStage(progress, week) {
  return progress.weeklyWins.includes(week) ? 3 : progress.weeklyGuards[week] ?? 0;
}

export function localDay(now = new Date()) {
  const { year, month, day } = Object.fromEntries(localDate.formatToParts(now).map(({ type, value }) => [type, value]));
  return Date.UTC(Number(year), Number(month) - 1, Number(day)) / dayMs;
}

const weekOf = (day) => Math.floor((day + 3) / 7);

export function workStatus(progress, snapshot) {
  const required = snapshot.items.filter((item) => item.required);
  const completed = required.filter((item) => item.ready && progress.claims[item.key] === snapshot.day).length;
  return { completed, total: required.length, full: snapshot.complete_snapshot && required.length > 0 && required.length === completed };
}

export function bossAllowance(progress, week) {
  const bonus = progress.completeDays.some((day) => weekOf(day) === week);
  const used = progress.weeklyAttempts[week] ?? 0;
  const total = baseBossAttempts + Number(bonus);
  return { used, total, bonus, remaining: Math.max(0, total - used) };
}

export function weeklyEncounter(now = new Date()) {
  const week = weekOf(localDay(now));
  const monday = week * 7 - 3;
  return {
    week,
    boss: bossForWeek(week),
    range: `${weekDisplay.format(monday * dayMs)} – ${weekDisplay.format((monday + 6) * dayMs)}`,
  };
}

export function emptyProgress() {
  return { claims: {}, completeDays: [], owned: [], won: [], weeklyWins: [], weeklyGuards: {}, weeklyAttempts: {}, weeklyAttemptStage: {}, classId: null, rank: 0, log: [] };
}

export function vocationName(progress) {
  const entry = classes.find(({ id }) => id === progress.classId);
  return entry?.title ?? 'Tân thủ';
}

export function nextPromotion(progress) {
  const entry = classes.find(({ id }) => id === progress.classId);
  const nextLevel = promotionLevels[progress.rank];
  if (nextLevel === undefined) return null;
  const requiredXp = (nextLevel - 1) * xpPerLevel;
  return { level: nextLevel, skill: entry?.skills[progress.rank], requiredXp, remainingXp: Math.max(0, requiredXp - profile(progress).xp) };
}

export function restoreProgress(entries) {
  if (!Array.isArray(entries)) return emptyProgress();
  return entries.reduce((state, entry) =>
    apply(state, entry?.action, entry?.id, entry) ?? state, emptyProgress());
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
  const total = { xp: 0, gold: 0, int: 3, str: 3, dex: 3, vit: 2, cha: 1, spi: 1 };
  for (const item of items.filter(({ id }) => progress.owned.includes(id))) {
    total.gold -= item.cost;
    total[item.stat] += item.boost;
  }
  for (const event of progress.log) {
    if (event.action === 'work_reward') {
      const quest = workRewards[event.category];
      total.xp += quest.xp;
      total.gold += quest.gold ?? 0;
      for (const [stat, amount] of Object.entries(quest.gains ?? {})) total[stat] += amount;
    }
    if (event.action === 'weekly_boss') total.gold += bossForWeek(event.id).gold;
    if (event.action === 'weekly_guard_1' || event.action === 'weekly_guard_2') total.gold += guardGold;
  }
  const threshold = xpPerLevel;
  return { ...total, level: 1 + Math.floor(total.xp / threshold), levelXp: total.xp % threshold, threshold };
}

function buildBattle(progress, id, enemyMax, practice) {
  return {
    id, practice, classId: progress.classId, rank: progress.rank, attributes: profile(progress),
    vocation: vocationName(progress), maxHp: 0, enemyMax, outcome: 'active',
  };
}

export function openBattle(progress, now = new Date()) {
  const { week } = weeklyEncounter(now);
  const stage = weeklyStage(progress, week);
  const opponent = weeklyPath(week)[stage];
  if (!opponent || !bossAllowance(progress, week).remaining) return null;
  const hp = stage === 2 ? [12, 24, 28, 32, 36][progress.rank] : 8 + 2 * (stage + progress.rank);
  return { ...buildBattle(progress, opponent.id, hp, false), week, stage, opponent };
}

export function beginWeeklyBattle(progress, battle, now = new Date()) {
  if (battle.practice) return { progress, battle };
  const { week } = weeklyEncounter(now);
  const stage = weeklyStage(progress, week);
  if (battle.week !== week || battle.stage !== stage || weeklyPath(week)[stage]?.id !== battle.id) return null;
  if (battle.outcome !== 'active' || battle.attempt) return null;
  const action = ['guard_attempt_1', 'guard_attempt_2', 'boss_attempt'][stage];
  const next = apply(progress, action, week);
  return next ? { progress: next, battle: { ...battle, attempt: next.weeklyAttempts[week] } } : null;
}

export function claimWeeklyWin(progress, battle) {
  if (battle.practice || battle.outcome !== 'won' || weeklyStage(progress, battle.week) !== battle.stage ||
      weeklyPath(battle.week)[battle.stage]?.id !== battle.id) return null;
  if (!battle.attempt || progress.weeklyAttempts[battle.week] !== battle.attempt ||
      progress.weeklyAttemptStage[battle.week] !== battle.stage) return null;
  const action = ['weekly_guard_1', 'weekly_guard_2', 'weekly_boss'][battle.stage];
  return apply(progress, action, battle.week);
}

export function openPractice(progress, classId = null, rank = 0) {
  if (classId === null) return buildBattle({ ...progress, classId: null, rank: 0 }, 'practice', 10, true);
  if (profile(progress).level < promotionLevels[0] || !classes.some(({ id }) => id === classId)) return null;
  if (!Number.isInteger(rank) || rank < 1 || rank > promotionLevels.length) return null;
  if (progress.classId && (progress.classId !== classId || rank > progress.rank)) return null;
  return buildBattle({ ...progress, classId, rank }, 'practice', 24, true);
}


function recordWeeklyBoss(progress, week, action) {
  const boss = bossForWeek(week);
  if (!boss || progress.weeklyWins.includes(week)) return null;
  return {
    ...progress, weeklyWins: [...progress.weeklyWins, week],
    won: [...progress.won.filter((won) => won !== boss.id), boss.id],
    log: [{ action, id: week }, ...progress.log],
  };
}

export function apply(progress, action, id, details = {}) {
  if (action === 'work_reward') {
    const { day, category } = details;
    if (!Number.isSafeInteger(day) || day < 0 || typeof id !== 'string' ||
        !/^(todo|calendar):[1-9]\d{0,15}$/.test(id) || typeof category !== 'string' ||
        !Object.hasOwn(workRewards, category) || Object.hasOwn(progress.claims, id)) return null;
    return {
      ...progress, claims: { ...progress.claims, [id]: day },
      log: [{ action, id, day, category }, ...progress.log],
    };
  }
  if (action === 'work_day') {
    if (!Number.isSafeInteger(id) || !Object.values(progress.claims).includes(id) || progress.completeDays.includes(id)) return null;
    return { ...progress, completeDays: [...progress.completeDays, id], log: [{ action, id }, ...progress.log] };
  }
  const attemptStage = ['guard_attempt_1', 'guard_attempt_2', 'boss_attempt'].indexOf(action);
  if (attemptStage !== -1) {
    if (!bossForWeek(id) || weeklyStage(progress, id) !== attemptStage || !bossAllowance(progress, id).remaining) return null;
    return {
      ...progress, weeklyAttempts: { ...progress.weeklyAttempts, [id]: (progress.weeklyAttempts[id] ?? 0) + 1 },
      weeklyAttemptStage: { ...progress.weeklyAttemptStage, [id]: attemptStage },
      log: [{ action, id }, ...progress.log],
    };
  }
  if (action === 'weekly_guard_1' || action === 'weekly_guard_2') {
    const expected = action === 'weekly_guard_1' ? 0 : 1;
    if (!bossForWeek(id) || weeklyStage(progress, id) !== expected) return null;
    const reserved = progress.weeklyAttemptStage[id] === expected && progress.weeklyAttempts[id] > 0;
    const refunded = reserved ? {
      weeklyAttempts: { ...progress.weeklyAttempts, [id]: progress.weeklyAttempts[id] - 1 },
      weeklyAttemptStage: { ...progress.weeklyAttemptStage, [id]: null },
    } : {};
    return {
      ...progress, ...refunded, weeklyGuards: { ...progress.weeklyGuards, [id]: expected + 1 },
      log: [{ action, id }, ...progress.log],
    };
  }
  if (action === 'weekly_boss') {
    return weeklyStage(progress, id) === 2 ? recordWeeklyBoss(progress, id, action) : null;
  }
  if (action === 'enlist') {
    if (progress.classId || profile(progress).level < promotionLevels[0] || !classes.some((entry) => entry.id === id)) return null;
    return { ...progress, classId: id, rank: 1, log: [{ action, id }, ...progress.log] };
  }
  if (action === 'promote') {
    const next = nextPromotion(progress);
    if (!next || id !== next.level || !progress.classId || next.remainingXp !== 0) return null;
    return { ...progress, rank: progress.rank + 1, log: [{ action, id }, ...progress.log] };
  }
  if (action !== 'buy') return null;
  const entry = items.find((candidate) => candidate.id === id);
  if (!entry || progress.owned.includes(id) || profile(progress).gold < entry.cost) return null;
  return {
    ...progress,
    owned: [...progress.owned, id],
    log: [{ action, id }, ...progress.log],
  };
}
