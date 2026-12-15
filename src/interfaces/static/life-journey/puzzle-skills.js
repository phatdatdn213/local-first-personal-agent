import { classes } from './skills.js';

const definitions = {
  shield: [3, 'Tạo giáp theo VIT.'],
  rebound: [0, 'Phản đòn theo STR khi giáp đỡ một đợt Kiếm từ 8 sát thương.'],
  stand: [0, 'Một lần mỗi trận, trụ lại ở 1 HP sau đòn chí tử.'],
  fortress: [6, 'Chặn đợt sát thương kế tiếp.'],
  twin: [3, 'Tấn công theo STR và DEX.'],
  sidestep: [3, 'Né đợt sát thương kế tiếp rồi phản kích theo DEX.'],
  exploit: [0, 'Ghép Kiếm ở lượt đầu sau khi né sẽ gây thêm sát thương theo STR.'],
  'blade-dance': [6, 'Gây sát thương theo STR và DEX, đồng thời chuẩn bị né một đợt.'],
  analyze: [3, 'Gợi ý một nước ghép trên bàn hiện tại theo INT.'],
  mark: [0, 'Dựng giáp từ ô Khiên rồi đỡ đợt Kiếm từ 8 sát thương để ghi một Sơ hở.'],
  delay: [4, 'Đặt Áp lực theo INT để giảm đợt sát thương Kiếm kế tiếp.'],
  checkmate: [6, 'Dùng hai Sơ hở để gây sát thương theo INT và DEX.'],
  seal: [3, 'Tạo giáp theo SPI và INT.'],
  cleanse: [3, 'Gỡ Áp lực đang đặt lên bạn.'],
  talisman: [0, 'Hồi HP theo SPI khi giáp vỡ.'],
  barrier: [6, 'Chặn hai đợt sát thương tiếp theo.'],
  mend: [3, 'Hồi HP theo SPI và HP tối đa.'],
  overflow: [4, 'Hồi HP rồi chuyển phần hồi dư thành giáp.'],
  pulse: [0, 'Đỡ đợt Kiếm từ 8 sát thương bằng giáp để hồi HP đầu lượt sau.'],
  revive: [0, 'Một lần mỗi trận, hồi nửa HP sau đòn chí tử.'],
  soothe: [3, 'Hồi HP theo SPI và tạo Nhịp theo CHA.'],
  harmony: [0, 'Luân phiên lượt ghép Kiếm và Khiên để tích Nhịp.'],
  chorus: [4, 'Tốn thêm một Nhịp để hồi HP và đặt Áp lực.'],
  dawn: [6, 'Tiêu toàn bộ Nhịp để hồi HP và tạo giáp.'],
  bait: [3, 'Đánh dấu đối thủ. Đòn Kiếm kế tiếp của họ bị giảm theo CHA.'],
  read: [0, 'Ghép Kiếm khi dấu Khiêu khích đã kích hoạt để đánh thêm theo INT và ghi một Sơ hở.'],
  feint: [4, 'Dùng dấu Khiêu khích đã kích hoạt để tạo giáp và ghi một Sơ hở.'],
  outplay: [6, 'Dùng hai Sơ hở để buộc đối thủ bỏ nước đẩy tiếp theo.'],
  lightstep: [3, 'Né đợt sát thương kế tiếp.'],
  breath: [0, 'Ghép Khiên ở lượt đầu sau khi né để hồi HP theo VIT.'],
  momentum: [4, 'Sau khi đã né rồi ghép Khiên, gây sát thương theo DEX và VIT.'],
  'long-road': [6, 'Khi còn tối đa nửa HP, hồi phục và né hai đợt sát thương.'],
  'enemy-bolt': [3, 'Gây sát thương phép theo INT.'],
};

const conditions = {
  analyze: (_actor, battle) => battle.phase === 'push',
  cleanse: (actor) => actor.pressure > 0,
  checkmate: (actor) => actor.openings >= 2,
  chorus: (actor) => actor.rhythm >= 1,
  dawn: (actor) => actor.rhythm >= 1,
  feint: (actor) => actor.baitReady,
  outplay: (actor) => actor.openings >= 2,
  momentum: (actor) => actor.momentum,
  'long-road': (actor) => actor.hp * 2 <= actor.maxHp,
};

function decorate(entry, index) {
  const [cost, description] = definitions[entry.id];
  return { id: entry.id, name: entry.name, description, cost, passive: cost === 0, once: index === 3 || entry.id === 'stand' };
}

export function puzzlePath(entry) {
  return entry.skills.map(decorate);
}

export function knownSkills(actor) {
  if (actor.id === 'enemy' && actor.rank) return [decorate({ id: 'enemy-bolt', name: 'Phóng sấm' })];
  const entry = classes.find(({ id }) => id === actor.classId);
  return entry ? puzzlePath(entry).slice(0, actor.rank) : [];
}

export function ownsSkill(actor, id) {
  return knownSkills(actor).some((skill) => skill.id === id);
}

export function skillOptions(battle, id) {
  const actor = battle.actors[id];
  return knownSkills(actor).map((skill) => {
    const spent = actor.spent.includes(skill.id);
    const allowed = conditions[skill.id]?.(actor, battle) ?? true;
    return {
      ...skill, spent,
      ready: battle.outcome === 'active' && battle.current === id &&
        !battle.cast && !skill.passive && !spent && actor.bolts >= skill.cost && allowed,
    };
  });
}

export function puzzleSkillEffect(id, actor) {
  const { str, dex, vit, int, spi, cha } = actor.stats;
  switch (id) {
    case 'shield': return { shield: 2 + vit };
    case 'fortress': return { ward: 1 };
    case 'twin': return { damage: 3 + Math.floor((str + dex) / 2) };
    case 'sidestep': return { dodge: 1, riposte: 1 + Math.floor(dex / 2) };
    case 'blade-dance': return { dodge: 1, damage: 4 + Math.floor((str + dex) / 2) };
    case 'analyze': return { hint: true };
    case 'delay': return { pressure: 2 + Math.floor(int / 3) };
    case 'checkmate': return { damage: 4 + int + Math.floor(dex / 2), openings: -2 };
    case 'seal': return { shield: 2 + spi + Math.floor(int / 2) };
    case 'cleanse': return { cleanse: true };
    case 'barrier': return { ward: 2 };
    case 'mend': return { heal: Math.ceil(actor.maxHp / 4) + spi };
    case 'overflow': return { heal: Math.ceil(actor.maxHp / 3) + spi, overflow: true };
    case 'soothe': return { heal: 1 + spi, rhythm: 1 + Math.floor(cha / 2) };
    case 'chorus': return { heal: 2 + spi, rhythm: -1, pressure: 3 };
    case 'dawn': return { heal: 2 + spi + actor.rhythm, shield: cha + actor.rhythm, rhythm: -actor.rhythm };
    case 'bait': return { pressure: 1 + Math.floor(cha / 2), bait: true };
    case 'feint': return { shield: 2 + Math.floor(cha / 2), openings: 1, spendBait: true };
    case 'outplay': return { skipPush: true, openings: -2 };
    case 'lightstep': return { dodge: 1 };
    case 'momentum': return { damage: 4 + Math.floor((dex + vit) / 2), spendMomentum: true };
    case 'long-road': return { dodge: 2, heal: 2 + vit };
    case 'enemy-bolt': return { damage: 2 + Math.floor(int / 2) };
  }
}
