import { newGrid, resolveShift, roll, size, validMoves } from './board.js';
import { ailmentNames, ownsSkill, poisonStackLimit, puzzleSkillEffect, quakeAbsorption, skillOptions } from './puzzle-skills.js';
import { bigSpendMultiplier, coinTossPrice, curseBleedChance, devicePulse, disorderOdds, druidFormNames, holyPowerLimit, merchantSupplies, poisonEchoChance, statBonus } from './career.js';

export { skillOptions };

export const pushSeconds = 30;
export const skillSeconds = 10;

const other = (id) => id === 'player' ? 'enemy' : 'player';
const label = (id) => id === 'player' ? 'Bạn' : 'Đối thủ';
const rowMatches = (wave, row) => wave.cells.some((cell) => Math.floor(cell / size) === row);
const rowName = (index) => 'ABCDE'[index];
export const puzzleMaxHp = (vit) => 18 + 2 * statBonus('vit', vit);
export const puzzleDodgeChance = (dex) => Math.min(10, 1 + Math.floor(Math.max(0, dex) / 3));
export const pressureFromCha = (cha) => Math.min(10, 1 + statBonus('cha', cha));
export const captureHpLimit = 25;
export const captureChance = (cha) => Math.min(75, 5 + 5 * Math.floor(Math.max(0, cha) / 3));

function actor(id, maxHp, stats, classId, rank) {
  return {
    id, hp: maxHp, maxHp, stats, classId, rank, shield: 0, bolts: 0, ward: 0, dodge: 0,
    pressure: 0, riposte: 0, openings: 0, rhythm: 0, spent: [], queuedHeal: 0, roundRecovery: 0, overflowRecovery: 0,
    baited: false, baitReady: false, guarded: false, dodged: false,
    momentum: false, skipPush: false, lastAffinity: null, skillIds: [],
    poison: [], bleed: null, silenced: false, silenceUntil: 0, statusWard: false,
    stunned: false, stunUntil: 0,
  };
}

export function startPuzzle(setup, seed = Math.floor(Math.random() * 2 ** 32)) {
  const grid = newGrid(seed);
  const stage = setup.stage ?? 0;
  const enemyStats = setup.opponent?.stats ??
    { str: 3 + stage, dex: 2 + stage, vit: 2 + stage, int: 3 + stage, spi: 1, cha: 1 };
  const skillIds = setup.opponent?.skills ?? (!setup.practice && stage === 1 ? ['enemy-bolt'] : []);
  const actors = {
    player: actor('player', puzzleMaxHp(setup.attributes.vit), setup.attributes, setup.classId, setup.rank),
    enemy: { ...actor('enemy', setup.enemyMax, enemyStats, null, Number(skillIds.length > 0)), skillIds,
      siegeChargeRound: 0, quakeAbsorbed: 0, quakeReady: false, thunderCastRound: 0 },
  };
  if (setup.pet?.skill) Object.assign(actors.player, { petSkill: setup.pet.skill, petCommand: false });
  if (setup.career) {
    Object.assign(actors.player, { career: setup.career, charges: 0, hunt: false, shadow: false, absorbed: 0, aftershock: 0, careerCounter: false });
    if (setup.career.branch?.id === 'merchant') {
      actors.player.merchantGold = setup.practice ? 120 : setup.attributes.gold;
      actors.player.trades = 0;
    }
    if (setup.career.branch?.id === 'paladin') actors.player.holyPower = 0;
    if (setup.career.branch?.id === 'engineer') Object.assign(actors.player, { machine: null, machinePower: false });
    if (setup.career.branch?.id === 'druid') actors.player.druidForm = 'guard';
    if (setup.career.branch?.id === 'mimic') Object.assign(actors.player, { mimicReady: false, mimicSpent: false });
  }
  const rng = { seed: grid.seed };
  const speed = actors.player.stats.dex - actors.enemy.stats.dex;
  const first = (speed === 0 ? roll(rng, 2) === 0 : speed > 0) ? 'player' : 'enemy';
  return {
    ...setup, actors, grid: { ...grid, seed: rng.seed }, combatSeed: (seed ^ 0x9e3779b9) >>> 0,
    first, current: first, round: 1, phase: 'push', cast: false,
    pending: { player: [], enemy: [] }, ailments: [], resolution: '',
    attackingPhase: false,
    potionUsed: false,
    roundSkills: {}, turnActions: [], roundTurns: [], roundRolls: { player: null, enemy: null }, roundTiles: {}, lastRound: null,
    hint: null, fx: null, message: `${label(first)} đi trước.`,
  };
}

function copy(battle) {
  return {
    ...battle, actors: Object.fromEntries(Object.entries(battle.actors)
      .map(([id, value]) => [id, { ...value, spent: [...value.spent] }])),
    pending: { player: [...battle.pending.player], enemy: [...battle.pending.enemy] },
    ailments: [...battle.ailments],
    turnActions: [...battle.turnActions],
    fx: null, impacts: [],
  };
}

export function visibleAilments(actor) {
  const { poison, bleed, silenced, stunned, statusWard } = actor;
  return { poison, bleed, silenced, stunned, statusWard };
}

function impact(target, kind, amount = 0, text) {
  target.roundImpacts?.push({ actor: target.id, kind, amount, hp: target.hp, armor: target.shield,
    ailments: visibleAilments(target), ...(text ? { text } : {}) });
}

function queueRecovery(actor, amount, overflow = false) {
  if (overflow) actor.overflowRecovery += amount;
  else actor.roundRecovery += amount;
}

function heal(target, amount) {
  const hp = Math.min(target.maxHp - target.hp, amount);
  target.hp += hp;
  if (hp) impact(target, 'heal', hp);
  return hp;
}

function loseHp(target, amount, notes, ailment) {
  const lost = Math.min(target.hp, amount);
  if (!lost) return;
  target.hp -= lost;
  impact(target, ailment ?? 'hit', lost);
  notes.push(`${label(target.id)} mất ${lost} HP`);
  if (!target.hp) {
    const life = ['stand', 'revive'].find((id) => ownsSkill(target, id) && !target.spent.includes(id));
    if (life) {
      target.spent.push(life);
      target.hp = life === 'stand' ? 1 : Math.ceil(target.maxHp / 2);
      impact(target, 'heal', target.hp);
      notes.push(life === 'stand' ? 'Bất khuất' : 'Hồi sinh');
    }
  }
}

