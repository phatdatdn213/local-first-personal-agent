import { newGrid, resolveShift, roll, validMoves } from './board.js';
import { ownsSkill, puzzleSkillEffect, skillOptions } from './puzzle-skills.js';

export { skillOptions };

export const pushSeconds = 30;
export const skillSeconds = 10;

const other = (id) => id === 'player' ? 'enemy' : 'player';
const label = (id) => id === 'player' ? 'Bạn' : 'Đối thủ';
const bonus = (stat, base) => Math.floor(Math.max(0, stat - base) / 3);
export const puzzleMaxHp = (vit) => 16 + vit;

function actor(id, maxHp, stats, classId, rank) {
  return {
    id, hp: maxHp, maxHp, stats, classId, rank, shield: 0, bolts: 0, ward: 0, dodge: 0,
    pressure: 0, riposte: 0, openings: 0, rhythm: 0, spent: [], queuedHeal: 0,
    baited: false, baitReady: false, guarded: false, dodged: false,
    momentum: false, skipPush: false, lastAffinity: null,
  };
}

export function startPuzzle(setup, seed = Math.floor(Math.random() * 2 ** 32)) {
  const grid = newGrid(seed);
  const stage = setup.stage ?? 0;
  const enemyStats = { str: 3 + stage, dex: 2 + stage, vit: 2 + stage, int: 3 + stage, spi: 1, cha: 1 };
  const enemyRank = setup.practice || stage === 0 ? 0 : 1;
  const actors = {
    player: actor('player', Math.max(setup.maxHp, puzzleMaxHp(setup.attributes.vit)), setup.attributes, setup.classId, setup.rank),
    enemy: actor('enemy', setup.enemyMax + (stage === 2 ? 4 : 0), enemyStats, null, enemyRank),
  };
  const rng = { seed: grid.seed };
  const speed = actors.player.stats.dex - actors.enemy.stats.dex;
  const first = (speed === 0 ? roll(rng, 2) === 0 : speed > 0) ? 'player' : 'enemy';
  return {
    ...setup, actors, grid: { ...grid, seed: rng.seed },
    first, current: first, round: 1, phase: 'push', cast: false,
    pending: { player: [], enemy: [] }, resolution: '',
    hint: null, fx: null, message: `${label(first)} đi trước.`,
  };
}

function copy(battle) {
  return {
    ...battle, actors: Object.fromEntries(Object.entries(battle.actors)
      .map(([id, value]) => [id, { ...value, spent: [...value.spent] }])),
    pending: { player: [...battle.pending.player], enemy: [...battle.pending.enemy] },
    fx: null,
  };
}

function heal(target, amount) {
  const hp = Math.min(target.maxHp - target.hp, amount);
  target.hp += hp;
  return hp;
}

function hurt(target, amount, notes) {
  if (amount <= 0) return 0;
  if (target.ward) {
    target.ward -= 1;
    notes.push(`${label(target.id)} chặn đòn`);
    return 0;
  }
  if (target.dodge) {
    target.dodge -= 1;
    target.dodged = true;
    notes.push(`${label(target.id)} né đòn`);
    return 0;
  }
  const absorbed = Math.min(target.shield, amount);
  target.shield -= absorbed;
  const lost = Math.min(target.hp, amount - absorbed);
  target.hp -= lost;
  if (absorbed) notes.push(`${absorbed} giáp hấp thụ`);
  if (lost) notes.push(`${label(target.id)} mất ${lost} HP`);
  if (target.hp === 0) {
    const life = ['stand', 'revive'].find((id) => ownsSkill(target, id) && !target.spent.includes(id));
    if (life) {
      target.spent.push(life);
      target.hp = life === 'stand' ? 1 : Math.ceil(target.maxHp / 2);
      notes.push(life === 'stand' ? 'Bất khuất' : 'Hồi sinh');
    }
  }
  if (target.hp && absorbed && !target.shield && ownsSkill(target, 'talisman')) {
    const restored = heal(target, 2 + Math.floor(target.stats.spi / 2));
    if (restored) notes.push(`Hộ phù hồi ${restored} HP`);
  }
  return absorbed;
}

function settle(battle) {
  if (!battle.actors.enemy.hp && !battle.actors.player.hp) battle.outcome = 'draw';
  else if (!battle.actors.enemy.hp) battle.outcome = 'won';
  else if (!battle.actors.player.hp) battle.outcome = 'lost';
  return battle.outcome !== 'active';
}

