const families = [
  {
    id: 'librarian', sprite: 'librarian', icon: '🦉', role: 'Pháp sư', focus: 'bolt',
    skills: ['enemy-bolt', 'enemy-bulwark'], badge: 'Người giải mê cung',
    names: ['Thủ thư mê cung', 'Pháp sư Tro', 'Tiên tri Bão', 'Phù thủy Thiên Lôi', 'Chúa Tể Lôi Vực'],
    tip: 'Dựng Khiên trước khi boss đủ Sấm để tung phép.',
    specialist: { tier: 4, skill: 'enemy-thunderclap', tip: 'Khi còn nửa HP, boss báo trước Lôi Kích một vòng. Giữ Chặn, Né hoặc Hộ Ấn cho vòng ra đòn.' },
    guards: [['ink-scout', 'Trinh sát mực', 'hunter'], ['archive-sentinel', 'Gác đền cổ thư', 'guardian']],
  },
  {
    id: 'guardian', sprite: 'guardian', icon: '🗿', role: 'Hộ giáp', focus: 'shield', armor: 4,
    skills: ['enemy-bulwark', 'enemy-gale'], badge: 'Người phá đá',
    names: ['Hộ vệ đá', 'Kỵ sĩ Đồng', 'Thành lũy Hắc Thiết', 'Khổng lồ Dung Nham', 'Thần Vệ Vực Sâu'],
    tip: 'Chuẩn bị chuỗi Kiếm dài để phá giáp rồi mới dồn sát thương.',
    specialist: { tier: 3, skill: 'enemy-quake', tip: 'Giáp hấp thụ đủ 8 sát thương sẽ mở Chấn Địa ở vòng kế. Theo dõi cảnh báo để chuẩn bị Hộ Ấn hoặc tranh Sấm.' },
    guards: [['stone-scout', 'Trinh sát đá', 'hunter'], ['gate-sentinel', 'Lính gác thành', 'guardian']],
  },
  {
    id: 'hunter', sprite: 'hunter', icon: '🐺', role: 'Kẻ săn mồi', focus: 'sword', speed: 1,
    skills: ['enemy-gale', 'enemy-bolt'], badge: 'Người đuổi gió',
    names: ['Kẻ săn gió', 'Sói Lốc Xoáy', 'Thợ săn Trăng', 'Long kỵ Gió', 'Vương Thú Bão Đêm'],
    tip: 'Khi boss có Né, ghép Kiếm để tiêu lần né trước khi sát thương phép được tính. Thứ tự ghép quyết định đòn nào ra trước.',
    guards: [['wolf-scout', 'Sói trinh sát', 'hunter'], ['wind-scout', 'Chim canh gió', 'librarian']],
  },
  {
    id: 'grove', sprite: 'librarian', icon: '🌿', role: 'Hồi phục', focus: 'heart',
    skills: ['enemy-regrow', 'enemy-bulwark'],
    names: ['Mộc linh Gốc Nâu', 'Người Gieo Tầm Gửi', 'Cổ Thụ Mạch Xanh', 'Mẫu Thụ Ngàn Rễ', 'Linh Chủ Rừng Nguyên Sinh'],
    tip: 'Ưu tiên lấy các cụm Tim khi boss mất máu. Dồn Kiếm và phép trong cùng vòng trước khi boss kịp hồi.',
    guards: [['sporeling', 'Bào tử lang thang', 'hunter'], ['root-keeper', 'Rễ canh rừng', 'guardian']],
  },
  {
    id: 'hex', sprite: 'librarian', icon: '🕸️', role: 'Trù ếm', focus: 'bolt',
    skills: ['enemy-silence', 'enemy-hex'],
    names: ['Thầy Bùa Sậy', 'Nhện Dệt Tro', 'Kẻ Thắt Lời Nguyền', 'Nữ Chúa Mạng Đen', 'Vua Tơ Vô Thanh'],
    tip: 'Dùng Hộ Ấn trong vòng đối thủ niệm Ấn Câm Lặng, hoặc dùng Giải Ấn ở vòng kế để mở lại kỹ năng.',
    guards: [['silk-runner', 'Nhện kéo sợi', 'hunter'], ['ash-hexer', 'Đệ tử bùa tro', 'librarian']],
  },
  {
    id: 'shell', sprite: 'guardian', icon: '🐚', role: 'Chặn đòn', focus: 'shield', armor: 2,
    skills: ['enemy-shell', 'enemy-bolt'],
    names: ['Ốc Khiên Ngọc', 'Cua Thành San Hô', 'Rùa Hộ Triều', 'Thú Vỏ Trăng', 'Cổ Kình Vỏ Ngọc'],
    tip: 'Khi boss có Chặn, tạo hai đợt sát thương để đợt thứ hai xuyên qua. Một đợt Kiếm lớn vẫn bị chặn trọn.',
    specialist: { tier: 3, skill: 'enemy-status-ward', tip: 'Boss báo trước khi dựng Hộ Ấn để chặn một hiệu ứng mới. Có thể để dành đòn gây hiệu ứng cho vòng sau.' },
    guards: [['reef-crab', 'Cua rạn canh gác', 'hunter'], ['pearl-shell', 'Ốc giáp trai', 'guardian']],
  },
  {
    id: 'forge', sprite: 'guardian', icon: '🔥', role: 'Công phá', focus: 'bolt',
    skills: ['enemy-siege', 'enemy-bulwark'],
    names: ['Thợ Rèn Tàn Than', 'Giáp Sắt Lò Đỏ', 'Cự Tượng Than Hồng', 'Tướng Lò Thiêu', 'Chúa Lò Mặt Trời'],
    tip: 'Để ý mốc 5 Sấm. Giành các cụm Sấm trên bàn hoặc tích Giáp trước để chịu đòn Nện Lò.',
    specialist: { tier: 3, skill: 'enemy-forge-charge', tip: 'Sau khi thấy Nạp Lò, hãy để dành Hộ Ấn hoặc tranh Sấm trước cú Nện Lò ở vòng kế.' },
    guards: [['ember-porter', 'Phu kéo than', 'guardian'], ['forge-spark', 'Linh hỏa lò rèn', 'librarian']],
  },
  {
    id: 'frost', sprite: 'librarian', icon: '❄️', role: 'Bào mòn Sấm', focus: 'bolt',
    skills: ['enemy-drain', 'enemy-shell'],
    names: ['Bóng Sương', 'Mụ Đồng Băng', 'Ảnh Sương Đóng Triều', 'Bà Chúa Hồ Câm', 'Bóng Trắng Tận Đông'],
    tip: 'Dùng kỹ năng khi đã đủ Sấm. Tích quá lâu dễ bị boss rút Sấm hoặc ép dùng sau thời điểm cần thiết.',
    guards: [['rime-wisp', 'Đốm sương băng', 'librarian'], ['lake-watch', 'Lính gác hồ câm', 'guardian']],
  },
  {
    id: 'fang', sprite: 'hunter', icon: '🦇', role: 'Hút sinh lực', focus: 'sword',
    skills: ['enemy-bleed', 'enemy-siphon'],
    names: ['Dơi Răng Gỉ', 'Ma Cà Rồng Hẻm Đá', 'Bá Tước Cánh Đỏ', 'Vương Nữ Huyết Dực', 'Dạ Chủ Mạch Máu'],
    tip: 'Dùng Giải Ấn xóa Xuất huyết trước cuối vòng. Hộ Ấn có thể chặn Vết Cắt Sâu khi boss chuẩn bị dùng.',
    guards: [['dusk-bat', 'Dơi chạng vạng', 'hunter'], ['red-courtier', 'Cận vệ cánh đỏ', 'librarian']],
  },
  {
    id: 'mirror', sprite: 'guardian', icon: '🔮', role: 'Đổi thế', focus: 'shield',
    skills: ['enemy-riposte', 'enemy-bulwark'],
    attackPhase: { focus: 'sword', skills: ['enemy-flurry'], cleanseAtTier: 3 },
    names: ['Mặt Nạ Gương', 'Vệ Binh Ngân Kính', 'Hiệp Sĩ Gương Vỡ', 'Đại Kính Vô Diện', 'Bạo Chúa Ngân Ảnh'],
    tip: 'Khi thủ, dùng phép trước nước đẩy để tiêu Né và tránh phản kích Kiếm. Chuẩn bị Giáp trước khi đưa boss xuống nửa HP, vì boss sẽ chuyển sang đánh liên hoàn.',
    guards: [['mirror-shard', 'Mảnh gương sống', 'librarian'], ['glass-squire', 'Hộ vệ gương mờ', 'guardian']],
  },
  {
    id: 'apex', sprite: 'hunter', icon: '🦂', role: 'Kết liễu', focus: 'sword', speed: 1,
    skills: ['enemy-poison', 'enemy-execute'],
    names: ['Bọ Cạp Cát', 'Kẻ Rình Hẻm Đỏ', 'Thú Chúa Móng Đen', 'Kỳ Thú Hố Sâu', 'Chúa Săn Rìa Vực'],
    tip: 'Độc trừ thẳng HP ở cuối vòng. Hồi lên trên nửa HP để tránh mở điều kiện cho Cú Kết Liễu.',
    guards: [['sand-stinger', 'Bọ cạp kim cát', 'hunter'], ['ravine-stalker', 'Thợ rình khe đá', 'hunter']],
  },
  {
    id: 'tide', sprite: 'guardian', icon: '🌊', role: 'Hồi máu và dựng giáp', focus: 'heart',
    skills: ['enemy-tide', 'enemy-hex'],
    names: ['Linh Triều Vũng Cạn', 'Giáp Trùng Nước Lợ', 'Kẻ Dẫn Triều Bạc', 'Cự Thú Mạch Hải', 'Thủy Chủ Ngàn Dòng'],
    tip: 'Đừng để boss thong thả gom Sấm khi đã mất máu. Lấy Sấm trên bàn rồi phối hợp Kiếm và phép trước lúc boss hồi.',
    guards: [['brine-crawler', 'Bọ giáp nước lợ', 'hunter'], ['tide-herald', 'Sứ giả triều dâng', 'librarian']],
  },
];