function hurt(target, amount, notes, { pierce = 0, ignoresDodge = false } = {}) {
  if (amount <= 0) {
    impact(target, 'zero');
    return 0;
  }
  if (target.ward) {
    target.ward -= 1;
    impact(target, 'block');
    notes.push(`${label(target.id)} chặn đòn`);
    return 0;
  }
  if (target.dodge && !ignoresDodge) {
    target.dodge -= 1;
    if (!target.dodge) target.riposte = 0;
    target.dodged = true;
    impact(target, 'miss');
    notes.push(`${label(target.id)} né đòn`);
    return 0;
  }
  const bypass = Math.min(pierce, target.shield, amount);
  const absorbed = Math.min(target.shield - bypass, amount - bypass);
  if (bypass) notes.push(`Xuyên ${bypass} Giáp`);
  target.shield -= absorbed;
  if (absorbed && target.skillIds.includes('enemy-quake')) target.quakeAbsorbed += absorbed;
  if (absorbed) {
    notes.push(`${absorbed} giáp hấp thụ`);
    if (amount === absorbed) impact(target, 'block', absorbed);
  }
  loseHp(target, amount - absorbed, notes);
  if (target.hp && absorbed && !target.shield && ownsSkill(target, 'talisman')) {
    const restored = heal(target, 2 + statBonus('spi', target.stats.spi));
    if (restored) notes.push(`Hộ phù hồi ${restored} HP`);
  }
  return absorbed;
}

const poisonTick = (actor) => actor.poison.reduce((sum, layer) => sum + layer.amount, 0);

function tickDamageOverTime(actor, notes, consume = false) {
  if (!actor.hp || (!actor.poison.length && !actor.bleed)) return [];
  const tries = Array(actor.poison.length + Number(Boolean(actor.bleed))).fill(poisonTick(actor));
  const tick = (layer) => !consume && layer.rounds > 1 ? { ...layer, rounds: layer.rounds - 1 } : null;
  const damage = (layer) => layer.amount * (consume ? layer.rounds : 1);
  const poisonDamage = actor.poison.reduce((sum, layer) => sum + damage(layer), 0);
  const bleedDamage = actor.bleed ? damage(actor.bleed) : 0;
  actor.poison = actor.poison.map(tick).filter(Boolean);
  if (actor.bleed) actor.bleed = tick(actor.bleed);
  const source = consume ? `Bộc Chú · ${label(actor.id)} chịu` : `${label(actor.id)} chịu`;
  if (poisonDamage) notes.push(`${source} Độc ${poisonDamage}`);
  if (bleedDamage) notes.push(`${source} Xuất huyết ${bleedDamage}`);
  // Let Hồi sinh and Bất khuất resolve once for the combined tick.
  loseHp(actor, poisonDamage + bleedDamage, notes, poisonDamage ? 'poison' : 'bleed');
  return tries;
}

function resolveCurseProc(battle, notes, rng, tries) {
  const { player, enemy } = battle.actors;
  if (player.career?.branch?.id !== 'hexweaver' || !enemy.hp) return;
  if (player.career.choice === 'poison-echo') {
    for (const damage of tries) {
      if (!damage || roll(rng, 100) >= poisonEchoChance) continue;
      notes.push(`Bồi Độc · ${damage} sát thương Độc`);
      loseHp(enemy, damage, notes, 'poison');
      return;
    }
  }
  if (player.career.choice !== 'curse-disorder') return;
  const { pressure, silence, stun } = disorderOdds;
  for (let remaining = tries.length; remaining > 0; remaining -= 1) {
    const result = roll(rng, 100);
    if (result >= pressure + silence + stun) continue;
    if (result < pressure) {
      enemy.pressure = Math.max(enemy.pressure, 2);
      impact(enemy, 'pressure', 0, 'ÁP LỰC');
      notes.push('Loạn Chú · Gây 2 Áp lực');
    } else {
      const type = result < pressure + silence ? 'silence' : 'stun';
      battle.ailments.push({ target: 'enemy', type });
      notes.push(`Loạn Chú · ${ailmentNames[type]}`);
    }
    return;
  }
}

function cleanseActor(actor, clearBait) {
  const cleared = [actor.poison.length && ailmentNames.poison, actor.bleed && ailmentNames.bleed,
    actor.silenced && ailmentNames.silence, actor.pressure && 'Áp lực', clearBait && actor.baited && 'Khiêu khích'].filter(Boolean);
  actor.pressure = 0;
  actor.poison = [];
  actor.bleed = null;
  actor.silenced = false;
  if (clearBait) actor.baited = false;
  return cleared;
}

function resolveAilments(battle, notes, rng, curseTries) {
  for (const actor of Object.values(battle.actors)) {
    const tries = tickDamageOverTime(actor, notes);
    if (actor.id === 'enemy') curseTries.push(...tries);
    actor.silenced = false;
    actor.stunned = false;
  }
  resolveCurseProc(battle, notes, rng, curseTries);
  for (const { target: id, type, amount, chance } of battle.ailments) {
    const target = battle.actors[id];
    if (!target.hp) continue;
    const name = ailmentNames[type];
    if (type === 'stun' && chance !== undefined && roll(rng, 100) >= chance) continue;
    const immune = (type === 'silence' && target.silenceUntil >= battle.round) ||
      (type === 'stun' && target.stunUntil >= battle.round);
    if (immune) {
      notes.push(`${label(id)} miễn ${name} liên tiếp`);
      continue;
    }
    if (target.statusWard) {
      target.statusWard = false;
      impact(target, 'ward', 0, `Chặn ${name}`);
      notes.push(`${label(id)} dùng Hộ Ấn chặn ${name}`);
      continue;
    }
    if (type === 'silence') {
      target.silenced = true;
      target.silenceUntil = battle.round + 1;
    } else if (type === 'stun') {
      target.stunned = true;
      target.stunUntil = battle.round + 1;
    } else if (type === 'poison') {
      target.poison = [...target.poison, { amount, rounds: 2 }]
        .sort((a, b) => b.amount - a.amount || b.rounds - a.rounds).slice(0, poisonStackLimit);
    } else {
      target.bleed = { amount: Math.max(amount, target.bleed?.amount ?? 0), rounds: 2 };
    }
    impact(target, type);
    notes.push(`${label(id)} ${type === 'stun' ? 'bị' : 'nhiễm'} ${name}${type === 'poison' ? ` (${target.poison.length} lớp)` : ''}`);
  }
  for (const actor of Object.values(battle.actors)) actor.statusWard = false;
  battle.ailments = [];
}

