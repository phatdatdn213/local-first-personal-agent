import { classes } from './skills.js';
import { careerSkills, petSkillForCareer, statBonus } from './career.js';

export const ailmentNames = { poison: 'Độc', bleed: 'Xuất huyết', silence: 'Câm lặng', stun: 'Choáng' };
export const stunChance = 2;
export const bossStunChances = { chargedSiege: 12, quake: 8, thunderclap: 15 };
export const quakeAbsorption = 8;
export const poisonStackLimit = 2;
export const bossWardRound = 3;

const definitions = {
  shield: [3, 'Tạo giáp theo VIT.'],
  rebound: [0, 'Phản đòn theo STR khi giáp đỡ một đợt Kiếm từ 8 sát thương.'],
  stand: [0, 'Một lần mỗi trận, trụ lại ở 1 HP sau đòn chí tử.'],
  fortress: [5, 'Chặn đợt sát thương kế tiếp.'],
  twin: [3, 'Tấn công theo STR và DEX.'],
  sidestep: [3, 'Né đợt sát thương kế tiếp rồi phản kích theo DEX.'],
  exploit: [0, 'Ghép Kiếm ở lượt đầu sau khi né sẽ gây thêm sát thương theo STR.'],
  'blade-dance': [6, 'Gây sát thương theo STR và DEX, đồng thời chuẩn bị né một đợt.'],
  analyze: [2, 'Gợi ý một nước ghép trên bàn hiện tại theo INT.'],
  mark: [0, 'Dựng giáp từ ô Khiên rồi đỡ đợt Kiếm từ 8 sát thương để ghi một Sơ hở.'],
  delay: [4, 'Đặt Áp lực theo INT để giảm đợt sát thương Kiếm kế tiếp.'],
  checkmate: [6, 'Dùng hai Sơ hở để gây sát thương theo INT và DEX.'],
  seal: [3, 'Tạo giáp theo SPI và INT.'],
  cleanse: [1, 'Gỡ Áp lực, Độc, Xuất huyết và Câm lặng đang đặt lên bạn.'],
  talisman: [0, 'Hồi HP theo SPI khi giáp vỡ.'],
  barrier: [8, 'Chặn hai đợt sát thương tiếp theo.'],
  mend: [3, 'Hồi HP theo SPI.'],
  overflow: [4, 'Hồi HP rồi chuyển phần hồi dư thành giáp.'],
  pulse: [0, 'Đỡ đợt Kiếm từ 8 sát thương bằng giáp để hồi HP đầu lượt sau.'],
  revive: [0, 'Một lần mỗi trận, hồi nửa HP sau đòn chí tử.'],
  soothe: [2, 'Hồi HP theo SPI và tạo Nhịp theo CHA.'],
  harmony: [0, 'Luân phiên lượt ghép Kiếm và Khiên để tích Nhịp.'],
  chorus: [3, 'Tốn thêm một Nhịp để hồi HP và đặt Áp lực.'],
  dawn: [6, 'Tiêu toàn bộ Nhịp. Tối đa 4 Nhịp được tính thêm vào lượng hồi và Giáp.'],
  bait: [2, 'Đánh dấu đối thủ. Đòn Kiếm kế tiếp của họ bị giảm theo CHA.'],
  read: [0, 'Ghép Kiếm khi dấu Khiêu khích đã kích hoạt để đánh thêm theo INT và ghi một Sơ hở.'],
  feint: [3, 'Dùng dấu Khiêu khích đã kích hoạt để tạo giáp và ghi một Sơ hở.'],
  outplay: [6, 'Dùng hai Sơ hở để buộc đối thủ bỏ nước đẩy tiếp theo.'],
  lightstep: [3, 'Né đợt sát thương kế tiếp.'],
  breath: [0, 'Ghép Khiên ở lượt đầu sau khi né để hồi HP theo VIT.'],
  momentum: [3, 'Sau khi đã né rồi ghép Khiên, gây sát thương theo DEX và VIT.'],
  'long-road': [7, 'Khi còn tối đa nửa HP, hồi phục và né hai đợt sát thương.'],
};

