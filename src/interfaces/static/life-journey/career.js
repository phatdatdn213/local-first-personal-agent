const skill = (id, name, cost, description, effect, condition) => ({ id, name, cost, description, effect, condition });
const passive = (id, name, description) => skill(id, name, 0, description);
const choice = (id, title, description) => ({ id, title, description });
const statSteps = { str: 10, dex: 5, int: 6, vit: 5, cha: 10, spi: 4 };
export const statBonus = (stat, points) => Math.min(10, Math.floor(Math.max(0, points) / statSteps[stat]));
const waves = (...swordWaves) => ({ swordWaves });

export const curseBleedChance = 15;
export const poisonEchoChance = 20;
export const disorderOdds = { pressure: 12, silence: 3, stun: 1 };
export const holyPowerLimit = 2;
export const echoCost = 3;
export const druidFormNames = { hunt: 'Dạng Săn', guard: 'Dạng Hộ' };

export function devicePulse(actor, overloaded = false) {
  const intellect = statBonus('int', actor.stats.int);
  return {
    damage: (overloaded ? 8 + 2 * intellect : 4 + intellect) + (actor.career.choice === 'machine-offense' ? 3 : 0),
    shield: actor.career.choice === 'machine-guard' ? 3 + statBonus('vit', actor.stats.vit) : 0,
  };
}

function druidInstinct(actor, both = false) {
  const hunting = both || actor.druidForm === 'hunt';
  const guarding = both || actor.druidForm === 'guard';
  const agility = statBonus('dex', actor.stats.dex);
  const spirit = statBonus('spi', actor.stats.spi);
  return {
    ...(hunting ? waves((both ? 8 : 5) + agility + (actor.career.choice === 'druid-feral' ? 2 + Math.floor(agility / 2) : 0)) : {}),
    shield: guarding ? (both ? 7 : 5) + spirit + (actor.career.choice === 'druid-endure' ? 3 + Math.floor(spirit / 2) : 0) : 0,
    heal: guarding && !both ? 2 : 0,
  };
}

function holyStrike(actor, cost) {
  if (!cost) return {};
  const spirit = statBonus('spi', actor.stats.spi);
  const bonus = Math.floor(spirit / 2);
  return {
    holyCost: cost,
    followUp: (cost === holyPowerLimit ? 5 : 3) + spirit + (actor.career.choice === 'holy-judgment' ? 2 + bonus : 0),
    shield: actor.career.choice === 'holy-guard' ? 3 + bonus : 0,
  };
}

export const coinTossPrice = 10;
export const bigSpendOdds = [
  { chance: 10, multiplier: 1 }, { chance: 60, multiplier: 1.5 }, { chance: 25, multiplier: 2 },
  { chance: 4, multiplier: 3 }, { chance: 1, multiplier: 5 },
];

export function bigSpendMultiplier(roll) {
  let cutoff = 0;
  return bigSpendOdds.find(({ chance }) => {
    cutoff += chance;
    return roll < cutoff;
  }).multiplier;
}

export function merchantSupplies(int) {
  const bonus = Math.floor(int / 10);
  return [
    { id: 'supply-heal', title: 'Hồi máu', price: 6 + 2 * bonus, amount: 3 + bonus },
    { id: 'supply-magic', title: 'Sát thương phép', price: 8 + 2 * bonus, amount: 4 + bonus },
    { id: 'supply-armor', title: 'Tạo Giáp', price: 6 + 2 * bonus, amount: 4 + bonus },
  ];
}