function settle(battle) {
  if (!battle.actors.enemy.hp && !battle.actors.player.hp) battle.outcome = 'draw';
  else if (!battle.actors.enemy.hp) battle.outcome = 'won';
  else if (!battle.actors.player.hp) battle.outcome = 'lost';
  return battle.outcome !== 'active';
}

function careerDodge(active, target, notes, replies, fromSkill) {
  if (target.career?.branch?.id !== 'duelist') return;
  if (fromSkill && !target.careerDodgeBonus && target.career.choice === 'recover') {
    target.careerDodgeBonus = true;
    target.bolts += 1;
    notes.push('Hồi Bộ +1 Sấm');
  }
  if (target.careerCounter && !(fromSkill && target.shadow)) return;
  target.careerCounter = true;
  const shadowStrike = fromSkill && target.shadow;
  if (shadowStrike) target.shadowCounter = true;
  const amount = 2 + statBonus('str', target.stats.str) + (target.career.choice === 'riposte' ? 2 : 0) +
    (shadowStrike ? statBonus('dex', target.stats.dex) : 0);
  replies.push({ target: active.id, amount });
  notes.push(`Phản Kiếm ${amount}`);
}

export function drinkPuzzlePotion(battle, potion) {
  const player = battle.actors.player;
  if (battle.outcome !== 'active' || battle.current !== 'player' || player.stunned || battle.potionUsed ||
      !battle.potions?.[potion.id] || player.hp >= player.maxHp) return battle;
  const state = copy(battle);
  queueRecovery(state.actors.player, potion.heal);
  state.potions = { ...state.potions, [potion.id]: state.potions[potion.id] - 1 };
  state.potionUsed = true;
  state.message = `Bạn dùng ${potion.title.toLowerCase()} · Hồi tối đa ${potion.heal} HP chờ tính.`;
  state.turnActions.push(state.message);
  return state;
}

function careerAbsorption(target, attacker, absorbed, notes, replies) {
  if (!target.hp || !absorbed || !target.career) return;
  const { branch, choice } = target.career;
  if (branch?.id !== 'rebound' && choice !== 'renew') return;
  target.absorbed += absorbed;
  if (target.absorbed < 6 || target.careerCounter) return;
  target.careerCounter = true;
  if (choice === 'renew' || choice === 'anchor') {
    const restored = heal(target, 2 + statBonus('spi', target.stats.spi));
    if (restored) notes.push(`${choice === 'renew' ? 'Giữ Mạch' : 'Neo Trụ'} hồi ${restored} HP`);
  }
  if (branch?.id === 'rebound') {
    const amount = 3 + statBonus('str', target.stats.str) + (choice === 'force' ? 3 : 0);
    replies.push({ target: attacker, amount });
    notes.push(`Phản Chấn ${amount}`);
  }
}

function swordWave(battle, active, target, hit, notes, replies, rng) {
  const { pursuit, pierce, stunOnHit, bleedOnHp } = hit;
  let damage = hit.amount;
  if (active.pressure) {
    damage = Math.max(0, damage - active.pressure);
    active.pressure = 0;
    notes.push('Áp lực giảm đòn Kiếm');
  }
  if (active.baited) {
    active.baited = false;
    target.baitReady = true;
  }
  const marked = active.career?.branch?.id === 'hunter' && active.hunt && !pursuit && damage > 0;
  const tracked = damage > 0 && (pursuit || marked) && active.career.choice === 'track';
  if (marked) {
    active.hunt = false;
    if (!target.ward && !target.dodge) damage += 2 + statBonus('int', active.stats.int);
  }
  const dodgedBySkill = !pursuit && damage > 0 && target.dodge > 0 && !target.ward;
  if (target.riposte && dodgedBySkill) {
    const amount = target.riposte;
    target.riposte = 0;
    hurt(target, damage, notes);
    notes.push(`Lách bước phản kích ${amount}`);
    replies.push({ target: active.id, amount });
    if (tracked) { active.hunt = true; notes.push('Bám Dấu giữ Dấu Săn'); }
    return;
  }
  if (!pursuit && damage > 0 && !target.ward && !target.dodge) {
    const chance = Math.max(1, puzzleDodgeChance(target.stats.dex) - (marked ? 8 : 0));
    if (roll(rng, 100) < chance) {
      target.dodged = true;
      impact(target, 'miss');
      notes.push(`${label(target.id)} né Kiếm nhờ DEX (${chance}%)`);
      careerDodge(active, target, notes, replies, false);
      if (tracked) { active.hunt = true; notes.push('Bám Dấu giữ Dấu Săn'); }
      return;
    }
  }
  if (dodgedBySkill) careerDodge(active, target, notes, replies, true);
  if (tracked && (target.ward || dodgedBySkill)) {
    active.hunt = true;
    notes.push('Bám Dấu giữ Dấu Săn');
  }
  const connects = damage > 0 && !target.ward && !dodgedBySkill;
  const absorbed = hurt(target, damage, notes, { pierce, ignoresDodge: pursuit });
  if (connects) {
    if ((marked || pursuit) && active.career.choice === 'corner') {
      battle.ailments.push({ target: target.id, type: 'poison', amount: 2 });
    }
    if (bleedOnHp && damage > absorbed) battle.ailments.push({ target: target.id, type: 'bleed', amount: bleedOnHp });
    if (stunOnHit) battle.ailments.push({ target: target.id, type: 'stun', chance: stunOnHit });
  }
  careerAbsorption(target, active.id, absorbed, notes, replies);
  if (!target.hp || damage < 8 || !absorbed) return;
  if (ownsSkill(target, 'mark') && target.guarded) {
    target.openings += 1;
    target.guarded = false;
    notes.push('Đánh dấu một Sơ hở');
  }
  if (ownsSkill(target, 'pulse')) target.queuedHeal = 2;
  if (ownsSkill(target, 'rebound')) {
    notes.push('Phản chấn');
    replies.push({ target: active.id, amount: 2 + statBonus('str', target.stats.str) });
  }
}

function isSkillSword(skill, index) {
  return Boolean(skill && index >= skill.swordIndex && index < skill.swordIndex + skill.swordCount);
}