const tiers = [
  { range: 'Cấp 1–9', hp: 16, str: 3, dex: 3, int: 3 },
  { range: 'Cấp 10–29', hp: 28, str: 6, dex: 5, int: 6 },
  { range: 'Cấp 30–59', hp: 40, str: 9, dex: 8, int: 9 },
  { range: 'Cấp 60–119', hp: 54, str: 12, dex: 12, int: 12 },
  { range: 'Cấp 120+', hp: 72, str: 15, dex: 16, int: 15 },
];

const guardStyles = {
  runner: { icon: '🐾', sprite: 'hunter', role: 'Trinh sát', focus: 'sword', skills: [] },
  ward: { icon: '🛡️', sprite: 'guardian', role: 'Hộ vệ', focus: 'shield', skills: ['enemy-bulwark'] },
  gale: { icon: '🪶', sprite: 'hunter', role: 'Né đòn', focus: 'sword', skills: ['enemy-gale'] },
  flurry: { icon: '⚔️', sprite: 'hunter', role: 'Kiếm liên hoàn', focus: 'sword', skills: ['enemy-flurry'],
    tip: 'Mỗi nhát được tính riêng. Dựng Giáp để đỡ cả chuỗi.' },
  bolt: { icon: '⚡', sprite: 'librarian', role: 'Pháp binh', focus: 'bolt', skills: ['enemy-bolt'] },
  regrow: { icon: '🌱', sprite: 'librarian', role: 'Hồi phục', focus: 'heart', skills: ['enemy-regrow'] },
  hex: { icon: '🕸️', sprite: 'librarian', role: 'Trù ếm', focus: 'bolt', skills: ['enemy-hex'] },
  poison: { icon: '🐍', sprite: 'hunter', role: 'Gây Độc', focus: 'bolt', skills: ['enemy-poison'] },
  bleed: { icon: '🦇', sprite: 'hunter', role: 'Gây Xuất huyết', focus: 'bolt', skills: ['enemy-bleed'] },
  silence: { icon: '🪶', sprite: 'librarian', role: 'Khống chế', focus: 'bolt', skills: ['enemy-silence'] },
  shell: { icon: '🐚', sprite: 'guardian', role: 'Chặn đòn', focus: 'shield', skills: ['enemy-shell'] },
  siege: { icon: '🔥', sprite: 'guardian', role: 'Công phá', focus: 'bolt', skills: ['enemy-siege'] },
  drain: { icon: '❄️', sprite: 'librarian', role: 'Rút Sấm', focus: 'bolt', skills: ['enemy-drain'] },
  siphon: { icon: '🦇', sprite: 'hunter', role: 'Hút sinh lực', focus: 'sword', skills: ['enemy-siphon'] },
  riposte: { icon: '🔮', sprite: 'guardian', role: 'Phản kích', focus: 'shield', skills: ['enemy-riposte'],
    tip: 'Dùng phép gây sát thương để tiêu Né trước, rồi mới đánh Kiếm.' },
  execute: { icon: '🦂', sprite: 'hunter', role: 'Kết liễu', focus: 'sword', skills: ['enemy-execute'] },
  tide: { icon: '🌊', sprite: 'guardian', role: 'Hồi máu và dựng giáp', focus: 'heart', skills: ['enemy-tide'] },
};

