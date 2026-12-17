import { stunChance } from './puzzle-skills.js';

export const equipmentGroups = {
  clothing: 'Đồ mặc và vật cầm tay',
  jewelry: 'Trang sức',
};

export const equipmentPositions = {
  head: { title: 'Đầu', icon: '👑', group: 'clothing' },
  body: { title: 'Thân', icon: '🧥', group: 'clothing' },
  held: { title: 'Vật cầm tay', icon: '🧭', group: 'clothing' },
  hands: { title: 'Tay', icon: '🧤', group: 'clothing' },
  feet: { title: 'Chân', icon: '🥾', group: 'clothing' },
  neck: { title: 'Vòng cổ', icon: '📿', group: 'jewelry' },
  wrist: { title: 'Vòng tay', icon: '💠', group: 'jewelry' },
};

export const rarities = {
  common: 'Thường',
  uncommon: 'Không phổ biến',
  rare: 'Hiếm',
  'very-rare': 'Rất hiếm',
  legendary: 'Huyền thoại',
};

export const hatchRanks = [
  { rarity: 'common', chance: 55 },
  { rarity: 'uncommon', chance: 27 },
  { rarity: 'rare', chance: 12 },
  { rarity: 'very-rare', chance: 5 },
  { rarity: 'legendary', chance: 1 },
];

export function drawHatchRank(roll) {
  if (!Number.isInteger(roll) || roll < 0 || roll >= 100) return -1;
  return hatchRanks.findIndex(({ chance }) => (roll -= chance) < 0);
}

const companionStyles = {
  sword: { stat: 'dex', name: 'Vồ', effect: 'damage', label: 'sát thương kỹ năng' },
  shield: { stat: 'vit', name: 'Hộ Vệ', effect: 'shield', label: 'Giáp' },
  bolt: { stat: 'int', name: 'Phóng Điện', effect: 'damage', label: 'sát thương phép' },
  heart: { stat: 'spi', name: 'Dưỡng Sức', effect: 'heal', label: 'HP hồi' },
};

const legacyCompanionStyle = { hunter: 'sword', guardian: 'shield', librarian: 'bolt' };
const ailmentCompanions = {
  'sand-viper': { stat: 'int', name: 'Nọc Độc', type: 'poison', base: 1, label: 'Độc' },
  'velvet-bat': { stat: 'dex', name: 'Rạch Sâu', type: 'bleed', base: 2, label: 'Xuất huyết' },
  'silence-quill': { stat: 'spi', name: 'Khóa Phép', type: 'silence' },
};

export function companionAbilities(guard, rank) {
  const ailment = ailmentCompanions[guard.id];
  if (ailment) {
    const silences = ailment.type === 'silence';
    const effect = silences ? { damage: rank + 1, magic: true, ailment: { type: 'silence' } } :
      { ailment: { type: ailment.type, amount: ailment.base + Math.floor(rank / 2) } };
    return {
      stat: ailment.stat, boost: rank + 1, rarity: hatchRanks[rank].rarity,
      skill: {
        id: 'pet-active', name: `${ailment.name} · ${guard.title}`, cost: ailment.type === 'poison' ? 3 : 4,
        description: silences ? `Gây ${effect.damage} sát thương phép và Câm lặng ở vòng kế.` :
          `Gây ${ailment.label} ${effect.ailment.amount} HP mỗi cuối vòng trong 2 vòng, bắt đầu từ vòng sau.`,
        effect: () => effect,
      },
    };
  }
  const style = companionStyles[guard.focus ?? legacyCompanionStyle[guard.sprite]];
  const amount = 3 + rank;
  const stunOnHit = guard.id === 'wolf-scout';
  return {
    stat: style.stat, boost: rank + 1, rarity: hatchRanks[rank].rarity,
    skill: {
      id: 'pet-active', name: `${style.name} · ${guard.title}`, cost: 3,
      description: `${amount} ${style.label}. ${stunOnHit ? `Đánh trúng có ${stunChance}% gây Choáng. ` : ''}Dùng chung lượt kỹ năng với chủ.`,
      effect: () => ({ [style.effect]: amount, ...(style.stat === 'int' ? { magic: true } : {}), ...(stunOnHit ? { stunOnHit: stunChance } : {}) }),
    },
  };
}

export const equipmentSets = {
  frontline: { title: 'Tiền tuyến', description: 'STR và VIT cho đòn Kiếm và chống chịu, CHA từ trang sức giúp tăng Áp lực.' },
  spellweaver: { title: 'Pháp hành', description: 'INT, SPI, DEX và CHA cho phép, né và hỗ trợ.' },
};