export function roundCounters(battle, id) {
  const actor = battle.actors[id];
  const skill = battle.roundSkills?.[id];
  const sword = battle.pending[id].reduce((sum, hit, index) =>
    hit.type === 'sword' && !isSkillSword(skill, index) ? sum + hit.amount : sum, 0);
  return { sword, shield: actor.shield, heart: actor.roundRecovery + actor.overflowRecovery,
    bolt: battle.roundTiles?.[id]?.bolt ?? 0 };
}

function consumeCounter(battle, actor, from, type, amount) {
  if (!amount) return;
  if (battle.impacts.length === from) impact(actor, 'consume');
  const event = battle.impacts[from];
  event.consumed = { actor: actor.id, type, amount };
}

function resolveRound(battle) {
  for (const actor of Object.values(battle.actors)) actor.roundImpacts = battle.impacts;
  const notes = [];
  const rng = { seed: battle.combatSeed };
  const curseTries = [];
  const { player, enemy } = battle.actors;
  for (const id of [battle.first, other(battle.first)]) {
    const active = battle.actors[id];
    const target = battle.actors[other(id)];
    if (!active.hp || !target.hp) break;
    const replies = [];
    const recoveryStart = battle.impacts.length;
    const restored = heal(active, active.roundRecovery);
    const overflow = heal(active, active.overflowRecovery);
    const bonusArmor = active.overflowRecovery - overflow;
    if (restored + overflow) notes.push(`${label(id)} hồi ${restored + overflow} HP`);
    if (bonusArmor) {
      active.shield += bonusArmor;
      impact(active, 'ward', bonusArmor, `+${bonusArmor} Giáp`);
      notes.push(`${label(id)} nhận ${bonusArmor} Giáp từ hồi dư`);
    }
    consumeCounter(battle, active, recoveryStart, 'heart', active.roundRecovery + active.overflowRecovery);
    const skill = battle.roundSkills?.[id];
    const entries = [...battle.pending[id].entries()];
    const isBoardSword = ([index, hit]) => hit.type === 'sword' && !isSkillSword(skill, index);
    const swords = entries.filter(isBoardSword);
    const otherHits = entries.filter((entry) => !isBoardSword(entry));
    let castShown = false;
    for (const group of [swords, otherHits]) {
      if (group === otherHits) consumeCounter(battle, active, battle.impacts.length, 'bolt', battle.roundTiles?.[id]?.bolt);
      if (!target.hp) break;
      for (const [index, hit] of group) {
        if (!target.hp) break;
        if (!castShown && skill && (hit.skillId === skill.id || isSkillSword(skill, index))) {
          impact(active, 'skill', 0, skill.name);
          castShown = true;
        }
        const hitStart = battle.impacts.length;
        if (hit.type === 'sword') {
          swordWave(battle, active, target, hit, notes, replies, rng);
        } else if (hit.type === 'dot') {
          const tries = tickDamageOverTime(target, notes, true);
          if (id === 'player') curseTries.push(...tries);
        } else {
          const connects = hit.amount > 0 && !target.ward && !target.dodge;
          if (hit.stunOnHit && connects) {
            battle.ailments.push({ target: target.id, type: 'stun', chance: hit.stunOnHit });
          }
          if (hit.amount > 0 && !target.ward && target.dodge) careerDodge(active, target, notes, replies, true);
          const absorbed = hurt(target, hit.amount, notes);
          if (id === 'player' && hit.magic && connects && hit.amount > absorbed) curseTries.push(poisonTick(target));
          careerAbsorption(target, id, absorbed, notes, replies);
        }
        if (group === swords) consumeCounter(battle, active, hitStart, 'sword', hit.amount);
      }
    }
    if (target.hp) {
      for (const { target: defender, amount } of replies) {
        if (!active.hp) break;
        hurt(battle.actors[defender], amount, notes);
      }
    } else {
      notes.push(`${label(target.id)} gục trước khi giải quyết phần còn lại`);
    }
  }
  if (player.shadow && !player.shadowCounter && player.hp > 0 && enemy.hp > 0) {
    const amount = 6 + statBonus('dex', player.stats.dex);
    hurt(enemy, amount, notes);
    notes.push('Ảnh Bộ Phản Sát · đánh trả khi chưa phản kích bằng Né');
  }
  if (player.hp && enemy.hp) resolveAilments(battle, notes, rng, curseTries);
  else battle.ailments = [];
  if (enemy.siegeChargeRound === battle.round) {
    enemy.siegeChargeRound = 0;
    notes.push('Nạp Lò hết tích lực');
  }
  if (enemy.skillIds.includes('enemy-quake')) {
    enemy.quakeReady = enemy.quakeAbsorbed >= quakeAbsorption;
    if (enemy.quakeReady && enemy.hp) notes.push(`Giáp boss đã đỡ ${enemy.quakeAbsorbed} sát thương · Chấn Địa sẵn sàng ở vòng kế`);
    enemy.quakeAbsorbed = 0;
  }
  if (enemy.skillIds.includes('enemy-thunderclap') && !enemy.thunderCastRound &&
      player.hp && enemy.hp && enemy.hp * 2 <= enemy.maxHp) {
    enemy.thunderCastRound = battle.round + 2;
    notes.push(`Boss tụ sét · Lôi Kích từ vòng ${enemy.thunderCastRound}`);
  }
  for (const actor of Object.values(battle.actors)) {
    if (actor.stepRefund && actor.dodge && actor.hp > 0) {
      actor.bolts += 1;
      notes.push('Lách bước chưa dùng · Hoàn 1 Sấm');
    }
    const expired = [actor.shield && `${actor.shield} giáp dư`, actor.dodge && `${actor.dodge} lần Né`].filter(Boolean);
    if (expired.length) notes.push(`${label(actor.id)} mất ${expired.join(' và ')} khi hết vòng`);
    delete actor.roundImpacts;
    actor.shield = 0;
    actor.roundRecovery = 0;
    actor.overflowRecovery = 0;
    actor.dodge = 0;
    actor.riposte = 0;
    if (actor.career) {
      actor.shadow = false;
      actor.shadowCounter = false;
      actor.stepRefund = false;
      if (actor.career.branch?.id === 'rebound' && actor.absorbed) {
        actor.aftershock = Math.min(10, actor.aftershock + actor.absorbed);
        notes.push(`Dư Chấn ${actor.aftershock}/10`);
      }
      actor.absorbed = 0;
      actor.careerCounter = false;
      actor.careerDodgeBonus = false;
    }
  }
  const attackPhase = battle.opponent?.attackPhase;
  if (attackPhase && !battle.attackingPhase && enemy.hp > 0 && enemy.hp * 2 <= enemy.maxHp && battle.actors.player.hp > 0) {
    battle.attackingPhase = true;
    enemy.skillIds = attackPhase.skills;
    notes.push('Boss chuyển sang Thế công');
    if (attackPhase.cleanse) {
      const cleared = cleanseActor(enemy, true);
      notes.push(`Boss dùng Giải Ấn${cleared.length ? ` · Xóa ${cleared.join(', ')}` : ''}`);
    }
  }
  battle.pending = { player: [], enemy: [] };
  battle.combatSeed = rng.seed;
  battle.resolution = `Cuối vòng ${battle.round} · ${notes.join(' · ') || 'Không có sát thương lên HP.'}`;
  return settle(battle);
}