// The first two additions in each family can appear in fight one, the rest in fight two.
const extraGuards = {
  librarian: [
    ['paper-moth', 'Bướm giấy gấp', 'gale'], ['margin-imp', 'Tiểu quỷ lề sách', 'runner'],
    ['page-keeper', 'Tượng giữ trang', 'ward'], ['wand-scribe', 'Thư lại đũa sét', 'bolt'], ['silence-quill', 'Bút lông yểm lời', 'silence'],
  ],
  guardian: [
    ['pebble-ram', 'Dê sừng cuội', 'runner'], ['basalt-beetle', 'Bọ cánh đá đen', 'ward'],
    ['arch-golem', 'Tượng đá vòm', 'shell'], ['copper-pikeman', 'Lính giáo đồng', 'riposte'], ['granite-ram', 'Dê đực đá tảng', 'siege'],
  ],
  hunter: [
    ['wind-hare', 'Thỏ gió đồng', 'gale'], ['mist-lynx', 'Linh miêu sương', 'runner'],
    ['cliff-kite', 'Diều hâu vách núi', 'bolt'], ['moon-jackal', 'Chó rừng trăng non', 'execute'], ['gorge-fox', 'Cáo khe gió', 'gale'],
  ],
  grove: [
    ['moss-toad', 'Cóc rêu', 'regrow'], ['briar-mouse', 'Chuột gai mâm xôi', 'runner'],
    ['fern-tortoise', 'Rùa mai dương xỉ', 'tide'], ['sapwood-elk', 'Nai gạc chồi', 'regrow'], ['thorn-mantis', 'Bọ ngựa gai', 'gale'],
  ],
  hex: [
    ['charm-moth', 'Ngài cánh bùa', 'hex'], ['knot-spider', 'Nhện thắt nút', 'runner'],
    ['rune-weaver', 'Nhện dệt phù văn', 'drain'], ['paper-mask', 'Mặt nạ giấy ám', 'hex'], ['bell-crow', 'Quạ chuông tang', 'bolt'],
  ],
  shell: [
    ['mud-hermit', 'Cua ẩn sĩ bãi bùn', 'ward'], ['sand-skater', 'Bọ lướt cát', 'runner'],
    ['coral-snail', 'Ốc mũ san hô', 'shell'], ['razor-clam', 'Sò vỏ lưỡi cưa', 'riposte'], ['moon-jelly', 'Sứa trăng đục', 'tide'],
  ],
  forge: [
    ['coal-lizard', 'Thằn lằn than', 'runner'], ['smoke-wisp', 'Ma trơi khói lò', 'bolt'],
    ['bellows-imp', 'Tiểu quỷ ống bễ', 'siege'], ['iron-boar', 'Lợn rừng nanh sắt', 'ward'], ['slag-crab', 'Cua xỉ lò', 'shell'],
  ],
  frost: [
    ['snow-hare', 'Thỏ tuyết xám', 'gale'], ['icicle-sprite', 'Yêu tinh nhũ băng', 'drain'],
    ['frozen-newt', 'Sa giông băng', 'drain'], ['icecap-mole', 'Chuột chũi mũ băng', 'shell'], ['sleet-owl', 'Cú mưa tuyết', 'bolt'],
  ],
  fang: [
    ['red-mosquito', 'Muỗi kim đỏ', 'siphon'], ['cave-ferret', 'Chồn hang đêm', 'runner'],
    ['velvet-bat', 'Dơi cánh nhung', 'bleed'], ['leech-hound', 'Chó săn đầm đỉa', 'execute'], ['red-eye-moth', 'Ngài đốm huyết', 'hex'],
  ],
  mirror: [
    ['mica-gecko', 'Tắc kè vảy mica', 'flurry'], ['tin-beetle', 'Bọ giáp thiếc', 'ward'],
    ['silver-fencer', 'Kiếm sĩ gương bạc', 'riposte'], ['glass-jackal', 'Chó rừng thủy tinh', 'gale'], ['prism-orb', 'Cầu pha lê khúc xạ', 'bolt'],
  ],
  apex: [
    ['dune-centipede', 'Rết cồn cát', 'runner'], ['red-claw-kite', 'Diều móng đỏ', 'gale'],
    ['hook-tail', 'Kỳ đà đuôi móc', 'execute'], ['rock-stinger', 'Ong khoan vách đá', 'siphon'], ['sand-viper', 'Rắn lục vảy cát', 'poison'],
  ],
  tide: [
    ['foam-skipper', 'Cá nhảy bọt', 'gale'], ['kelp-crab', 'Cua áo tảo', 'tide'],
    ['spring-eel', 'Lươn suối phát sét', 'bolt'], ['river-otter', 'Rái cá triều lên', 'regrow'], ['brackish-ray', 'Cá đuối sóng ngầm', 'tide'],
  ],
};