export const careerBases = [
  { id: 'swordsman', title: 'Kiếm sĩ', stat: 'str', skill: skill('career-slash', 'Trảm', 3, 'Gây một đợt Kiếm theo STR.', ({ stats }) => waves(4 + statBonus('str', stats.str))) },
  { id: 'assassin', title: 'Sát thủ', stat: 'dex', skill: skill('career-step', 'Lách bước', 3, 'Né một đợt sát thương trong vòng. Hoàn 1 Sấm nếu hết vòng mà lần Né chưa dùng.', () => ({ dodge: 1 })) },
  { id: 'scholar', title: 'Học giả', stat: 'int', skill: skill('career-spark', 'Tia Sấm', 3, 'Gây một đợt sát thương phép theo INT.', ({ stats }) => ({ damage: 4 + statBonus('int', stats.int), magic: true })) },
  { id: 'guardian', title: 'Hộ vệ', stat: 'vit', skill: skill('career-shield', 'Dựng khiên', 3, 'Tạo Giáp theo VIT trong vòng này.', ({ stats }) => ({ shield: 5 + statBonus('vit', stats.vit) })) },
  { id: 'emissary', title: 'Sứ giả', stat: 'cha', skill: skill('career-taunt', 'Khiêu khích', 2, 'Dùng CHA để làm yếu đợt Kiếm kế tiếp của đối thủ.', ({ stats }) => ({ pressure: Math.min(10, 3 + statBonus('cha', stats.cha)) })) },
  { id: 'monk', title: 'Tu sĩ', stat: 'spi', skill: skill('career-mend', 'Dưỡng thương', 3, 'Hồi 4 HP, cộng 1 HP mỗi mốc 4 SPI.', ({ stats }) => ({ heal: 4 + statBonus('spi', stats.spi) })) },
];