function queueSwordWaves(battle, amounts, notes, { huntDamage, pierce, bleedOnHp, stunOnHit } = {}) {
  const active = battle.actors[battle.current];
  const target = battle.actors[other(battle.current)];
  const choice = active.career?.choice;
  for (const amount of amounts) {
    battle.pending[battle.current].push({ type: 'sword', amount, ...(huntDamage ? { pursuit: true } : {}), ...(pierce ? { pierce } : {}),
      ...(bleedOnHp ? { bleedOnHp } : {}), ...(stunOnHit ? { stunOnHit } : {}) });
    if (choice !== 'chain' && choice !== 'press') continue;
    active.swordPair = !active.swordPair;
    if (active.swordPair) continue;
    if (choice === 'chain') {
      const followUp = 2 + statBonus('str', active.stats.str);
      battle.pending[battle.current].push({ type: 'sword', amount: followUp });
      notes.push(`Liên Kiếm thêm một nhát ${followUp} sát thương`);
    } else {
      target.pressure = Math.max(target.pressure, Math.min(6, target.pressure + 2));
      if (!notes.includes('Ép Thế kích hoạt')) notes.push('Ép Thế kích hoạt');
    }
  }
}

export function pushPuzzle(battle, move) {
  if (battle.outcome !== 'active' || battle.phase !== 'push' || battle.actors[battle.current].stunned || battle.merchantOffer) return battle;
  const result = resolveShift(battle.grid, move);
  if (!result) return battle;
  const state = copy(battle);
  const active = state.actors[state.current];
  const target = state.actors[other(state.current)];
  const notes = [];
  const history = [];
  const branch = active.career?.branch?.id;
  const choice = active.career?.choice;
  let swordUsed = false;
  let shieldUsed = false;
  let healUsed = false;
  let longest = 0;
  let boltsMatched = 0;
  let shieldsMatched = 0;
  let swordsMatched = 0;
  let heartsMatched = 0;
  let healing = 0;
  let hasPressure = false;
  const queuedBefore = state.pending[state.current].length;
  for (const [index, wave] of result.waves.entries()) {
    const { sword, shield, heart, bolt } = wave.counts;
    if (shield) {
      const extra = !shieldUsed && branch === 'bulwark' ? (choice === 'wall' ? 5 : 2) : 0;
      active.shield += shield * 2 + extra;
      shieldsMatched += shield;
      shieldUsed = true;
      active.guarded = true;
      if (active.dodged && ownsSkill(active, 'breath')) {
        active.momentum = true;
        const recovery = 1 + statBonus('vit', active.stats.vit);
        queueRecovery(active, recovery);
        healing += recovery;
      }
    }
    if (heart) {
      heartsMatched += heart;
      const extra = !healUsed && branch === 'healer' && active.hp * 2 <= active.maxHp ? 1 + statBonus('spi', active.stats.spi) : 0;
      const recovery = heart + (healUsed ? 0 : statBonus('spi', active.stats.spi) + extra);
      queueRecovery(active, recovery);
      if (extra) {
        const damage = extra + 1;
        state.pending[state.current].push({ type: 'skill', amount: damage, skillId: 'career-nurture' });
        notes.push(`Bồi Dưỡng · ${damage} sát thương phép chờ tính`);
      }
      healUsed = true;
      healing += recovery;
    }
    if (bolt) {
      active.bolts += bolt;
      boltsMatched += bolt;
    }
    if (wave.longest >= 4) {
      target.pressure = Math.max(target.pressure, pressureFromCha(active.stats.cha));
      hasPressure = true;
    }
    longest = Math.max(longest, wave.longest);
    if (sword) {
      let damage = sword * 2 + (index === 0 ? 0 : 2);
      if (!swordUsed) {
        damage += statBonus('str', active.stats.str);
        if (active.dodged && ownsSkill(active, 'exploit')) damage += 2 + statBonus('str', active.stats.str);
        if (active.baitReady && ownsSkill(active, 'read')) {
          damage += 2 + statBonus('int', active.stats.int);
          active.baitReady = false;
          active.openings += 1;
        }
      }
      swordUsed = true;
      swordsMatched += sword;
      queueSwordWaves(state, [damage], notes);
    }
    history.push(wave);
  }
  if (branch === 'thunder' && boltsMatched >= 3) {
    if (active.charges < 2) {
      active.charges += 1;
      notes.push(`Tụ Điện ${active.charges}/2`);
    }
    if (choice === 'static') {
      active.shield += 2;
      notes.push('Tĩnh Điện +2 giáp');
    }
  }
  if (choice === 'conduit' && boltsMatched >= 4) {
    active.bolts += 1;
    notes.push('Dẫn Lôi +1 Sấm');
  }
  if (branch === 'paladin' && heartsMatched > 0 && active.holyPower < holyPowerLimit) {
    active.holyPower += 1;
    notes.push(`+1 Thánh Lực (${active.holyPower}/${holyPowerLimit})`);
  }
  if (branch === 'druid' && swordsMatched !== shieldsMatched) {
    const form = swordsMatched > shieldsMatched ? 'hunt' : 'guard';
    if (active.druidForm !== form) {
      active.druidForm = form;
      notes.push(`Chuyển sang ${druidFormNames[form]}`);
    }
  }
  const engineer = state.actors.player;
  if (engineer.machine && rowMatches(result.waves[0], engineer.machine.row)) {
    const row = rowName(engineer.machine.row);
    engineer.machine = null;
    if (state.current === 'player') {
      const pulse = devicePulse(engineer);
      state.pending.player.push({ type: 'skill', amount: pulse.damage, skillId: 'career-install-machine' });
      engineer.shield += pulse.shield;
      if (engineer.career.level === 120) engineer.machinePower = true;
      notes.push(`Máy hàng ${row} khai hỏa · ${pulse.damage} sát thương phép chờ tính${pulse.shield ? ` · +${pulse.shield} Giáp` : ''}`);
    } else {
      notes.push(`Đối thủ phá máy hàng ${row}`);
    }
  }
  const followedHint = battle.hint?.axis === move.axis && battle.hint.index === move.index && battle.hint.step === move.step;
  if (choice === 'board' && followedHint) {
    active.bolts += 1;
    notes.push('Đọc Bàn hoàn 1 Sấm');
  }
  if (branch === 'strategist' && (followedHint || longest >= 4 || result.waves.length >= 2) && active.openings < 2) {
    active.openings += 1;
    notes.push(`Sơ hở ${active.openings}/2`);
    if (choice === 'read') {
      target.pressure = Math.max(target.pressure, Math.min(10, 3 + statBonus('cha', active.stats.cha)));
      hasPressure = true;
    }
  }
  if (ownsSkill(active, 'harmony')) {
    const affinity = swordUsed ? 'sword' : active.guarded ? 'shield' : null;
    if (affinity && active.lastAffinity && affinity !== active.lastAffinity) active.rhythm += 1;
    if (affinity) active.lastAffinity = affinity;
  }
  active.dodged = false;
  state.grid = { board: result.board, bag: result.bag, seed: result.seed };
  state.hint = null;
  state.phase = 'skill';
  state.fx = { waves: history, reshuffled: result.reshuffled };
  const swordDamage = state.pending[state.current].slice(queuedBefore).reduce((sum, hit) => sum + (hit.type === 'sword' ? hit.amount : 0), 0);
  const summary = [`${history.length} đợt ghép`, swordsMatched && `${swordsMatched} Kiếm`, shieldsMatched && `${shieldsMatched} Khiên`,
    heartsMatched && `${heartsMatched} Tim`, boltsMatched && `+${boltsMatched} Sấm`, healing && `+${healing} HP hồi chờ tính`,
    (hasPressure || notes.includes('Ép Thế kích hoạt')) && `Áp lực ${target.pressure}`,
    swordDamage && `${swordDamage} sát thương Kiếm chờ tính`, ...notes, result.reshuffled && 'Xáo lại bàn'].filter(Boolean).join(' · ');
  state.roundRolls = { ...state.roundRolls, [state.current]: summary };
  state.roundTiles = { ...state.roundTiles,
    [state.current]: { sword: swordsMatched, shield: shieldsMatched, heart: heartsMatched, bolt: boltsMatched } };
  state.message = `${label(state.current)} · ${summary}.`;
  return state;
}