const conditions = {
  analyze: (_actor, battle) => battle.phase === 'push',
  cleanse: (actor) => actor.pressure > 0 || actor.poison.length > 0 || actor.bleed || actor.silenced,
  checkmate: (actor) => actor.openings >= 2,
  chorus: (actor) => actor.rhythm >= 1,
  dawn: (actor) => actor.rhythm >= 1,
  feint: (actor) => actor.baitReady,
  outplay: (actor) => actor.openings >= 2,
  momentum: (actor) => actor.momentum,
  'long-road': (actor) => actor.hp * 2 <= actor.maxHp,
  'enemy-bulwark': (actor) => actor.shield < 3,
  'enemy-gale': (actor) => actor.dodge === 0,
  'enemy-regrow': (actor) => actor.maxHp - actor.hp >= 3 + actor.stats.vit,
  'enemy-hex': (_actor, battle) => battle.actors.player.pressure < 2,
  'enemy-shell': (actor) => actor.ward === 0,
  'enemy-drain': (_actor, battle) => battle.actors.player.bolts >= 2,
  'enemy-siphon': (actor) => actor.hp < actor.maxHp,
  'enemy-riposte': (actor) => actor.dodge === 0,
  'enemy-execute': (_actor, battle) => battle.actors.player.hp * 2 <= battle.actors.player.maxHp,
  'enemy-tide': (actor) => actor.maxHp - actor.hp >= actor.stats.vit && actor.shield < 3,
  'enemy-poison': (_actor, battle) => battle.actors.player.poison.length < poisonStackLimit ||
    battle.actors.player.poison.some(({ rounds }) => rounds === 1),
  'enemy-bleed': (_actor, battle) => (battle.actors.player.bleed?.rounds ?? 0) < 2,
  'enemy-silence': (_actor, battle) => battle.actors.player.silenceUntil < battle.round,
  'enemy-forge-charge': (actor, battle) => actor.bolts >= 5 && actor.siegeChargeRound < battle.round,
  'enemy-quake': (actor) => actor.quakeReady,
  'enemy-thunderclap': (actor, battle) => actor.thunderCastRound > 0 && actor.thunderCastRound <= battle.round,
  'enemy-status-ward': (_actor, battle) => battle.round >= bossWardRound,
};