export const careerBranches = [
  {
    id: 'sword-dance', base: 'swordsman', title: 'Kiếm vũ', stat: 'dex',
    skill: skill('career-twin', 'Song kích', 4, 'Đánh hai đợt Kiếm. Mỗi đợt bốc Né riêng.', ({ stats }) => waves(3 + statBonus('str', stats.str), 2 + statBonus('dex', stats.dex))),
    choices: [
      choice('chain', 'Liên Kiếm', 'Mỗi cặp hai đợt Kiếm trong lượt, kể cả từ kỹ năng, đánh thêm một nhát nhẹ.'),
      choice('press', 'Ép Thế', 'Mỗi cặp hai đợt Kiếm trong lượt, kể cả từ kỹ năng, đặt thêm 2 Áp lực, tối đa 6 từ nội tại này.'),
    ],
    ultimate: skill('career-sword-storm', 'Bão Kiếm', 7, 'Tạo ba đợt Kiếm theo STR và DEX.', ({ stats }) => waves(5 + statBonus('str', stats.str), 5 + statBonus('dex', stats.dex), 5 + statBonus('str', stats.str))),
  },
  {
    id: 'heavy-sword', base: 'swordsman', title: 'Trọng kiếm sĩ', stat: 'vit',
    skill: skill('career-heavy-slash', 'Trọng Trảm', 4, 'Một đợt Kiếm lớn. Vững Tấn tạo Giáp theo VIT. Canh Hở tăng sát thương và có thể gây Xuất huyết.', (actor, battle) => {
      const combo = battle.pending.player.some(({ type }) => type === 'sword');
      const gap = actor.career.choice === 'gap';
      const amount = 9 + 2 * statBonus('str', actor.stats.str) + (gap ? 3 : 0);
      return { ...waves(amount), shield: actor.career.choice === 'brace' ? 4 + statBonus('vit', actor.stats.vit) : 0,
        bleedOnHp: gap && combo ? 3 : 0 };
    }),
    choices: [
      choice('brace', 'Vững Tấn', 'Khi dùng Trọng Trảm, tạo 4 Giáp và cộng thêm 1 Giáp mỗi mốc 5 VIT.'),
      choice('gap', 'Canh Hở', 'Trọng Trảm tăng 3 sát thương. Nếu đã ghép Kiếm trong lượt và Trọng Trảm làm mất HP, gây Xuất huyết 3 HP mỗi cuối vòng trong 2 vòng.'),
    ],
    ultimate: skill('career-mountain-slash', 'Thiết Sơn Trảm', 7, 'Dồn STR vào một đợt Kiếm lớn xuyên tối đa 4 Giáp.', ({ stats }) => ({
      ...waves(17 + 2 * statBonus('str', stats.str)), pierce: 4,
    })),
  },
  {
    id: 'paladin', base: 'swordsman', title: 'Thánh kỵ sĩ', stat: 'spi',
    skill: skill('career-holy-slash', 'Thánh Trảm', 4, 'Đánh một đợt Kiếm theo STR. Nếu đang có Thánh Lực, tiêu 1 điểm để bồi thêm một đợt phép theo SPI.', (actor) => ({
      ...waves(5 + statBonus('str', actor.stats.str)), ...holyStrike(actor, Number(actor.holyPower > 0)),
    })),
    perk: passive('career-holy-power', 'Thánh Lực', `Ghép Tim nhận 1 Thánh Lực mỗi lượt, kể cả khi đầy HP. Giữ tối đa ${holyPowerLimit} điểm.`),
    choices: [
      choice('holy-guard', 'Hộ Đạo', 'Thánh Trảm và Thánh Kiếm tạo 3 Giáp cộng thêm theo SPI khi tiêu Thánh Lực.'),
      choice('holy-judgment', 'Trừng Giới', 'Thánh Trảm và Thánh Kiếm tăng 2 sát thương phép cộng thêm theo SPI khi tiêu Thánh Lực.'),
    ],
    ultimate: skill('career-holy-sword', 'Thánh Kiếm', 7, 'Tiêu 2 Thánh Lực để tung một đợt Kiếm theo STR rồi bồi một đợt phép theo SPI. Hộ Đạo tạo Giáp. Trừng Giới tăng sát thương phép.', (actor) => ({
      ...waves(9 + 2 * statBonus('str', actor.stats.str)), ...holyStrike(actor, holyPowerLimit),
    }), (actor) => actor.holyPower >= holyPowerLimit),
  },
  {
    id: 'duelist', base: 'assassin', title: 'Đấu sĩ né đòn', stat: 'str',
    skill: passive('career-parry', 'Phản Kiếm', 'Trả một đòn theo STR ở lần né đầu trong vòng, kể cả khi dùng kỹ năng để né phép.'),
    choices: [
      choice('recover', 'Hồi Bộ', 'Lần đầu né được một đợt sát thương bằng kỹ năng trong vòng cho thêm 1 Sấm.'),
      choice('riposte', 'Phản Sát', 'Phản Kiếm tăng thêm sát thương theo STR.'),
    ],
    ultimate: skill('career-shadow', 'Ảnh Bộ Phản Sát', 6, 'Chuẩn bị hai lần Né trong vòng. Mỗi lần né phản kích mạnh hơn theo DEX. Nếu chưa phản kích bằng chiêu này, cuối vòng gây 6 sát thương cộng 1 mỗi mốc 5 DEX.', () => ({ dodge: 2, shadow: true })),
  },
  {
    id: 'hunter', base: 'assassin', title: 'Thợ săn', stat: 'int',
    skill: skill('career-mark', 'Dấu Săn', 2, 'Tăng sát thương theo INT và giảm 8 điểm phần trăm Né DEX của mục tiêu ở đợt Kiếm kế tiếp. Tỉ lệ né tối thiểu là 1%.', () => ({ hunt: true }), (actor) => !actor.hunt),
    choices: [
      choice('track', 'Bám Dấu', 'Giữ hoặc khôi phục Dấu Săn nếu đợt Kiếm có dấu bị Né hoặc nếu đợt Kiếm có dấu hay Truy Sát bị Chặn.'),
      choice('corner', 'Dồn Mồi', 'Đợt Kiếm có Dấu Săn hoặc Truy Sát đánh trúng sẽ gây Độc 2 HP mỗi cuối vòng trong 2 vòng.'),
    ],
    ultimate: skill('career-pursuit', 'Truy Sát', 5, 'Tiêu Dấu Săn để tung một đợt Kiếm mạnh theo DEX và INT. Không thể Né. Chặn và Giáp vẫn có hiệu lực.', ({ stats }) => ({ ...waves(10 + 2 * statBonus('dex', stats.dex) + statBonus('int', stats.int)), huntDamage: true }), (actor) => actor.hunt),
  },
  {
    id: 'thunder', base: 'scholar', title: 'Lôi thuật sư', stat: 'dex',
    skill: passive('career-charge', 'Tụ Điện', 'Ghép ít nhất 3 Sấm trong lượt để tích 1 Tụ Điện, tối đa 2.'),
    choices: [
      choice('static', 'Tĩnh Điện', 'Ghép tổng ít nhất 3 ô Sấm trong lượt tạo 2 Giáp, kể cả khi đã đầy Tụ Điện.'),
      choice('conduit', 'Dẫn Lôi', 'Ghép tổng ít nhất 4 ô Sấm trong một lượt, tính cả các đợt rơi, cho thêm 1 Sấm.'),
    ],
    ultimate: skill('career-thunder', 'Thiên Lôi Phán Quyết', 10, 'Tiêu 2 Tụ Điện. Gây 18 sát thương phép, thêm 2 mỗi mốc 6 INT và thêm 6 nếu đối thủ còn tối đa một phần ba HP.', (actor, battle) => {
      const enemy = battle.actors.enemy;
      return { damage: 18 + 2 * statBonus('int', actor.stats.int) + (enemy.hp * 3 <= enemy.maxHp ? 6 : 0), charges: -2 };
    }, (actor) => actor.charges >= 2),
  },
  {
    id: 'strategist', base: 'scholar', title: 'Chiến thuật gia', stat: 'cha',
    skill: skill('career-analyze', 'Phân tích', 2, 'Gợi ý một nước ghép trước lúc đẩy. Làm theo gợi ý, ghép dãy từ 4 ô hoặc tạo hai đợt combo đều ghi 1 Sơ hở. Tối đa 1 mỗi lượt và giữ tối đa 2.', () => ({ hint: true }), (_actor, battle) => battle.phase === 'push'),
    choices: [
      choice('board', 'Đọc Bàn', 'Khi dùng Phân tích, gợi ý ưu tiên nước ghép nhiều loại ô hoặc dãy dài. Làm đúng nước đã gợi ý được hoàn 1 Sấm.'),
      choice('read', 'Đọc Vị', 'Lúc ghi Sơ hở, tăng Áp lực theo CHA.'),
    ],
    ultimate: skill('career-checkmate', 'Nước Cờ Quyết Định', 6, 'Tiêu 2 Sơ hở. Đối thủ bỏ nước đẩy kế tiếp.', () => ({ openings: -2, skipPush: true }), (actor) => actor.openings >= 2),
  },
  {
    id: 'mimic', base: 'scholar', title: 'Pháp sư Mô phỏng', stat: 'cha',
    skill: skill('career-mimic', 'Mô Phỏng', 1, 'Sau khi thấy địch dùng chiêu đã chọn, dùng bản sao một lần với phí chiêu gốc.', null, (actor) => actor.mimicReady),
    choices: [
      choice('mimic-thrift', 'Tinh Giản', 'Mô Phỏng và Đại Vọng giảm 1 Sấm, tối thiểu 1 Sấm.'),
      choice('mimic-resonance', 'Cộng Hưởng', 'Mô Phỏng và Đại Vọng đặt thêm Áp lực theo CHA.'),
    ],
    ultimate: skill('career-greater-echo', 'Đại Vọng', 1, `Phí chiêu gốc + ${echoCost} Sấm. Dùng bản sao đã ghi rồi bồi một đợt phép theo INT.`, null, (actor) => actor.mimicReady),
  },
  {
    id: 'hexweaver', base: 'scholar', title: 'Chú thuật sư', stat: 'spi',
    skill: skill('career-cast-curse', 'Bỏ Bùa', 3, `Bốc đúng một hiệu ứng trong 2 vòng. ${100 - curseBleedChance}% Độc 2 HP mỗi vòng hoặc ${curseBleedChance}% Xuất huyết 3 HP mỗi vòng.`, () => ({ randomCurse: true })),
    choices: [
      choice('poison-echo', 'Bồi Độc', `Mỗi đòn phép làm mất HP và mỗi lớp Độc hoặc Xuất huyết gây sát thương có ${poisonEchoChance}% bồi ngay một nhịp Độc nếu mục tiêu đang có Độc. Tối đa một lần thành công mỗi lượt.`),
      choice('curse-disorder', 'Loạn Chú', `Mỗi đòn phép làm mất HP và mỗi lớp Độc hoặc Xuất huyết gây sát thương bốc ${disorderOdds.pressure}% gây 2 Áp lực, ${disorderOdds.silence}% Câm lặng hoặc ${disorderOdds.stun}% Choáng. Tối đa một lần thành công mỗi lượt.`),
    ],
    ultimate: skill('career-curse-burst', 'Bộc Chú', 6, 'Cần ít nhất một nhịp Độc hoặc Xuất huyết. Dồn mọi nhịp còn lại vào cuối vòng rồi bồi thêm sát thương phép theo INT.', ({ stats }) => ({
      dotAdvance: true, damage: 5 + statBonus('int', stats.int), magic: true,
    }), (_actor, battle) => battle.actors.enemy.poison.length > 0 || Boolean(battle.actors.enemy.bleed)),
  },
  {
    id: 'bulwark', base: 'guardian', title: 'Khiên vệ', stat: 'spi',
    skill: passive('career-guard-line', 'Khiên Tuyến', 'Đợt ghép Khiên đầu tiên trong lượt cho thêm 2 Giáp.'),
    choices: [
      choice('wall', 'Thành Khiên', 'Đợt ghép Khiên đầu tiên trong lượt tạo thêm 3 Giáp, kể cả dãy 3 Khiên.'),
      choice('renew', 'Giữ Mạch', 'Hồi 2 HP và thêm 1 HP mỗi mốc 4 SPI khi Giáp lần đầu hấp thụ tổng cộng 6 sát thương trong vòng. Tính cả Kiếm và kỹ năng.'),
    ],
    ultimate: skill('career-fortress', 'Thành Lũy', 6, 'Dựng Giáp, chặn một đợt sát thương và đánh một đợt Kiếm theo VIT.', ({ stats }) => ({
      shield: 7 + statBonus('vit', stats.vit), ward: 1, ...waves(5 + statBonus('vit', stats.vit)),
    })),
  },
  {
    id: 'rebound', base: 'guardian', title: 'Thủ vệ phản chấn', stat: 'str',
    skill: passive('career-rebound', 'Phản Chấn', 'Phản đòn theo STR khi tổng sát thương Giáp hấp thụ trong vòng lần đầu đạt 6. Tính cả Kiếm và kỹ năng.'),
    choices: [
      choice('force', 'Dội Lực', 'Phản Chấn gây thêm sát thương.'),
      choice('anchor', 'Neo Trụ', 'Hồi một ít HP khi kích hoạt Phản Chấn.'),
    ],
    ultimate: skill('career-quake', 'Chấn Địa', 6, 'Mỗi sát thương Giáp đã đỡ được ghi thành 1 Dư Chấn cuối vòng, tối đa tích 10. Tiêu toàn bộ Dư Chấn và 6 Sấm để đánh. Nếu tiêu đủ 10 Dư Chấn, đòn trúng có 8% gây Choáng.', (actor) => ({
      ...waves(6 + statBonus('str', actor.stats.str) + actor.aftershock), spendAftershock: true, stunOnHit: actor.aftershock === 10 ? 8 : 0,
    }), (actor) => actor.aftershock > 0),
  },
  {
    id: 'engineer', base: 'guardian', title: 'Kỹ sư', stat: 'int',
    skill: skill('career-install-machine', 'Lắp Máy', 3, 'Đặt một máy trên hàng A–E. Nếu đợt ghép đầu tiên của nước đẩy chạm hàng đó, bạn kích máy hoặc đối thủ phá máy. Máy hết hạn khi kết thúc lượt kế tiếp của bạn.', () => ({ installMachine: true }), (actor) => !actor.machine),
    choices: [
      choice('machine-offense', 'Công Thành', 'Phát bắn của máy và Quá Tải gây thêm 3 sát thương phép.'),
      choice('machine-guard', 'Hộ Thành', 'Máy kích thành công và Quá Tải tạo Giáp theo VIT.'),
    ],
    ultimate: skill('career-overload', 'Quá Tải', 7, 'Kích máy thành công tích 1 Dư Điện, tối đa 1. Tiêu 1 Dư Điện để bắn một đợt phép mạnh theo INT.', (actor) => ({
      ...devicePulse(actor, true), spendMachinePower: true,
    }), (actor) => actor.machinePower),
  },
  {
    id: 'merchant', base: 'emissary', title: 'Thương gia', stat: 'int',
    skill: { ...skill('career-coin', 'Ném Xu', 0, 'Gây một đợt sát thương kỹ năng theo CHA và INT. Nhận một điểm Giao Dịch.', ({ stats }) =>
      ({ coinDamage: 6 + statBonus('cha', stats.cha) + statBonus('int', stats.int) })), gold: coinTossPrice },
    perk: passive('career-haggle', 'Mặc Cả', 'Giảm 10% giá mua và tăng 10% trên giá bán cơ sở trong cửa hàng.'),
    choices: [
      choice('big-spend', 'Chi Đậm', 'Sau Ném Xu, trả thêm một lần giá gốc để bốc sát thương ×1, ×1,5, ×2, ×3 hoặc ×5.'),
      choice('supply', 'Buôn Vật Tư', 'Sau Ném Xu, có thể trả thêm Vàng để hồi HP, gây thêm sát thương phép hoặc tạo Giáp. Giá và hiệu ứng tăng theo INT.'),
    ],
    ultimate: skill('career-ledger', 'Chốt Sổ', 6, 'Tiêu 2 Giao Dịch để gây một đòn phép lớn theo CHA và INT.', ({ stats }) =>
      ({ damage: 14 + 2 * statBonus('cha', stats.cha) + statBonus('int', stats.int), trades: -2 }), (actor) => actor.trades >= 2),
  },
  {
    id: 'tamer', base: 'emissary', title: 'Người thu phục', stat: 'spi',
    skill: skill('career-soothe', 'Xoa Dịu', 3, 'Hồi HP theo SPI. Nếu đang mang pet và đã mở Dẫn Dụ hoặc Hiệp Chiến, chuẩn bị 1 Hiệu Lệnh.', ({ stats, petSkill, career }) => ({
      heal: 3 + statBonus('spi', stats.spi), petCommand: Boolean(petSkill && (career.choice === 'lure' || career.level === 120)),
    })),
    choices: [
      choice('lure', 'Dẫn Dụ', 'Khi tiêu Hiệu Lệnh bằng chiêu pet hoặc Hiệp Chiến, đặt thêm 3 Áp lực lên đối thủ.'),
      choice('bond', 'Kết Nối', 'Chiêu riêng của pet luôn giảm 1 Sấm khi mang pet.'),
    ],
    ultimate: skill('career-coop', 'Hiệp Chiến', 6, 'Cần pet đang mang và 1 Hiệu Lệnh. Dùng đúng chiêu của pet, đồng thời chủ gây thêm một đợt phép theo CHA và SPI.', (actor) => ({
      ...actor.petSkill.effect(), followUp: 4 + statBonus('cha', actor.stats.cha) + statBonus('spi', actor.stats.spi),
    }), (actor) => Boolean(actor.petSkill && actor.petCommand)),
  },
  {
    id: 'healer', base: 'monk', title: 'Y sư', stat: 'vit',
    skill: passive('career-nurture', 'Bồi Dưỡng', 'Khi còn tối đa nửa HP, đợt ghép Hồi máu đầu tiên trong lượt hồi thêm và gây sát thương phép theo SPI.'),
    choices: [
      choice('care', 'Điều Dưỡng', 'Hồi 2 HP đầu lượt nếu đang thiếu máu.'),
      choice('aid', 'Cấp Cứu', 'Dưỡng thương hồi thêm 2 HP và 1 HP mỗi mốc 4 SPI nếu còn tối đa một phần ba HP.'),
    ],
    ultimate: passive('revive', 'Hồi Sinh', 'Một lần mỗi trận, hồi nửa HP khi nhận đòn kết liễu.'),
  },
  {
    id: 'sealer', base: 'monk', title: 'Ấn sư', stat: 'int',
    skill: skill('career-seal', 'Ấn Hộ Mệnh', 3, 'Tạo Giáp theo SPI và INT. Hộ Ấn ngăn hiệu ứng mới. Giải Ấn xóa hiệu ứng đang chịu.', (actor) => ({
      shield: 4 + statBonus('spi', actor.stats.spi) + statBonus('int', actor.stats.int) + (actor.career.choice === 'ward' ? 3 : 0),
      cleanse: actor.career.choice === 'cleanse', clearBait: actor.career.choice === 'cleanse',
      statusWard: actor.career.choice === 'ward',
    })),
    choices: [
      choice('ward', 'Hộ Ấn', 'Ấn Hộ Mệnh tạo thêm 3 Giáp và chặn một lần áp Độc, Xuất huyết, Câm lặng hoặc Choáng trong vòng này.'),
      choice('cleanse', 'Giải Ấn', 'Ấn Hộ Mệnh đồng thời xóa Độc, Xuất huyết, Câm lặng, Áp lực và Khiêu khích. Dùng được khi Câm lặng.'),
    ],
    ultimate: skill('career-barrier', 'Kết Giới', 8, 'Chặn hai đợt sát thương kế tiếp và phản công bằng phép theo INT.', ({ stats }) => ({
      ward: 2, damage: 6 + statBonus('int', stats.int),
    })),
  },
  {
    id: 'druid', base: 'monk', title: 'Hóa thú sư', stat: 'dex',
    skill: skill('career-wild-instinct', 'Bản Năng', 4, 'Dạng Săn đánh một đợt Kiếm theo DEX. Dạng Hộ dựng Giáp theo SPI và hồi 2 HP.', (actor) => druidInstinct(actor)),
    perk: passive('career-wild-form', 'Hóa Thú', 'Bắt đầu ở Dạng Hộ. Sau khi đẩy, ghép nhiều Kiếm hơn Khiên thì vào Dạng Săn, nhiều Khiên hơn thì vào Dạng Hộ. Hòa số ô thì giữ dạng.'),
    choices: [
      choice('druid-feral', 'Dã Tính', 'Bản Năng ở Dạng Săn và Lưỡng Hình tăng sát thương Kiếm theo DEX.'),
      choice('druid-endure', 'Bền Bỉ', 'Bản Năng ở Dạng Hộ và Lưỡng Hình tạo thêm Giáp theo SPI.'),
    ],
    ultimate: skill('career-dual-form', 'Lưỡng Hình', 7, 'Ở dạng nào cũng đánh một đợt Kiếm theo DEX và tạo Giáp theo SPI. Dã Tính tăng sát thương. Bền Bỉ tăng Giáp.', (actor) => druidInstinct(actor, true)),
  },
];

export function petSkillForCareer(skill, career) {
  if (!skill || career?.branch?.id !== 'tamer' || career.choice !== 'bond') return skill;
  return { ...skill, cost: Math.max(1, skill.cost - 1) };
}

export function careerSkills(career) {
  const { base, branch, choice, level } = career;
  const chosen = branch?.choices.find(({ id }) => id === choice);
  const skills = [
    base.skill,
    branch?.skill,
    branch?.perk,
    chosen ? passive(`career-choice-${chosen.id}`, chosen.title, chosen.description) : null,
    level === 120 ? branch?.ultimate : null,
  ].filter(Boolean);
  if (branch?.id !== 'mimic') return skills;
  return skills.map((entry) => {
    if (!['career-mimic', 'career-greater-echo'].includes(entry.id)) return entry;
    if (!career.mimic) return { ...entry, unavailable: true, description: `${entry.description} Đối thủ này chưa có chiêu cho phép sao chép.` };
    const surcharge = entry.id === 'career-greater-echo' ? echoCost : 0;
    const discount = choice === 'mimic-thrift' ? 1 : 0;
    return { ...entry, cost: Math.max(1, career.mimic.cost + surcharge - discount) };
  });
}