export function castPuzzle(battle, id, { row } = {}) {
  const skill = skillOptions(battle, battle.current).find((entry) => entry.id === id && entry.ready);
  if (!skill) return battle;
  if (id === 'career-install-machine' && (!Number.isInteger(row) || row < 0 || row >= size)) return battle;
  const state = copy(battle);
  const active = state.actors[state.current];
  const target = state.actors[other(state.current)];
  const effect = puzzleSkillEffect(id, active, state);
  const notes = [`${label(state.current)} dùng ${skill.name}`];
  if (id === 'career-coop') notes.push(active.petSkill.name);
  state.cast = true;
  state.roundSkills = { ...state.roundSkills, [active.id]: { id, name: skill.name } };
  active.bolts -= skill.cost;
  if (effect.installMachine) {
    active.machine = { row, expiresRound: state.round + 1 };
    notes.push(`Đặt ở hàng ${rowName(row)}`);
  }
  if (effect.spendMachinePower) {
    active.machinePower = false;
    notes.push('Tiêu 1 Dư Điện');
  }
  if (active.id === 'enemy' && target.career?.mimic?.id === id && !target.mimicReady && !target.mimicSpent) {
    target.mimicReady = true;
    notes.push(`Bạn ghi được bản sao ${skill.name}`);
  }
  if (effect.spendMimic) {
    active.mimicReady = false;
    active.mimicSpent = true;
    notes.push(`Dùng bản sao ${active.career.mimic.name}`);
  }
  if (effect.holyCost) {
    active.holyPower -= effect.holyCost;
    notes.push(`Tiêu ${effect.holyCost} Thánh Lực`);
    if (effect.shield) notes.push(`Hộ Đạo · +${effect.shield} Giáp`);
  }
  if (effect.chargeSiege) {
    active.siegeChargeRound = state.round + 1;
    notes.push(`Nện Lò được cường hóa ở vòng ${active.siegeChargeRound}`);
  }
  if (id === 'enemy-siege' && active.siegeChargeRound === state.round) active.siegeChargeRound = 0;
  if (skill.gold) active.merchantGold -= skill.gold;
  if (effect.trades) active.trades += effect.trades;
  if (skill.once) active.spent.push(id);
  if (effect.cleanse) {
    const cleared = cleanseActor(active, effect.clearBait);
    if (cleared.length) notes.push(`Giải hiệu ứng · ${cleared.join(', ')}`);
  }
  if (!effect.cleanse && effect.clearBait) active.baited = false;
  if (effect.hunt) active.hunt = true;
  if (effect.huntDamage) active.hunt = false;
  if (effect.spendAftershock) active.aftershock = 0;
  if (effect.charges) active.charges += effect.charges;
  if (effect.shadow) active.shadow = true;
  if (id === 'career-step') active.stepRefund = true;
  active.shield += effect.shield ?? 0;
  if (effect.shield && (id === active.petSkill?.id || ['career-coop', 'career-overload', 'career-wild-instinct',
    'career-dual-form', 'career-mimic', 'career-greater-echo'].includes(id))) notes.push(`+${effect.shield} Giáp`);
  if (effect.statusWard) {
    active.statusWard = true;
    notes.push('Hộ Ấn · Chặn 1 hiệu ứng trong vòng');
  }
  active.ward = Math.max(active.ward, effect.ward ?? 0);
  active.dodge = Math.max(active.dodge, effect.dodge ?? 0);
  active.riposte = effect.riposte ?? active.riposte;
  active.rhythm += effect.rhythm ?? 0;
  active.openings += effect.openings ?? 0;
  if (effect.petCommand && !active.petCommand) {
    active.petCommand = true;
    notes.push('Chuẩn bị 1 Hiệu Lệnh');
  }
  const spendsCommand = id === 'career-coop' || (id === active.petSkill?.id && active.career?.choice === 'lure');
  if (spendsCommand && active.petCommand) {
    active.petCommand = false;
    if (active.career?.choice === 'lure') {
      target.pressure = Math.max(target.pressure, 3);
      notes.push(`Dẫn Dụ · Áp lực ${target.pressure}`);
    }
    notes.push('Tiêu 1 Hiệu Lệnh');
  }
  target.pressure = Math.max(target.pressure, effect.pressure ?? 0);
  if (effect.pressure) notes.push(`Áp lực ${target.pressure}`);
  if (effect.drain) {
    const drained = Math.min(target.bolts, effect.drain);
    target.bolts -= drained;
    notes.push(`${label(target.id)} mất ${drained} Sấm`);
  }
  target.baited ||= Boolean(effect.bait);
  target.skipPush ||= Boolean(effect.skipPush);
  if (effect.spendBait) active.baitReady = false;
  if (effect.spendMomentum) active.momentum = false;
  if (effect.heal) {
    const extra = id === 'career-mend' && active.career?.choice === 'aid' && active.hp * 3 <= active.maxHp ?
      2 + statBonus('spi', active.stats.spi) : 0;
    queueRecovery(active, effect.heal + extra, effect.overflow);
    notes.push(`Hồi ${effect.heal + extra} HP chờ tính`);
  }
  if (effect.dotAdvance) {
    state.pending[state.current].push({ type: 'dot', amount: 0, skillId: id });
    notes.push('Kéo sớm sát thương theo thời gian chờ tính');
  }
  if (effect.damage) {
    state.pending[state.current].push({ type: 'skill', amount: effect.damage, skillId: id,
      ...(effect.magic && active.career?.branch?.id === 'hexweaver' ? { magic: true } : {}),
      ...(effect.stunOnHit ? { stunOnHit: effect.stunOnHit } : {}) });
    notes.push(`${effect.damage} sát thương chờ tính`);
  }
  let ailment = effect.ailment;
  if (effect.randomCurse) {
    const rng = { seed: state.combatSeed };
    ailment = roll(rng, 100) < curseBleedChance ? { type: 'bleed', amount: 3 } : { type: 'poison', amount: 2 };
    state.combatSeed = rng.seed;
  }
  if (ailment) {
    state.ailments.push({ ...ailment, target: target.id });
    notes.push(`${ailmentNames[ailment.type]} chờ áp cuối vòng`);
  }
  if (effect.coinDamage) {
    active.trades = Math.min(2, active.trades + 1);
    const choice = active.career.choice;
    if (choice === 'big-spend' || choice === 'supply') {
      state.merchantOffer = { choice, damage: effect.coinDamage };
    } else {
      state.pending.player.push({ type: 'skill', amount: effect.coinDamage, skillId: id });
    }
    notes.push(`−${skill.gold} Vàng · Giao Dịch ${active.trades}/2 · Ném Xu ${effect.coinDamage} sát thương gốc`);
  }
  if (effect.swordWaves) {
    const swordIndex = state.pending[state.current].length;
    queueSwordWaves(state, effect.swordWaves, notes, effect);
    Object.assign(state.roundSkills[active.id], { swordIndex, swordCount: state.pending[state.current].length - swordIndex });
    notes.push(`${effect.swordWaves.join(' + ')} sát thương Kiếm chờ tính`);
  }
  if (effect.followUp) {
    state.pending[state.current].push({ type: 'skill', amount: effect.followUp, skillId: id });
    notes.push(`${effect.holyCost ? 'Thánh Lực' : effect.spendMimic ? 'Đại Vọng' : 'Chủ phối hợp'} · ${effect.followUp} sát thương phép chờ tính`);
  }
  if (effect.hint) {
    state.hint = chooseMove(state, active.stats.int);
    if (state.hint && id === 'career-analyze') notes.push('Làm theo mũi tên được tô sáng để ghi Sơ hở');
  }
  state.message = notes.join(' · ') + '.';
  state.turnActions.push(state.message);
  return state;
}