function swordWave(active, target, damage, notes, replies) {
  if (active.pressure) {
    damage = Math.max(0, damage - active.pressure);
    active.pressure = 0;
    notes.push('Áp lực giảm đòn Kiếm');
  }
  if (active.baited) {
    active.baited = false;
    target.baitReady = true;
  }
  if (target.riposte && target.dodge && !target.ward && damage > 0) {
    const amount = target.riposte;
    target.riposte = 0;
    hurt(target, damage, notes);
    notes.push(`Lách bước phản kích ${amount}`);
    replies.push({ target: active.id, amount });
    return;
  }
  const absorbed = hurt(target, damage, notes);
  if (!target.hp || damage < 8 || !absorbed) return;
  if (ownsSkill(target, 'mark') && target.guarded) {
    target.openings += 1;
    target.guarded = false;
    notes.push('Đánh dấu một Sơ hở');
  }
  if (ownsSkill(target, 'pulse')) target.queuedHeal = 2;
  if (ownsSkill(target, 'rebound')) {
    notes.push('Phản chấn');
    replies.push({ target: active.id, amount: 1 + Math.floor(target.stats.str / 2) });
  }
}

function resolveRound(battle) {
  const notes = [];
  const replies = [];
  for (const id of ['player', 'enemy']) {
    const active = battle.actors[id];
    const target = battle.actors[other(id)];
    // Prepared attacks still land even if their attacker falls this round.
    for (const { amount, type } of battle.pending[id]) {
      if (!target.hp) break;
      if (type === 'sword') swordWave(active, target, amount, notes, replies);
      else hurt(target, amount, notes);
    }
  }
  for (const { target, amount } of replies) {
    if (battle.actors[target].hp) hurt(battle.actors[target], amount, notes);
  }
  battle.pending = { player: [], enemy: [] };
  battle.resolution = `Cuối vòng ${battle.round} · ${notes.join(' · ') || 'Không có sát thương lên HP.'}`;
  return settle(battle);
}