const enemySkills = {
  'enemy-poison': {
    name: 'Nọc Ăn Mòn', cost: 3,
    effect: ({ int }) => ({ ailment: { type: 'poison', amount: int >= 12 ? 3 : 2 } }),
    description: ({ ailment }) => `Đặt một lớp Độc ${ailment.amount} HP mỗi cuối vòng trong 2 vòng. Tối đa ${poisonStackLimit} lớp với thời lượng riêng.`,
  },
  'enemy-bleed': {
    name: 'Vết Cắt Sâu', cost: 4,
    effect: ({ str }) => ({ ailment: { type: 'bleed', amount: str >= 12 ? 4 : 3 } }),
    description: ({ ailment }) => `Gây Xuất huyết ${ailment.amount} HP mỗi cuối vòng trong 2 vòng, bắt đầu từ vòng sau.`,
  },
  'enemy-silence': {
    name: 'Ấn Câm Lặng', cost: 4,
    effect: () => ({ ailment: { type: 'silence' } }),
    description: () => 'Khóa kỹ năng chủ động của mục tiêu ở vòng kế. Mục tiêu vẫn đẩy ô và dùng được kỹ năng giải hiệu ứng.',
  },
  'enemy-status-ward': {
    name: 'Hộ Ấn', cost: 3, once: true, effect: () => ({ statusWard: true }),
    description: () => `Một lần mỗi trận, từ vòng ${bossWardRound}. Chặn một hiệu ứng mới trong vòng dùng chiêu.`,
  },
  'enemy-bolt': {
    name: 'Phóng sấm', cost: 3, effect: ({ int }) => ({ damage: 2 + Math.floor(int / 2) }),
    description: ({ damage }) => `Gây ${damage} sát thương phép cuối vòng.`,
  },
  'enemy-bulwark': {
    name: 'Giáp đá', cost: 3, defense: true, effect: ({ vit }) => ({ shield: 2 + vit }),
    description: ({ shield }) => `Tạo ngay ${shield} giáp khi còn dưới 3 giáp.`,
  },
  'enemy-gale': {
    name: 'Lướt gió', cost: 3, defense: true, effect: () => ({ dodge: 1 }),
    description: () => 'Né một đợt sát thương kế tiếp khi chưa có Né.',
  },
  'enemy-regrow': {
    name: 'Tái Sinh Rễ', cost: 4, defense: true, effect: ({ vit }) => ({ heal: 3 + vit }),
    description: ({ heal }) => `Hồi ngay ${heal} HP khi đã mất ít nhất từng ấy HP.`,
  },
  'enemy-hex': {
    name: 'Lời Nguyền Tơ', cost: 3, defense: true, effect: ({ int }) => ({ pressure: 3 + Math.floor(int / 4) }),
    description: ({ pressure }) => `Giảm ${pressure} sát thương của đợt Kiếm tiếp theo khi bạn có dưới 2 Áp lực.`,
  },
  'enemy-shell': {
    name: 'Khép Vỏ', cost: 4, defense: true, effect: () => ({ ward: 1 }),
    description: () => 'Chặn toàn bộ một đợt sát thương khi chưa có Chặn.',
  },
  'enemy-siege': {
    name: 'Nện Lò', cost: 5, effect: ({ str }, actor, battle) => ({
      damage: 5 + Math.floor(str / 2),
      stunOnHit: actor?.siegeChargeRound === (battle?.round ?? -1) ? bossStunChances.chargedSiege : stunChance,
    }),
    description: ({ damage }) => `Gây ${damage} sát thương kỹ năng cuối vòng. Nếu đánh trúng, có ${stunChance}% gây Choáng, khiến mục tiêu mất cả lượt kế.`,
  },
  'enemy-forge-charge': {
    name: 'Nạp Lò', cost: 3, effect: () => ({ chargeSiege: true }),
    description: () => `Chuẩn bị khi đang giữ ít nhất 5 Sấm. Nện Lò ở vòng sau có ${bossStunChances.chargedSiege}% gây Choáng. Tích lực hết hạn vào cuối vòng đó.`,
  },
  'enemy-quake': {
    name: 'Chấn Địa', cost: 5, effect: ({ str }) => ({ damage: 5 + Math.floor(str / 3), stunOnHit: bossStunChances.quake }),
    description: ({ damage }) => `Sau vòng Giáp hấp thụ ít nhất ${quakeAbsorption} sát thương, gây ${damage} sát thương và có ${bossStunChances.quake}% gây Choáng nếu đánh trúng.`,
  },
  'enemy-thunderclap': {
    name: 'Lôi Kích', cost: 0, once: true, effect: ({ int }) => ({ damage: 6 + Math.floor(int / 3), stunOnHit: bossStunChances.thunderclap }),
    description: ({ damage }) => `Một lần mỗi trận. Khi còn tối đa nửa HP, báo trước một vòng, sau đó gây ${damage} sát thương và có ${bossStunChances.thunderclap}% gây Choáng nếu đánh trúng.`,
  },
  'enemy-flurry': {
    name: 'Song Trảm', cost: 4,
    effect: ({ str }) => ({ swordWaves: [3 + Math.floor(str / 6), 3 + Math.floor(str / 6)] }),
    description: ({ swordWaves: [first, second] }) => `Đánh hai đợt Kiếm, ${first} và ${second} sát thương cuối vòng. Mỗi đợt bốc Né riêng.`,
  },
  'enemy-drain': {
    name: 'Sương Rút Sấm', cost: 3, effect: () => ({ drain: 2 }),
    description: ({ drain }) => `Rút ngay ${drain} Sấm khi bạn đang có ít nhất ${drain} Sấm.`,
  },
  'enemy-siphon': {
    name: 'Hút Sinh Lực', cost: 4, effect: ({ int }) => ({ damage: 2 + Math.floor(int / 3), heal: 2 }),
    description: ({ damage, heal }) => `Khi boss đã mất HP, hồi ngay ${heal} HP và xếp ${damage} sát thương cuối vòng.`,
  },
  'enemy-riposte': {
    name: 'Kính Phản Đòn', cost: 4, defense: true, effect: ({ dex }) => ({ dodge: 1, riposte: 2 + Math.floor(dex / 2) }),
    description: ({ riposte }) => `Khi chưa có Né, chuẩn bị né một đợt. Nếu né Kiếm, phản kích ${riposte} sát thương.`,
  },
  'enemy-execute': {
    name: 'Cú Kết Liễu', cost: 4, effect: ({ str }) => ({ damage: 6 + Math.floor(str / 2) }),
    description: ({ damage }) => `Khi bạn còn tối đa nửa HP, xếp ${damage} sát thương cuối vòng.`,
  },
  'enemy-tide': {
    name: 'Triều Bồi Giáp', cost: 4, defense: true, effect: ({ vit }) => ({ heal: vit, shield: 1 + vit }),
    description: ({ heal, shield }) => `Hồi ${heal} HP và tạo ngay ${shield} giáp khi boss đã mất ít nhất ${heal} HP và còn dưới 3 giáp.`,
  },
};

export function enemySkillPreview(ids, stats) {
  return ids.map((id) => {
    const { name, cost, description, effect, defense = false, once = false } = enemySkills[id];
    return { id, name, cost, defense, description: description(effect(stats)), passive: false, once };
  });
}

const copyableEnemySkills = [
  'enemy-bolt', 'enemy-bulwark', 'enemy-poison', 'enemy-bleed', 'enemy-gale',
  'enemy-regrow', 'enemy-flurry', 'enemy-tide', 'enemy-siege', 'enemy-execute',
];

export function mimicSkillOptions(opponent, attributes) {
  const available = new Set([...(opponent?.skills ?? []), ...(opponent?.attackPhase?.skills ?? [])]);
  return enemySkillPreview([...available].filter((id) => copyableEnemySkills.includes(id)), attributes);
}