export function canCapture(battle) {
  const enemy = battle.actors.enemy;
  return !battle.practice && Boolean(battle.opponent) && [0, 1].includes(battle.stage) && Boolean(battle.attempt) &&
    battle.outcome === 'active' && battle.current === 'player' && !battle.actors.player.stunned && !battle.captureTried && !battle.cast &&
    enemy.hp > 0 && enemy.hp * 100 <= enemy.maxHp * captureHpLimit;
}

export function attemptCapture(battle) {
  if (!canCapture(battle)) return battle;
  const state = copy(battle);
  const rng = { seed: state.combatSeed };
  const caught = roll(rng, 100) < captureChance(state.actors.player.stats.cha);
  state.combatSeed = rng.seed;
  state.cast = true;
  state.captureTried = true;
  if (caught) {
    state.outcome = 'won';
    state.captured = true;
  }
  state.message = caught ? 'Thu phục thành công · Nhận trứng.' : 'Thu phục thất bại · Trận đấu tiếp tục.';
  state.turnActions.push(state.message);
  return state;
}

export function resolveMerchantOffer(battle, id) {
  if (battle.outcome !== 'active' || battle.current !== 'player' || !battle.merchantOffer) return battle;
  const { choice, damage: baseDamage } = battle.merchantOffer;
  const supply = choice === 'supply' ? merchantSupplies(battle.actors.player.stats.int).find((item) => item.id === id) : null;
  const bigSpend = choice === 'big-spend' && id === 'big-spend';
  if (id !== 'normal' && !supply && !bigSpend) return battle;
  const price = bigSpend ? coinTossPrice : supply?.price ?? 0;
  if (battle.actors.player.merchantGold < price) return battle;
  const state = copy(battle);
  const actor = state.actors.player;
  actor.merchantGold -= price;
  state.merchantOffer = null;
  const notes = [];
  let damage = baseDamage;
  if (bigSpend) {
    const rng = { seed: state.combatSeed };
    const multiplier = bigSpendMultiplier(roll(rng, 100));
    state.combatSeed = rng.seed;
    damage = Math.floor(damage * multiplier);
    notes.push(`Chi Đậm · ×${String(multiplier).replace('.', ',')} · −${price} Vàng`);
  } else if (supply) {
    notes.push(`Buôn Vật Tư · −${price} Vàng`);
    if (id === 'supply-heal') {
      queueRecovery(actor, supply.amount);
      notes.push(`Hồi ${supply.amount} HP chờ tính`);
    }
    if (id === 'supply-armor') {
      actor.shield += supply.amount;
      notes.push(`+${supply.amount} Giáp`);
    }
    if (id === 'supply-magic') notes.push(`+${supply.amount} sát thương phép chờ tính`);
  }
  state.pending.player.push({ type: 'skill', amount: damage, skillId: 'career-coin' });
  if (id === 'supply-magic') state.pending.player.push({ type: 'skill', amount: supply.amount, skillId: id });
  notes.push(`Ném Xu · ${damage} sát thương chờ tính`);
  state.message = notes.join(' · ');
  state.turnActions.push(state.message);
  return state;
}