export const bosses = tiers.flatMap(({ range, hp, str, dex, int }, tier) =>
  families.map(({ id, sprite, icon, role, focus, skills, names, badge, tip, guards, attackPhase, specialist, armor = 0, speed = 0 }, index) => {
    const legacyGuards = guards.map(([guardId, title, portrait], stage) => ({
      id: guardId, title, sprite: portrait,
      ...(index >= 3 ? { focus: stage === 0 ? 'sword' : focus, skills: stage === 0 ? [] : skills.slice(0, 1) } : {}),
    }));
    const additions = extraGuards[id].map(([guardId, title, style]) => ({ id: guardId, title, ...guardStyles[style] }));
    const special = specialist && tier >= specialist.tier ? specialist : null;
    const phase = attackPhase && { focus: attackPhase.focus, skills: attackPhase.skills,
      ...(tier >= attackPhase.cleanseAtTier ? { cleanse: true } : {}) };
    return {
      id: tier === 0 ? id : `${id}-${tier}`, sprite, icon, role, focus,
      title: names[tier], tier, range, hp: hp + armor, gold: 25, tip: special ? `${tip} ${special.tip}` : tip,
      badge: tier === 0 && badge ? badge : `Hạ gục ${names[tier]}`,
      stats: { str, dex: dex + speed, int, vit: 2 + tier, spi: 1, cha: 1 },
      skills: [...skills.slice(0, tier < 2 ? 1 : 2), ...(special ? [special.skill] : [])],
      ...(phase ? { attackPhase: phase } : {}),
      guardPools: [[legacyGuards[0], ...additions.slice(0, 2)], [legacyGuards[1], ...additions.slice(2)]],
    };
  }));

export function drawGuards(boss, week) {
  return boss.guardPools.map((pool, stage) => {
    const seed = Math.imul(week ^ ((stage + 1) * 15731) ^ (boss.tier * 7919), 0x45d9f3b);
    return pool[((seed ^ (seed >>> 16)) >>> 0) % pool.length];
  });
}

export function drawBoss(week, tier) {
  const seed = Math.imul(week ^ (tier * 7919), 0x45d9f3b);
  const index = (Math.imul(seed ^ (seed >>> 16), 0x45d9f3b) >>> 0) % families.length;
  return bosses[tier * families.length + index];
}