function decorate(entry, index) {
  const [cost, description] = definitions[entry.id];
  return { id: entry.id, name: entry.name, description, cost, passive: cost === 0, once: index === 3 || entry.id === 'stand' };
}

export function puzzlePath(entry) {
  return entry.skills.map(decorate);
}

export function knownSkills(actor) {
  if (actor.id === 'enemy') return enemySkillPreview(actor.skillIds, actor.stats);
  const entry = classes.find(({ id }) => id === actor.classId);
  const skills = actor.career ? careerSkills(actor.career).map((entry) => ({
    ...entry, passive: !entry.cost && !entry.gold, once: entry.id === 'revive',
  })) : entry ? puzzlePath(entry).slice(0, actor.rank) : [];
  if (!actor.petSkill) return skills;
  return [...skills, petSkillForCareer(actor.petSkill, actor.career)];
}

export function ownsSkill(actor, id) {
  return knownSkills(actor).some((skill) => skill.id === id);
}

export function skillOptions(battle, id) {
  const actor = battle.actors[id];
  return knownSkills(actor).map((skill) => {
    const spent = actor.spent.includes(skill.id) || (actor.mimicSpent === true && ['career-mimic', 'career-greater-echo'].includes(skill.id));
    const allowed = (skill.condition ?? conditions[skill.id])?.(actor, battle) ?? true;
    const cleanses = skill.id === 'cleanse' || (skill.id === 'career-seal' && actor.career?.choice === 'cleanse');
    return {
      ...skill, spent,
      ready: battle.outcome === 'active' && battle.current === id &&
        !battle.cast && !skill.passive && !spent && !actor.stunned && (!actor.silenced || cleanses) && actor.bolts >= skill.cost &&
        (actor.merchantGold ?? 0) >= (skill.gold ?? 0) && allowed,
    };
  });
}

export function puzzleSkillEffect(id, actor, battle) {
  if (Object.hasOwn(enemySkills, id)) return enemySkills[id].effect(actor.stats, actor, battle);
  if (id === actor.petSkill?.id) return actor.petSkill.effect();
  if (id === 'career-mimic' || id === 'career-greater-echo') {
    const copied = enemySkills[actor.career.mimic.id].effect(actor.stats);
    return { ...copied, spendMimic: true,
      followUp: id === 'career-greater-echo' ? 4 + statBonus('int', actor.stats.int) : 0,
      pressure: actor.career.choice === 'mimic-resonance' ? Math.min(10, 2 + statBonus('cha', actor.stats.cha)) : copied.pressure };
  }
  if (actor.career) return knownSkills(actor).find((entry) => entry.id === id).effect(actor, battle);
  const { str, dex, vit, int, spi, cha } = actor.stats;
  switch (id) {
    case 'shield': return { shield: 5 + statBonus('vit', vit) };
    case 'fortress': return { ward: 1 };
    case 'twin': return { damage: 4 + statBonus('str', str) + statBonus('dex', dex) };
    case 'sidestep': return { dodge: 1, riposte: 2 + statBonus('dex', dex) };
    case 'blade-dance': return { dodge: 1, damage: 5 + statBonus('str', str) + statBonus('dex', dex) };
    case 'analyze': return { hint: true };
    case 'delay': return { pressure: Math.min(10, 3 + statBonus('int', int)) };
    case 'checkmate': return { damage: 9 + 2 * statBonus('int', int) + statBonus('dex', dex), openings: -2 };
    case 'seal': return { shield: 4 + statBonus('spi', spi) + statBonus('int', int) };
    case 'cleanse': return { cleanse: true };
    case 'barrier': return { ward: 2 };
    case 'mend': return { heal: 4 + statBonus('spi', spi) };
    case 'overflow': return { heal: 6 + statBonus('spi', spi), overflow: true };
    case 'soothe': return { heal: 3 + statBonus('spi', spi), rhythm: 1 + Math.min(2, statBonus('cha', cha)) };
    case 'chorus': return { heal: 4 + statBonus('spi', spi), rhythm: -1, pressure: 3 };
    case 'dawn': return { heal: 5 + statBonus('spi', spi) + Math.min(4, actor.rhythm), shield: 3 + statBonus('cha', cha) + Math.min(4, actor.rhythm), rhythm: -actor.rhythm };
    case 'bait': return { pressure: Math.min(10, 3 + statBonus('cha', cha)), bait: true };
    case 'feint': return { shield: 4 + statBonus('cha', cha), openings: 1, spendBait: true };
    case 'outplay': return { skipPush: true, openings: -2 };
    case 'lightstep': return { dodge: 1 };
    case 'momentum': return { damage: 6 + statBonus('dex', dex) + statBonus('vit', vit), spendMomentum: true };
    case 'long-road': return { dodge: 2, heal: 5 + statBonus('vit', vit) };
  }
}