export function advancePuzzle(battle) {
  if (battle.outcome !== 'active') return battle;
  if (battle.merchantOffer) return resolveMerchantOffer(battle, 'normal');
  const state = copy(battle);
  if (state.phase === 'push') {
    state.phase = 'skill';
    state.message = `${label(state.current)} đã hết thời gian đẩy ô.`;
    state.turnActions.push(state.message);
    return state;
  }
  state.current = other(state.current);
  const endsRound = state.current === state.first;
  const machine = state.actors.player.machine;
  if (battle.current === 'player' && machine && machine.expiresRound <= state.round) {
    state.actors.player.machine = null;
    state.turnActions.push(`Máy hàng ${rowName(machine.row)} hết hạn`);
  }
  state.roundTurns = [...state.roundTurns, { actor: battle.current, actions: state.turnActions, roll: state.roundRolls[battle.current] }];
  if (endsRound) {
    const finished = resolveRound(state);
    state.lastRound = {
      round: state.round, turns: state.roundTurns, resolution: state.resolution,
      actors: Object.fromEntries(Object.entries(state.actors).map(([id, actor]) => [id, { ...actor }])),
    };
    if (finished) {
      state.message = state.resolution;
      return state;
    }
    state.round += 1;
    state.roundSkills = {};
    state.roundTurns = [];
    state.roundRolls = { player: null, enemy: null };
    state.roundTiles = {};
  }
  state.turnActions = [];
  const active = state.actors[state.current];
  state.phase = active.stunned || active.skipPush ? 'skill' : 'push';
  state.cast = false;
  state.hint = null;
  state.message = active.stunned ? `${label(state.current)} bị Choáng, mất lượt.` :
    active.skipPush ? `${label(state.current)} bị Đảo thế, bỏ nước đẩy.` : `Đến lượt ${label(state.current).toLowerCase()}.`;
  if (active.stunned || active.skipPush) state.turnActions.push(state.message);
  active.skipPush = false;
  active.guarded = false;
  active.swordPair = false;
  if (active.career?.choice === 'care') {
    const restored = heal(active, 2);
    if (restored) state.turnActions.push(`Điều Dưỡng +${restored} HP`);
  }
  if (active.queuedHeal) {
    const restored = heal(active, active.queuedHeal);
    active.queuedHeal = 0;
    if (restored) {
      const recovery = `Giữ mạch hồi ${restored} HP.`;
      state.message += ` ${recovery}`;
      state.turnActions.push(recovery);
    }
  }
  return state;
}

export function chooseMove(battle, insight = 0) {
  const active = battle.actors[battle.current];
  const target = battle.actors[other(battle.current)];
  const missing = active.maxHp - active.hp;
  const pending = battle.pending[target.id].reduce((sum, hit) => sum + hit.amount, 0);
  const atRisk = pending >= active.hp + active.shield;
  const opponent = active.id === 'enemy' ? battle.opponent : null;
  const focus = battle.attackingPhase ? opponent?.attackPhase?.focus : opponent?.focus;
  const focusWeight = opponent?.attackPhase ? 2 : 1;
  const value = (match) => {
    const { counts, longest } = match;
    const { sword, shield, heart, bolt } = counts;
    const favored = focus === 'heart' ? Math.min(missing, heart) :
      focus === 'shield' && active.shield >= 5 ? 0 : counts[focus] ?? 0;
    const variety = insight && active.career?.choice === 'board' ? 3 * Object.values(counts).filter(Boolean).length + longest : 0;
    const machine = battle.actors.player.machine;
    const device = machine && rowMatches(match, machine.row) ? 3 : 0;
    return variety + device + focusWeight * favored + Math.max(0, sword * 2 - Math.min(target.shield, sword)) +
      shield * (atRisk ? 5 : active.hp <= active.maxHp / 2 ? 3 : active.shield >= 6 ? 0.5 : 2) +
      Math.min(missing, heart) * (atRisk ? 4 : 2) + bolt * (active.rank && active.bolts < 6 ? 2 : 0.5) +
      (longest >= 4 ? 1 + Math.floor(insight / 3) : 0);
  };
  return validMoves(battle.grid.board).sort((a, b) => value(b) - value(a))[0] ?? null;
}

export function enemySkillChoice(battle) {
  const enemy = battle.actors.enemy;
  const options = skillOptions(battle, 'enemy');
  const thunderclap = options.find((skill) => skill.id === 'enemy-thunderclap' && skill.ready);
  if (thunderclap) return thunderclap;
  const statusWard = options.find((skill) => skill.id === 'enemy-status-ward' && skill.ready);
  if (statusWard) return statusWard;
  if (enemy.siegeChargeRound === battle.round) return options.find((skill) => skill.id === 'enemy-siege' && skill.ready);
  if (enemy.quakeReady) return options.find((skill) => skill.id === 'enemy-quake' && skill.ready);
  const incoming = battle.pending.player.reduce((sum, hit) => sum + hit.amount, 0) > enemy.shield;
  const defense = incoming && options.find((skill) => skill.ready && skill.defense);
  const charge = options.find((skill) => skill.id === 'enemy-forge-charge' && skill.ready);
  const primary = options[0];
  const affordable = primary && enemy.bolts >= primary.cost;
  return defense || charge || (affordable && options.find((entry) => entry.ready));
}

export function enemyPuzzle(battle) {
  if (battle.current !== 'enemy' || battle.outcome !== 'active') return battle;
  const skill = enemySkillChoice(battle);
  if (skill) return castPuzzle(battle, skill.id);
  if (battle.phase === 'push') {
    const move = chooseMove(battle);
    return move ? pushPuzzle(battle, move) : advancePuzzle(battle);
  }
  return advancePuzzle(battle);
}