export function pushPuzzle(battle, move) {
  if (battle.outcome !== 'active' || battle.phase !== 'push') return battle;
  const result = resolveShift(battle.grid, move);
  if (!result) return battle;
  const state = copy(battle);
  const active = state.actors[state.current];
  const target = state.actors[other(state.current)];
  const notes = [];
  const history = [];
  let swordUsed = false;
  let healUsed = false;
  for (const [index, wave] of result.waves.entries()) {
    const { sword, shield, heart, bolt } = wave.counts;
    if (shield) {
      active.shield += shield;
      active.guarded = true;
      notes.push(`+${shield} giáp`);
      if (active.dodged && ownsSkill(active, 'breath')) {
        active.momentum = true;
        const restored = heal(active, 1 + Math.floor(active.stats.vit / 2));
        if (restored) notes.push(`Lấy lại hơi +${restored} HP`);
      }
    }
    if (heart) {
      const restored = heal(active, heart + (healUsed ? 0 : bonus(active.stats.spi, 1)));
      healUsed = true;
      if (restored) notes.push(`+${restored} HP`);
    }
    if (bolt) {
      active.bolts += bolt;
      notes.push(`+${bolt} Sấm`);
    }
    if (wave.longest >= 4) {
      target.pressure = Math.max(target.pressure, Math.min(3, 1 + bonus(active.stats.cha, 1)));
      notes.push(`Áp lực ${target.pressure}`);
    }
    if (sword) {
      let damage = sword * 2 + (index === 0 ? 0 : 2);
      if (!swordUsed) {
        damage += bonus(active.stats.str, 3);
        if (active.dodged && ownsSkill(active, 'exploit')) damage += 2 + Math.floor(active.stats.str / 2);
        if (active.baitReady && ownsSkill(active, 'read')) {
          damage += 1 + Math.floor(active.stats.int / 2);
          active.baitReady = false;
          active.openings += 1;
        }
      }
      swordUsed = true;
      notes.push(`${damage} sát thương Kiếm chờ tính`);
      state.pending[state.current].push({ type: 'sword', amount: damage });
    }
    history.push(wave);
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
  state.message = `${label(state.current)} · ${history.length} đợt ghép${notes.length ? ` · ${notes.join(' · ')}` : ''}${result.reshuffled ? ' · Xáo lại bàn' : ''}.`;
  return state;
}

export function castPuzzle(battle, id) {
  const skill = skillOptions(battle, battle.current).find((entry) => entry.id === id && entry.ready);
  if (!skill) return battle;
  const state = copy(battle);
  const active = state.actors[state.current];
  const target = state.actors[other(state.current)];
  const effect = puzzleSkillEffect(id, active);
  const notes = [`${label(state.current)} dùng ${skill.name}`];
  state.cast = true;
  active.bolts -= skill.cost;
  if (skill.once) active.spent.push(id);
  if (effect.cleanse) active.pressure = 0;
  active.shield += effect.shield ?? 0;
  active.ward = Math.max(active.ward, effect.ward ?? 0);
  active.dodge = Math.max(active.dodge, effect.dodge ?? 0);
  active.riposte = effect.riposte ?? active.riposte;
  active.rhythm += effect.rhythm ?? 0;
  active.openings += effect.openings ?? 0;
  target.pressure = Math.max(target.pressure, effect.pressure ?? 0);
  target.baited ||= Boolean(effect.bait);
  target.skipPush ||= Boolean(effect.skipPush);
  if (effect.spendBait) active.baitReady = false;
  if (effect.spendMomentum) active.momentum = false;
  if (effect.heal) {
    const restored = heal(active, effect.heal);
    if (restored) notes.push(`+${restored} HP`);
    if (effect.overflow) active.shield += effect.heal - restored;
  }
  if (effect.damage) {
    state.pending[state.current].push({ type: 'skill', amount: effect.damage });
    notes.push(`${effect.damage} sát thương chờ tính`);
  }
  if (effect.hint) state.hint = chooseMove(state, active.stats.int);
  state.message = notes.join(' · ') + '.';
  return state;
}

export function advancePuzzle(battle) {
  if (battle.outcome !== 'active') return battle;
  const state = copy(battle);
  if (state.phase === 'push') {
    state.phase = 'skill';
    state.message = `${label(state.current)} đã hết thời gian đẩy ô.`;
    return state;
  }
  state.current = other(state.current);
  if (state.current === state.first) {
    if (resolveRound(state)) {
      state.message = state.resolution;
      return state;
    }
    state.round += 1;
  }
  const active = state.actors[state.current];
  state.phase = active.skipPush ? 'skill' : 'push';
  state.cast = false;
  state.hint = null;
  state.message = active.skipPush ? `${label(state.current)} bị Đảo thế, bỏ nước đẩy.` : `Đến lượt ${label(state.current).toLowerCase()}.`;
  active.skipPush = false;
  active.guarded = false;
  if (active.queuedHeal) {
    const restored = heal(active, active.queuedHeal);
    active.queuedHeal = 0;
    if (restored) state.message += ` Giữ mạch hồi ${restored} HP.`;
  }
  return state;
}

export function chooseMove(battle, insight = 0) {
  const active = battle.actors[battle.current];
  const target = battle.actors[other(battle.current)];
  const missing = active.maxHp - active.hp;
  const pending = battle.pending[target.id].reduce((sum, hit) => sum + hit.amount, 0);
  const atRisk = pending >= active.hp + active.shield;
  const value = ({ counts: { sword, shield, heart, bolt }, longest }) =>
    Math.max(0, sword * 2 - Math.min(target.shield, sword)) +
    shield * (atRisk ? 4 : active.hp <= active.maxHp / 2 ? 2 : active.shield >= 5 ? 0.5 : 1) +
    Math.min(missing, heart) * (atRisk ? 4 : 2) + bolt * (active.rank && active.bolts < 6 ? 2 : 0.5) +
    (longest >= 4 ? 1 + Math.floor(insight / 3) : 0);
  return validMoves(battle.grid.board).sort((a, b) => value(b) - value(a))[0] ?? null;
}

export function enemyPuzzle(battle) {
  if (battle.current !== 'enemy' || battle.outcome !== 'active') return battle;
  const skill = skillOptions(battle, 'enemy').find(({ ready }) => ready);
  if (skill) return castPuzzle(battle, skill.id);
  if (battle.phase === 'push') {
    const move = chooseMove(battle);
    return move ? pushPuzzle(battle, move) : advancePuzzle(battle);
  }
  return advancePuzzle(battle);
}