const boostByRarity = {
  common: 3,
  uncommon: 4,
  rare: 5,
  'very-rare': 6,
  legendary: 7,
};

export const equipment = [
  { id: 'canvas-cap', title: 'Mũ Vải Đường Xa', icon: '🧢', position: 'head', set: 'frontline', rarity: 'common', stat: 'vit' },
  { id: 'sun-brooch', title: 'Trâm Cài Bình Minh', icon: '☀️', position: 'head', set: 'spellweaver', rarity: 'uncommon', stat: 'cha' },
  { id: 'dusk-band', title: 'Vòng Trán Chạng Vạng', icon: '🌘', position: 'head', set: 'spellweaver', rarity: 'rare', stat: 'int' },
  { id: 'ember-mask', title: 'Mặt Nạ Tro Đỏ', icon: '🎭', position: 'head', set: 'spellweaver', rarity: 'very-rare', stat: 'dex' },
  { id: 'dawn-crown', title: 'Vương Miện Rạng Đông', icon: '👑', position: 'head', set: 'spellweaver', rarity: 'legendary', stat: 'cha' },

  { id: 'copper-pendant', title: 'Mặt Dây Đồng', icon: '🔶', position: 'neck', set: 'spellweaver', rarity: 'common', stat: 'spi' },
  { id: 'moon-beads', title: 'Chuỗi hạt Nguyệt Quang', icon: '📿', position: 'neck', set: 'spellweaver', rarity: 'uncommon', stat: 'spi' },
  { id: 'stone-heart', title: 'Dây chuyền Tim Đá', icon: '💎', position: 'neck', set: 'frontline', rarity: 'rare', stat: 'vit' },
  { id: 'ink-amulet', title: 'Bùa Mực Tím', icon: '🪬', position: 'neck', set: 'spellweaver', rarity: 'very-rare', stat: 'spi' },
  { id: 'tide-pendant', title: 'Dây Chuyền Ngàn Triều', icon: '🌊', position: 'neck', set: 'spellweaver', rarity: 'legendary', stat: 'spi' },

  { id: 'quilted-vest', title: 'Áo Chần Cổ Thấp', icon: '🧥', position: 'body', set: 'frontline', rarity: 'common', stat: 'vit' },
  { id: 'feather-cloak', title: 'Áo choàng Lông Gió', icon: '🪶', position: 'body', set: 'spellweaver', rarity: 'uncommon', stat: 'dex' },
  { id: 'reef-coat', title: 'Áo Giáp Rạn Đỏ', icon: '🐚', position: 'body', set: 'frontline', rarity: 'rare', stat: 'vit' },
  { id: 'mirror-mail', title: 'Giáp Xích Ngân Kính', icon: '⛓️', position: 'body', set: 'frontline', rarity: 'very-rare', stat: 'str' },
  { id: 'star-mantle', title: 'Áo Choàng Sao Băng', icon: '🌠', position: 'body', set: 'frontline', rarity: 'legendary', stat: 'vit' },

  { id: 'notebook', title: 'Sổ tay học giả', icon: '📓', position: 'held', set: 'spellweaver', rarity: 'common', stat: 'int', cost: 25 },
  { id: 'storm-compass', title: 'La bàn Tầm Sét', icon: '🧭', position: 'held', set: 'spellweaver', rarity: 'uncommon', stat: 'int' },
  { id: 'ash-blade', title: 'Đoản Kiếm Tro', icon: '🗡️', position: 'held', set: 'frontline', rarity: 'rare', stat: 'str' },
  { id: 'quiet-flute', title: 'Sáo Gió Lặng', icon: '🎵', position: 'held', set: 'spellweaver', rarity: 'very-rare', stat: 'cha' },
  { id: 'sky-codex', title: 'Cổ Thư Thiên Không', icon: '📖', position: 'held', set: 'spellweaver', rarity: 'legendary', stat: 'int' },

  { id: 'gloves', title: 'Găng tay tập luyện', icon: '🥊', position: 'hands', set: 'frontline', rarity: 'common', stat: 'str', cost: 25 },
  { id: 'iron-grip', title: 'Găng tay Hắc Thiết', icon: '🥊', position: 'hands', set: 'frontline', rarity: 'uncommon', stat: 'str' },
  { id: 'silk-bindings', title: 'Băng Tay Tơ Xám', icon: '🧵', position: 'hands', set: 'spellweaver', rarity: 'rare', stat: 'dex' },
  { id: 'ember-gauntlets', title: 'Găng Giáp Than Hồng', icon: '🔥', position: 'hands', set: 'frontline', rarity: 'very-rare', stat: 'str' },
  { id: 'titan-knuckles', title: 'Bao Tay Cự Tượng', icon: '🗿', position: 'hands', set: 'frontline', rarity: 'legendary', stat: 'str' },

  { id: 'boots', title: 'Giày lướt gió', icon: '🥾', position: 'feet', set: 'spellweaver', rarity: 'common', stat: 'dex', cost: 25 },
  { id: 'reed-sandals', title: 'Dép Sậy Ven Sông', icon: '🌾', position: 'feet', set: 'spellweaver', rarity: 'uncommon', stat: 'dex' },
  { id: 'ravine-boots', title: 'Bốt Leo Khe Đá', icon: '🥾', position: 'feet', set: 'frontline', rarity: 'rare', stat: 'vit' },
  { id: 'moon-soles', title: 'Giày Đạp Ánh Trăng', icon: '🌙', position: 'feet', set: 'spellweaver', rarity: 'very-rare', stat: 'dex' },
  { id: 'comet-greaves', title: 'Ủng Mũi Sao Chổi', icon: '☄️', position: 'feet', set: 'spellweaver', rarity: 'legendary', stat: 'dex' },

  { id: 'linen-hood', title: 'Mũ Trùm Thêu Chữ', icon: '🧵', position: 'head', set: 'spellweaver', rarity: 'common', stat: 'int' },
  { id: 'padded-helm', title: 'Mũ Da Lót Nệm', icon: '🪖', position: 'head', set: 'frontline', rarity: 'uncommon', stat: 'vit' },
  { id: 'bastion-helm', title: 'Mũ Trụ Thành Đồng', icon: '🪖', position: 'head', set: 'frontline', rarity: 'rare', stat: 'vit' },
  { id: 'blacksteel-visor', title: 'Mặt Nạ Giáp Đen', icon: '🛡️', position: 'head', set: 'frontline', rarity: 'very-rare', stat: 'vit' },
  { id: 'titan-helm', title: 'Mũ Trụ Cự Tượng', icon: '🗿', position: 'head', set: 'frontline', rarity: 'legendary', stat: 'vit' },

  { id: 'lacquer-charm', title: 'Bùa Bình An Gỗ Sơn', icon: '🪬', position: 'neck', set: 'frontline', rarity: 'common', stat: 'spi' },
  { id: 'oak-shield-pendant', title: 'Mặt Dây Khiên Sồi', icon: '🛡️', position: 'neck', set: 'frontline', rarity: 'uncommon', stat: 'cha' },
  { id: 'incense-beads', title: 'Chuỗi Hạt Trầm', icon: '📿', position: 'neck', set: 'spellweaver', rarity: 'rare', stat: 'spi' },
  { id: 'wild-tusk-charm', title: 'Bùa Nanh Thú', icon: '🦷', position: 'neck', set: 'frontline', rarity: 'very-rare', stat: 'cha' },
  { id: 'mountain-crest', title: 'Huy Hiệu Sơn Thành', icon: '🏔️', position: 'neck', set: 'frontline', rarity: 'legendary', stat: 'cha' },

  { id: 'light-cloak', title: 'Áo Choàng Vải Mỏng', icon: '🧥', position: 'body', set: 'spellweaver', rarity: 'common', stat: 'dex' },
  { id: 'stud-leather', title: 'Áo Da Nạm Đinh', icon: '🛡️', position: 'body', set: 'frontline', rarity: 'uncommon', stat: 'vit' },
  { id: 'silk-travel-coat', title: 'Áo Lụa Du Hành', icon: '🧥', position: 'body', set: 'spellweaver', rarity: 'rare', stat: 'dex' },
  { id: 'nightwind-cloak', title: 'Áo Choàng Gió Đêm', icon: '🪶', position: 'body', set: 'spellweaver', rarity: 'very-rare', stat: 'dex' },
  { id: 'runeweave-robes', title: 'Pháp Bào Dệt Cổ Tự', icon: '🧥', position: 'body', set: 'spellweaver', rarity: 'legendary', stat: 'int' },

  { id: 'training-sword', title: 'Kiếm Gỗ Tập Luyện', icon: '🗡️', position: 'held', set: 'frontline', rarity: 'common', stat: 'str' },
  { id: 'oak-shield', title: 'Khiên Sồi Bọc Sắt', icon: '🛡️', position: 'held', set: 'frontline', rarity: 'uncommon', stat: 'vit' },
  { id: 'crystal-staff', title: 'Trượng Đầu Thạch Anh', icon: '🔮', position: 'held', set: 'spellweaver', rarity: 'rare', stat: 'int' },
  { id: 'forge-hammer', title: 'Chiến Chùy Lò Đỏ', icon: '🔨', position: 'held', set: 'frontline', rarity: 'very-rare', stat: 'str' },
  { id: 'mountain-shield', title: 'Đại Khiên Sơn Thành', icon: '🛡️', position: 'held', set: 'frontline', rarity: 'legendary', stat: 'vit' },

  { id: 'fingerless-wraps', title: 'Găng Hở Ngón', icon: '🧤', position: 'hands', set: 'spellweaver', rarity: 'common', stat: 'dex' },
  { id: 'thin-gloves', title: 'Găng Da Mỏng', icon: '🧤', position: 'hands', set: 'spellweaver', rarity: 'uncommon', stat: 'dex' },
  { id: 'bronze-bracers', title: 'Giáp Tay Đồng', icon: '🛡️', position: 'hands', set: 'frontline', rarity: 'rare', stat: 'str' },
  { id: 'sigil-gloves', title: 'Găng Thêu Phù Văn', icon: '🪡', position: 'hands', set: 'spellweaver', rarity: 'very-rare', stat: 'int' },
  { id: 'starline-gloves', title: 'Găng Dẫn Tinh Quang', icon: '✨', position: 'hands', set: 'spellweaver', rarity: 'legendary', stat: 'int' },

  { id: 'corded-boots', title: 'Ủng Da Buộc Dây', icon: '🥾', position: 'feet', set: 'frontline', rarity: 'common', stat: 'vit' },
  { id: 'reinforced-boots', title: 'Bốt Đế Gia Cố', icon: '🥾', position: 'feet', set: 'frontline', rarity: 'uncommon', stat: 'vit' },
  { id: 'snowstep-shoes', title: 'Giày Lướt Tuyết', icon: '❄️', position: 'feet', set: 'spellweaver', rarity: 'rare', stat: 'dex' },
  { id: 'iron-heel-boots', title: 'Ủng Gót Sắt', icon: '🥾', position: 'feet', set: 'frontline', rarity: 'very-rare', stat: 'vit' },
  { id: 'titan-sabatons', title: 'Giày Giáp Cự Tượng', icon: '🗿', position: 'feet', set: 'frontline', rarity: 'legendary', stat: 'vit' },

  { id: 'copper-bangle', title: 'Vòng Tay Đồng Khắc Dấu', icon: '🔶', position: 'wrist', set: 'frontline', rarity: 'common', stat: 'cha' },
  { id: 'sentinel-bangle', title: 'Vòng Tay Vệ Binh', icon: '🛡️', position: 'wrist', set: 'frontline', rarity: 'uncommon', stat: 'cha' },
  { id: 'red-jade-bangle', title: 'Vòng Tay Ngọc Đỏ', icon: '🔴', position: 'wrist', set: 'frontline', rarity: 'rare', stat: 'cha' },
  { id: 'ironcrest-bangle', title: 'Vòng Tay Huy Hiệu Hắc Thiết', icon: '⚜️', position: 'wrist', set: 'frontline', rarity: 'very-rare', stat: 'cha' },
  { id: 'kingsguard-bangle', title: 'Vòng Tay Cấm Vệ', icon: '👑', position: 'wrist', set: 'frontline', rarity: 'legendary', stat: 'cha' },

  { id: 'wood-bead-bracelet', title: 'Vòng Tay Hạt Gỗ', icon: '📿', position: 'wrist', set: 'spellweaver', rarity: 'common', stat: 'spi' },
  { id: 'woven-charm-bracelet', title: 'Vòng Tay Chỉ Thêu', icon: '🧵', position: 'wrist', set: 'spellweaver', rarity: 'uncommon', stat: 'cha' },
  { id: 'silver-bead-bracelet', title: 'Vòng Tay Hạt Bạc', icon: '📿', position: 'wrist', set: 'spellweaver', rarity: 'rare', stat: 'spi' },
  { id: 'violet-stone-bracelet', title: 'Vòng Tay Thạch Tím', icon: '💠', position: 'wrist', set: 'spellweaver', rarity: 'very-rare', stat: 'spi' },
  { id: 'moon-jade-bracelet', title: 'Vòng Tay Ngọc Trăng', icon: '🌙', position: 'wrist', set: 'spellweaver', rarity: 'legendary', stat: 'spi' },
].map((item) => ({ ...item, boost: boostByRarity[item.rarity] }));

export const items = equipment.filter(({ cost }) => cost !== undefined);
