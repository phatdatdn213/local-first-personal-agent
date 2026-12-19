import {
  activeTitle, apply, archiveCharacter, beginWeeklyBattle, bossAllowance, bossEggDropChance, bossEggForWeek, bossForWeek,
  bosses, careerTrialPets, chestTiers, claimWeeklyWin, claimWork, classes, companion, consumePotion,
  emptyProgress, guardGold, items, levelUpPoints, localDay, openBattle, openCareerTrial, opponentTrials,
  potions, profile, promotionLevels, restoreProgress, selectedCareer, settleMerchantSpend, shopPrice,
  sharedBossContext, stats, vocationName, weeklyEncounter, weeklyPath, weeklyStage, weeklyStock, workRewardLabel, workRewards, workStatus,
} from './game.js';
import { api } from '../js/api.js';
import { size, tileNames, tileSymbols, tileTypes } from './board.js';
import { bigSpendOdds, careerBases, careerBranches, careerSkills, coinTossPrice, druidFormNames, holyPowerLimit, merchantSupplies, petSkillForCareer } from './career.js';
import { equipment, equipmentGroups, equipmentPositions, equipmentSets, hatchRanks, rarities } from './equipment.js';
import { ailmentNames, bossStunChances, bossWardRound, enemySkillPreview, puzzlePath, puzzleSkillEffect, stunChance } from './puzzle-skills.js';
import {
  advancePuzzle, attemptCapture, canCapture, captureChance, captureHpLimit, castPuzzle, chooseMove,
  drinkPuzzlePotion, enemyPuzzle, enemySkillChoice, pressureFromCha, puzzleDodgeChance, puzzleMaxHp,
  pushPuzzle, pushSeconds, resolveMerchantOffer, skillOptions, skillSeconds, startPuzzle, roundCounters, visibleAilments,
} from './puzzle.js';

import { careerPortrait } from './portraits.js';
import { battleEffects, impactEffect, replayImpacts } from './battle-effects.js';

const comboFrameMs = 360;
const impactFrameMs = 1400;
const finalEffectMs = 1800;
const storageKey = 'tro-li-life-journey-v1';
const rosterKey = `${storageKey}:characters`;
const defaultCharacter = { id: 'original', name: 'Nhà phiêu lưu' };
const character = document.querySelector('#character');
const content = document.querySelector('#panel');
const notice = document.querySelector('#notice');
const dialog = document.querySelector('#confirm');
const titleDialog = document.querySelector('#title-picker');
const titleSelect = document.querySelector('#title-select');
const characterDialog = document.querySelector('#character-dialog');
const characterName = document.querySelector('#character-name');
const statHelp = document.querySelector('#stat-help');
const tabs = [...document.querySelectorAll('.tabs button')];
const workCategory = document.querySelector('#work-category');
const rewardOptions = Object.entries(workRewards).map(([category, reward]) => ({
  category, label: `${reward.title} · ${workRewardLabel(category)}`,
}));
for (const { category, label } of rewardOptions) workCategory.add(new Option(label, category));
let roster = readRoster();
let activeCharacterId = roster.active;
let progress = readProgress();
let panel = 'quests';
let pending;
let battle;
let battleStarted = false;
let settlingBattle = false;
let battleJournalSize;
let clock;
let animation;
let actorEffects;
let impactPlayback;
let choosingMachineRow = false;
let lastTick = performance.now();
let displayedWeek;
let displayedDay;
let persistent = true;
let work;
let workMessage = 'Đang đọc công việc và lịch trên máy…';
let requestRevision = 0;
let claiming = false;
let careerSelection = { baseId: 'scholar', branchId: 'thunder', choiceId: 'conduit', level: 120, opponentId: 'mirror', trialPetId: 'equipped', trialPetRank: 2 };
let weeklyMimic;
let selectedStat;
let editingCharacter;

const escapeText = (value) => String(value).replace(/[&<>"']/g, (character) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]);

async function workSnapshot() {
  const snapshot = await api('/life-journey/work', { omitSession: true, cache: 'no-store' });
  if (snapshot?.day !== localDay() || typeof snapshot.complete_snapshot !== 'boolean' ||
      !Array.isArray(snapshot.items) || snapshot.items.length > 60 ||
      snapshot.items.some(({ key, title, kind, ready, required }) =>
        !/^(todo|calendar):[1-9]\d{0,15}$/.test(key) || !['todo', 'calendar'].includes(kind) ||
        !key.startsWith(kind + ':') || typeof title !== 'string' || [...title].length > 180 ||
        typeof ready !== 'boolean' || typeof required !== 'boolean')) throw new Error('work_snapshot_invalid');
  return snapshot;
}

function workFailure(error) {
  return error?.status === 401 || error?.status === 403
    ? 'Hãy kết nối trong Trợ lý cá nhân rồi mở lại Hành trình.'
    : 'Chưa đọc được danh sách hôm nay. Thử bấm Làm mới.';
}

async function loadWork() {
  const revision = ++requestRevision;
  work = undefined;
  workMessage = 'Đang đọc công việc và lịch trên máy…';
  if (panel === 'quests') render();
  try {
    const snapshot = await workSnapshot();
    if (revision !== requestRevision) return;
    work = snapshot;
    workMessage = '';
  } catch (error) {
    if (revision !== requestRevision) return;
    workMessage = workFailure(error);
  }
  if (panel === 'quests') render();
}

const sprites = {
  hero: ['.....aaa.....','....abbaa....','...abbbbaa...','...acddcaa...','...addeeda...','....aaaaa....','..faaffaa.f..','.ffabbbafafa.','.faabbbbaafa.','..aabbbbaa...','...agagaa....','...aa.aa.....'],
  librarian: ['..a.......a..','..aaa...aaa..','..abaaaaaba..','..abbababba..','.aabccbccbaa.','aabbcdbdcbbaa','aabbabbabbbaa','.aabbeeebbaa.','..aabbbbbaa..','...aabbbaa...','...aa...aa...','..ad.....da..'],
  guardian: ['....aaaaa....','...aabbbba...','...abdbdba...','...abbbbaa...','.aaaabbbaaaa.','abbaaabbabbaa','abbbbbbbabbba','abbbbcbbabbba','.aababbbaa.a.','...abbaaba...','...abbaaba...','..aaaa.aaaa..'],
  hunter: ['...a.....a...','...aa...aa...','...abaaaaba..','...abbbbbba..','..abdbbbdba..','..abbbbbbaa..','.aabcccccaa..','..aaaadaa....','..abbbbbba...','.abbbbbbbba..','..aabbbaa....','...aa.aa.....'],
};

function sprite(id, appearance) {
  const rows = appearance?.rows ?? sprites[id];
  const look = appearance ? ` look-${appearance.look}` : '';
  return `<span class="sprite sprite-${id}${look}" aria-hidden="true">${[...rows.join('')].map((pixel) => `<i class="px-${pixel === '.' ? 'empty' : pixel}"></i>`).join('')}</span>`;
}

function readRoster() {
  const fallback = { active: defaultCharacter.id, characters: [defaultCharacter], archives: [] };
  try {
    const saved = JSON.parse(localStorage.getItem(rosterKey));
    if (!Array.isArray(saved?.characters)) return fallback;
    const characters = saved.characters.filter((entry) => entry &&
      (entry.id === defaultCharacter.id || (typeof entry.id === 'string' && /^[0-9a-f-]{36}$/.test(entry.id))) &&
      typeof entry.name === 'string' && entry.name.trim() && entry.name.length <= 24);
    if (!characters.length) return fallback;
    const active = characters.some(({ id }) => id === saved.active) ? saved.active : characters[0].id;
    const archives = Array.isArray(saved.archives) ? saved.archives : [];
    return { characters, active, archives };
  } catch {
    return fallback;
  }
}

function characterStorageKey(id = activeCharacterId) {
  return id === defaultCharacter.id ? storageKey : `${storageKey}:character:${id}`;
}

function characterLocked() {
  return !persistent || claiming || settlingBattle || battle?.outcome === 'active';
}

function saveRoster(next) {
  try {
    localStorage.setItem(rosterKey, JSON.stringify(next));
    roster = next;
    return true;
  } catch {
    notice.textContent = 'Trình duyệt đang chặn lưu danh sách nhân vật.';
    return false;
  }
}

function showCharacter(id) {
  activeCharacterId = id;
  progress = readProgress();
  clearBattle();
  weeklyMimic = null;
  render();
  character.querySelector('.character-switch summary')?.focus();
}

function activateCharacter(id, name) {
  if (characterLocked()) return false;
  const latest = readRoster();
  const selection = name ? { id, name } : latest.characters.find((entry) => entry.id === id);
  if (!selection) return false;
  const next = { ...latest, active: id, characters: name ? [...latest.characters, selection] : latest.characters };
  if (!saveRoster(next)) return false;
  showCharacter(id);
  notice.textContent = name ? `Đã tạo nhân vật ${selection.name}.` : `Đang chơi ${selection.name}.`;
  return true;
}

function renameCharacter(id, name) {
  if (characterLocked() || id !== activeCharacterId) return false;
  const latest = readRoster();
  if (!latest.characters.some((entry) => entry.id === id)) return false;
  const characters = latest.characters.map((entry) => entry.id === id ? { id, name } : entry);
  if (!saveRoster({ ...latest, characters })) return false;
  render();
  notice.textContent = `Đã đổi tên thành ${name}.`;
  character.querySelector('.character-switch summary')?.focus();
  return true;
}

function deleteCharacter(id) {
  if (characterLocked() || id !== activeCharacterId) return;
  const latest = readRoster();
  const selected = latest.characters.find((entry) => entry.id === id);
  const characters = latest.characters.filter((entry) => entry.id !== id);
  if (!selected || !characters.length) return;
  const archive = archiveCharacter(readProgress());
  const next = { ...latest, active: characters[0].id, characters, archives: [...latest.archives, archive] };
  if (!saveRoster(next)) return;
  try {
    localStorage.removeItem(characterStorageKey(id));
  } catch {
    notice.textContent = 'Đã bỏ nhân vật khỏi danh sách. Trình duyệt chưa xóa được dữ liệu cũ.';
    showCharacter(next.active);
    return;
  }
  showCharacter(next.active);
  notice.textContent = `Đã xóa ${selected.name}.`;
}

function readCharacterJournal(id) {
  try {
    return restoreProgress(JSON.parse(localStorage.getItem(characterStorageKey(id))));
  } catch {
    return emptyProgress();
  }
}

function readProgress() {
  const latest = readRoster();
  const current = readCharacterJournal(activeCharacterId);
  const others = latest.characters.filter(({ id }) => id !== activeCharacterId)
    .map(({ id }) => readCharacterJournal(id));
  others.push(...latest.archives.map((archive) => restoreProgress([archive])));
  return sharedBossContext(current, others, undefined, latest.characters.findIndex(({ id }) => id === activeCharacterId));
}

function saveProgress() {
  if (!readRoster().characters.some(({ id }) => id === activeCharacterId)) return;
  try {
    localStorage.setItem(characterStorageKey(), JSON.stringify([...progress.log].reverse()));
  } catch {
    persistent = false;
    document.querySelector('footer span').textContent = 'Trình duyệt đang chặn lưu. Tiến độ chỉ giữ trong tab này.';
  }
}

function heading(title, description) {
  return `<div class="section-head"><h2>${title}</h2><p>${description}</p></div>`;
}

function row(icon, title, description, extras, action) {
  return `<article class="card"><div class="card-icon" aria-hidden="true">${icon}</div><div class="card-body"><h3>${title}</h3><p>${description}</p>${extras}</div>${action}</article>`;
}

function renderQuests() {
  displayedDay = localDay();
  const navigation = '<div class="battle-buttons"><a class="text-button" href="/dashboard">Mở Trợ lý cá nhân</a><button class="secondary" data-refresh-work>Làm mới</button></div>';
  if (!work || work.day !== displayedDay) return heading('Nhiệm vụ hôm nay', workMessage) + navigation;
  const today = workStatus(progress, work);
  const { bonus } = bossAllowance(progress, weeklyEncounter().week);
  const note = !work.complete_snapshot ? 'Danh sách vượt giới hạn hiển thị. Chưa tính lượt thưởng từ danh sách này.' :
    bonus ? 'Tuần này đã mở thêm 1 lượt.' : 'Hoàn tất và nhận thưởng các việc đến hạn và lịch nội bộ hôm nay để mở thêm 1 lượt tuần.';
  const rewardGuide = `<details class="reward-guide">
    <summary>Phần thưởng khi hoàn thành · Công việc ${workRewardLabel('work')}</summary>
    <p>Chọn nhóm khi nhận thưởng.</p>
    <ul>${rewardOptions.map(({ label }) => `<li>${escapeText(label)}</li>`).join('')}</ul>
  </details>`;
  const claimedRewards = new Map(progress.log.filter(({ action }) => action === 'work_reward')
    .map((entry) => [entry.id, entry]));
  const cards = work.items.map((item) => {
    const calendar = item.kind === 'calendar';
    const claimed = Object.hasOwn(progress.claims, item.key) || Object.hasOwn(progress.sharedClaims ?? {}, item.key);
    const description = `${calendar ? 'Lịch nội bộ' : 'Todo'} · ${item.required ? 'Tính mục tiêu hôm nay' : 'Thưởng thêm'}`;
    const action = claimed ? `<span class="done">✓ ${Object.hasOwn(progress.claims, item.key) ? 'Đã nhận' : 'Đã nhận cho nhân vật khác'}</span>` :
      item.ready ? `<button class="primary" data-action="work_reward" data-id="${item.key}">${calendar ? 'Xác nhận buổi lịch' : 'Nhận thưởng'}</button>` :
        `<span class="done">${calendar ? 'Chưa kết thúc' : 'Chưa hoàn thành trong Trợ lý'}</span>`;
    const receipt = claimedRewards.get(item.key);
    const reward = receipt
      ? `<p>Đã nhận ${workRewardLabel(receipt.category, receipt)}</p>`
      : '';
    return row(calendar ? '◷' : '✓', escapeText(item.title), description, reward, action);
  }).join('');
  return heading('Nhiệm vụ hôm nay', `${today.completed}/${today.total} việc trong mục tiêu · ${note}`) + navigation +
    (cards ? `${rewardGuide}<div class="cards">${cards}</div>` : '<p class="empty">Hôm nay chưa có Todo đến hạn, Todo vừa hoàn thành hoặc lịch nội bộ.</p>');
}

function renderShop() {
  const hero = profile(progress);
  const { week, range } = weeklyEncounter(undefined, progress);
  displayedWeek = week;
  const blocked = battle?.outcome === 'active';
  const buyButton = (action, item) => `<button class="secondary" data-action="${action}" data-id="${item.id}" data-week="${week}" ${hero.gold < item.price || blocked ? 'disabled' : ''}>${hero.gold < item.price ? 'Chưa đủ vàng' : 'Mua'}</button>`;
  const withPrice = (item) => ({ ...item, price: shopPrice(progress, item, true) });
  const cards = weeklyStock(week).map(withPrice).map((item) => {
    const owned = progress.owned.includes(item.id);
    const action = owned ? '<span class="done">✓ Đã sở hữu</span>' :
      buyButton('buy_weekly', item);
    return row(item.icon, item.title, `${equipmentPositions[item.position].title} · ${equipmentSets[item.set].title} · +${item.boost} ${item.stat.toUpperCase()}`,
      `<div class="chips">${rarityChip(item.rarity)}<span class="chip gold">${item.price} vàng</span></div>`, action);
  }).join('');
  const supplies = potions.map(withPrice).map((item) => row('🧪', item.title, `Hồi tối đa ${item.heal} HP · Trong túi ${progress.potions[item.id] ?? 0}`,
    `<div class="chips"><span class="chip gold">${item.price} vàng</span></div>`, buyButton('buy_potion', item))).join('');
  const resale = equipment.filter(({ id }) => progress.owned.includes(id)).map((item) =>
    row(item.icon, item.title, `+${shopPrice(progress, item, false)} vàng`, rarityChip(item.rarity),
      `<button class="secondary" data-action="sell_gear" data-id="${item.id}" ${blocked ? 'disabled' : ''}>Bán</button>`)).join('');
  const merchant = progress.careerBranch === 'merchant' ? '<p>Mặc Cả · Giảm 10% giá mua · Tăng 10% giá bán cơ sở.</p>' : '';
  return heading('Cửa hàng tuần', `${range} · Bạn có ${hero.gold} vàng`) + merchant + `<div class="cards">${cards}</div>` +
    heading('Đồ tiêu thụ', 'Mỗi trận dùng tối đa một bình máu.') + `<div class="cards">${supplies}</div>` + (resale ? heading('Bán trang bị', 'Đồ đang mặc sẽ được tháo khi bán.') + `<div class="cards">${resale}</div>` : '');
}

function rarityChip(rarity) {
  return `<span class="chip rarity-${rarity}">${rarities[rarity]}</span>`;
}

function renderCompanions(activeBattle) {
  const collection = Object.keys(progress.companions).map((id) => companion(progress, id));
  const eggs = collection.filter(({ rank }) => rank === null);
  const pets = collection.filter(({ skill }) => skill);
  const copies = new Map();
  for (const pet of pets) {
    const variant = `${pet.guard.id}:${pet.rank}`;
    const group = copies.get(variant) ?? [];
    group.push(pet.id);
    copies.set(variant, group);
  }
  const petName = ({ guard, rank, id }) => {
    const group = copies.get(`${guard.id}:${rank}`);
    return group.length > 1 ? `${guard.title} · #${group.indexOf(id) + 1}` : guard.title;
  };
  const equipped = pets.find(({ id }) => id === progress.petId);
  const odds = hatchRanks.map(({ rarity, chance }) => `${rarities[rarity]} ${chance}%`).join(' · ');
  const options = pets.map((pet) =>
    `<option value="${pet.id}" ${pet.id === progress.petId ? 'selected' : ''}>${petName(pet)} · ${rarities[pet.rarity]} · +${pet.boost} ${pet.stat.toUpperCase()}</option>`).join('');
  return `<section class="equipment-group"><h3>Pet đồng hành</h3>
    <div class="equipment-slots"><label class="equipment-slot gear-slot"><span>🐾 Pet</span>
    <select data-equip-pet ${activeBattle || !pets.length ? 'disabled' : ''}><option value="">Trống</option>${options}</select>
    ${equipped ? rarityChip(equipped.rarity) : ''}</label></div>
    <h3>Trứng pet</h3><details><summary>Tỉ lệ nở theo hạng</summary><p>${odds}</p></details>
    ${eggs.length ? `<div class="cards">${eggs.map(({ id, guard, source }) => row('🥚', `Trứng · ${guard.title}`,
      source === 'boss' ? 'Rơi từ Boss tuần. Mở để nhận pet cùng loài.' : 'Mở để nhận pet cùng loài.', '',
      `<button class="primary" data-action="hatch_pet" data-id="${id}" ${activeBattle ? 'disabled' : ''}>Mở trứng</button>`)).join('')}</div>` :
      '<p>Thu phục lính trong chặng Boss tuần để nhận trứng.</p>'}
    ${pets.length ? `<h3>Pet đã nở</h3><div class="cards">${pets.map((pet) => {
      const { id, rarity, stat, boost, skill } = pet;
      const equipped = id === progress.petId;
      return row('🐾', petName(pet), `Nội tại +${boost} ${stat.toUpperCase()} khi mang · ${skill.name.split(' · ')[0]} (${skill.cost} Sấm) · ${skill.description}`,
        rarityChip(rarity) + (equipped ? '<span class="done">✓ Đang đồng hành</span>' : ''),
        `<button class="secondary" data-action="equip_pet" data-id="${equipped ? '' : id}" ${activeBattle ? 'disabled' : ''}>${equipped ? 'Tháo pet' : 'Mang pet'}</button>`);
    }).join('')}</div>` : ''}
    </section>`;
}

function renderEquipment() {
  const owned = equipment.filter(({ id }) => progress.owned.includes(id)).map((item) =>
    progress.legacyGear.includes(item.id) ? { ...item, boost: items.find(({ id }) => id === item.id).boost } : item);
  const activeBattle = battle?.outcome === 'active';
  const renderSlot = ([position, { title, icon }]) => {
    const current = progress.equipped[position];
    const equipped = owned.find(({ id }) => id === current);
    const available = owned.filter((item) => item.position === position);
    const options = available.map((item) =>
      `<option value="${item.id}" ${item.id === current ? 'selected' : ''}>${item.title} · ${equipmentSets[item.set].title} · ${rarities[item.rarity]} · +${item.boost} ${item.stat.toUpperCase()}</option>`).join('');
    return `<label class="equipment-slot gear-slot"><span><span aria-hidden="true">${icon}</span> ${title}</span>
      <select data-equip-position="${position}" ${activeBattle || !available.length ? 'disabled' : ''}>
        <option value="">Trống</option>${options}</select>${equipped ? rarityChip(equipped.rarity) : ''}</label>`;
  };
  const slots = Object.entries(equipmentGroups).map(([group, title]) => {
    const entries = Object.entries(equipmentPositions).filter(([, slot]) => slot.group === group).map(renderSlot).join('');
    return `<section class="equipment-group"><h3>${title}</h3><div class="equipment-slots">${entries}</div></section>`;
  }).join('');
  const pack = Object.entries(equipmentGroups).map(([group, title]) => {
    const list = owned.filter((item) => equipmentPositions[item.position].group === group).map((item) =>
      row(item.icon, item.title, `${equipmentPositions[item.position].title} · ${equipmentSets[item.set].title} · +${item.boost} ${item.stat.toUpperCase()}`, rarityChip(item.rarity),
        progress.equipped[item.position] === item.id ? '<span class="done">✓ Đang dùng</span>' : '<span>Trong túi</span>')).join('');
    return list ? `<section class="equipment-group"><h3>${title}</h3><div class="cards">${list}</div></section>` : '';
  }).join('');
  const catalog = Object.entries(rarities).map(([rarity, label]) => {
    const entries = equipment.filter((item) => item.rarity === rarity);
    const sets = Object.entries(equipmentSets).map(([set, { title, description }]) => {
      const list = entries.filter((item) => item.set === set).map((item) => `<li><strong>${item.title}</strong>
        <span>${equipmentPositions[item.position].title} · +${item.boost} ${item.stat.toUpperCase()}</span></li>`).join('');
      return `<section class="gear-set"><h3>${title}</h3><p>${description}</p><ul class="collection">${list}</ul></section>`;
    }).join('');
    return `<details class="gear-catalog"><summary>${label} · ${entries.length} món</summary><div class="gear-set-grid">${sets}</div></details>`;
  }).join('');
  const hint = activeBattle ? 'Rời trận để đổi trang bị.' : 'Mỗi vị trí dùng một món. Chỉ món đang dùng mới cộng chỉ số.';
  return heading('Trang bị', hint) + slots + renderCompanions(activeBattle) +
    heading('Túi đồ', `${owned.length} món`) + (pack || '<p class="empty">Chưa có trang bị. Mua ở Cửa hàng hoặc mở rương boss để nhận.</p>') +
    heading('Danh mục trang bị', `${equipment.length} món`) + catalog;
}

function renderCareerTrial() {
  const { baseId, branchId, choiceId, level, opponentId, trialPetId, trialPetRank } = careerSelection;
  const bases = careerBases.map((base) => ({ id: base.id, title: `${base.title} · ${base.stat.toUpperCase()}` }));
  const branches = careerBranches.filter(({ base }) => base === baseId);
  const branch = branches.find(({ id }) => id === branchId);
  const setup = openCareerTrial(progress, careerSelection);
  const { mimic, mimicOptions = [] } = setup.career;
  const petSkill = petSkillForCareer(setup.pet?.skill, setup.career);
  const petOptions = [{ id: 'equipped', title: 'Pet đang mang' }, { id: 'none', title: 'Không mang pet' },
    ...careerTrialPets.map(({ id, title }) => ({ id, title: `Pet mẫu · ${title}` }))];
  const inBattle = battle?.outcome === 'active';
  const select = (field, label, options, value) => `<label class="equipment-slot">${label}<select data-career-field="${field}" ${inBattle ? 'disabled' : ''}>
    ${options.map(({ id, title }) => `<option value="${id}" ${id === value ? 'selected' : ''}>${title}</option>`).join('')}</select></label>`;
  return `<section class="career-trial">${heading('Cây chức nghiệp · Trận thử', 'Chọn cấp, nhánh và đối thủ để thử ngay trên bàn 5×5. Trận thử không dùng lượt tuần hoặc phát thưởng.')}
    <div class="equipment-slots">${select('baseId', 'Nghề cấp 10', bases, baseId)}
    ${select('level', 'Mốc cấp', promotionLevels.map((id) => ({ id, title: `Cấp ${id}` })), level)}
    ${level >= 30 ? select('branchId', 'Nhánh cấp 30', branches, branchId) : ''}
    ${level >= 60 ? select('choiceId', 'Nâng cấp 60', branch.choices, choiceId) : ''}
    ${select('opponentId', 'Đối thủ', opponentTrials.map(({ id, label }) => ({ id, title: label })), opponentId)}
    ${mimic ? select('mimicSkillId', 'Chiêu sao chép', mimicOptions.map(({ id, name, cost }) => ({
      id, title: `${name} · ${cost} Sấm gốc`,
    })), mimic.id) : ''}
    ${select('trialPetId', 'Pet trong trận thử', petOptions, trialPetId)}
    ${careerTrialPets.some(({ id }) => id === trialPetId) ? select('trialPetRank', 'Hạng pet mẫu',
      hatchRanks.map(({ rarity }, id) => ({ id, title: rarities[rarity] })), trialPetRank) : ''}</div>
    ${mimic ? `<p>Bản sao ${mimic.name} · ${mimic.description}</p>` : ''}
    <div class="career-preview-portrait">${sprite('hero', careerPortrait(setup.career))}
    <p><strong>${setup.vocation}</strong><br>Chỉ số trận thử · ${Object.keys(stats).map((stat) => `${stat.toUpperCase()} ${setup.attributes[stat]}`).join(' · ')} · ${puzzleMaxHp(setup.attributes.vit)} HP</p></div>
    <ul class="combat-skills">${[...careerSkills(setup.career), ...(petSkill ? [{ ...petSkill,
      description: `+${setup.pet.boost} ${setup.pet.stat.toUpperCase()} khi mang. ${petSkill.description}` }] : [])].map(({ name, cost, description, gold, unavailable }) =>
      `<li><div><strong>${name}</strong><small>${description}</small></div><span>${unavailable ? 'Chưa có bản sao' : gold ? `${gold} Vàng` : cost ? `${cost} Sấm` : 'Nội tại'}</span></li>`).join('')}</ul>
    <button class="primary" data-action="career_trial" ${inBattle ? 'disabled' : ''}>Bắt đầu trận thử nghề</button>
    </section>`;
}

function careerNext(progress) {
  const career = selectedCareer(progress);
  if (!career) return { level: 10, action: 'career_base' };
  if (!career.branch) return { level: 30, action: 'career_branch' };
  if (!career.choice) return { level: 60, action: 'career_choice' };
  if (!progress.careerUltimate) return { level: 120, action: 'career_ultimate' };
  return null;
}

function renderClasses() {
  const career = selectedCareer(progress);
  const hero = profile(progress);
  const next = careerNext(progress);
  const blocked = battle?.outcome === 'active';
  const legacy = classes.find(({ id }) => id === progress.classId);
  const currentSkills = career ? careerSkills(career) : legacy ? puzzlePath(legacy).slice(0, progress.rank) : [];
  const list = currentSkills.map(({ name, cost, description }) =>
    `<li><div><strong>${name}</strong><small>${description}</small></div><span>${cost ? `${cost} Sấm` : 'Nội tại'}</span></li>`).join('');
  const options = !next ? [] : next.level === 10 ?
    [...careerBases].sort((a, b) => hero[b.stat] - hero[a.stat]) : next.level === 30 ?
      careerBranches.filter(({ base }) => base === career.base.id) : next.level === 60 ?
        career.branch.choices : [{ id: career.branch.id, title: career.branch.ultimate.name, skill: career.branch.ultimate }];
  const strongest = Math.max(...Object.keys(stats).map((stat) => hero[stat]));
  const cards = options.map((option) => {
    const suggested = next.level === 10 && hero[option.stat] === strongest;
    const description = option.description ?? `${option.skill.name} · ${option.skill.description}`;
    const perk = option.perk ? `<p>${option.perk.name} · ${option.perk.description}</p>` : '';
    const info = option.stat ? `<span class="chip">${option.stat.toUpperCase()} ${hero[option.stat]}</span>` : '';
    return row('✦', option.title, description, perk + info + (suggested ? '<span class="chip gold">Gợi ý theo chỉ số</span>' : ''),
      `<button class="secondary" data-action="${next.action}" data-id="${option.id}"
        ${blocked || hero.level < next.level ? 'disabled' : ''}>${next.level === 10 ? 'Chọn nghề' : 'Thăng chức'}</button>`);
  }).join('');
  return heading('Chức nghiệp', vocationName(progress)) +
    (list ? `<ul class="combat-skills">${list}</ul>` : '') +
    (next ? heading(`Mốc cấp ${next.level}`, hero.level < next.level ? `Còn ${next.level - hero.level} cấp.` :
      'Chọn hướng phát triển cho nhân vật.') + `<div class="cards">${cards}</div>` : '') +
    `<details class="career-preview"><summary>Thử cây nghề trên bàn 5×5</summary>${renderCareerTrial()}</details>`;
}

function chestRewardText(reward) {
  const gear = equipment.find(({ id }) => id === reward.itemId);
  const item = `${gear.title} · ${rarities[gear.rarity]} · ${equipmentSets[gear.set].title}`;
  const found = reward.duplicate ? `${item} · Đồ trùng đã đổi thành vàng` :
    `${item} · +${gear.boost} ${gear.stat.toUpperCase()} khi trang bị`;
  return `+${reward.gold} vàng · +${reward.xp} EXP · ${found}`;
}

function renderChest(week, boss) {
  const entry = progress.weeklyChests[week];
  if (!entry) return '';
  const { reward } = entry;
  const chest = chestTiers[entry.tier];
  const expired = week !== displayedWeek && !reward;
  const action = reward ? '<span class="done">✓ Đã mở</span>' : expired ? '<span class="done">Đã hết hạn</span>' :
    `<button class="primary" data-action="open_chest" data-id="${week}">Mở rương</button>`;
  return `<section class="boss-chest" aria-label="${chest.title}">
    <span class="chest-icon" aria-hidden="true">${reward ? '✨' : '🧰'}</span><div>
    <h3>${chest.title}</h3><p>${boss.title}</p>
    <p>${reward ? chestRewardText(reward) : expired ? 'Rương chưa mở hết hạn khi sang tuần mới.' : `${chest.gold} vàng · ${chest.xp} EXP · 1 trang bị hạng ${rarities[chest.rarity]}`}</p></div>
    ${action}
    </section>`;
}

function renderBossEgg(week) {
  const egg = bossEggForWeek(progress, week);
  if (!egg) return '';
  const pending = egg.rank === null;
  return row('🥚', `Trứng rơi từ Boss tuần · ${egg.guard.title}`, pending ? 'Đã cất vào Trang bị.' : 'Đã nở thành pet.', '',
    pending ? `<button class="secondary" data-pet-inventory="${egg.id}">Về Trang bị mở trứng</button>` : '');
}

function renderBosses() {
  const { boss, week, range } = weeklyEncounter(undefined, progress);
  displayedWeek = week;
  if (battle) return renderBattle();
  const stage = weeklyStage(progress, week);
  const allowance = bossAllowance(progress, week);
  const stages = weeklyPath(week, progress).map((opponent, index) =>
    `<li class="${index < stage ? 'unlocked' : ''}" ${index === stage ? 'aria-current="step"' : ''}><span>${index === 2 ? 'Boss' : `Lính ${index + 1}`}</span>
      <strong><span aria-hidden="true">${opponent.icon ?? ''}</span> ${opponent.title}</strong><span>${index < stage ? '✓ Đã vượt qua' : index === stage ? 'Sẵn sàng' : 'Đang khóa'}</span>
      ${index < 2 && opponent.role ? `<small>${opponent.role} · Ưu tiên ghép ${tileNames[opponent.focus]}</small>` : ''}</li>`).join('');
  const action = stage === 3 ? '<span class="done">✓ Đã hạ boss tuần này</span>' :
    !allowance.remaining ? '<span class="done">Đã hết lượt chung tuần</span>' :
      `<button class="primary" data-action="fight">${stage === 2 ? 'Đánh boss' : `Đánh lính ${stage + 1}`}</button>`;
  const bonusText = allowance.bonus ? 'Đã mở lượt thứ 4 từ nhiệm vụ ngày.' : 'Hoàn tất nhiệm vụ một ngày để mở lượt thứ 4.';
  const preview = openBattle(progress);
  const copies = preview?.career?.mimicOptions ?? [];
  const copied = weeklyMimic?.week === week && weeklyMimic.opponent === preview?.id ? weeklyMimic.id : copies[0]?.id;
  const mimic = copies.length ? `<label class="equipment-slot">Chiêu sao chép cho trận kế tiếp
    <select data-weekly-mimic>${copies.map(({ id, name, cost }) =>
      `<option value="${id}" ${copied === id ? 'selected' : ''}>${name} · ${cost} Sấm gốc</option>`).join('')}</select></label>` : '';
  const odds = chestTiers.map(({ title, chance }) => `${title} ${chance}%`).join(' · ');
  return heading('Boss tuần', `${range} · Giờ Việt Nam`) +
    `<div class="encounter-preview weekly-boss"><div><h3><span aria-hidden="true">${boss.icon}</span> ${boss.title}</h3><p>${boss.role} · ${boss.range} · ${boss.hp} HP · DEX ${boss.stats.dex}</p>
    <div class="chips"><span class="chip gold">🧰 Rương boss tuần</span><span class="chip">Mỗi lính +${guardGold} vàng</span><span class="chip">${boss.badge}</span></div>
    <details><summary>Tỉ lệ rương</summary><p>${odds}. Mở rương trước khi sang tuần mới.</p></details>
    <p>${bossEggDropChance}% rớt trứng của một trong hai lính tuần này khi thắng boss.</p>
    <p>Còn ${allowance.remaining}/${allowance.total} lượt chung tuần · ${bonusText}</p>
    ${stage < 2 && allowance.remaining ? `<p>Thu phục lính còn tối đa ${captureHpLimit}% HP để lấy trứng · Tỉ lệ hiện tại ${captureChance(profile(progress).cha)}%</p>` : ''}
    <div class="battle-buttons">${action}</div>${mimic}</div>${sprite(boss.sprite)}</div>
    ${renderChest(week, boss)}
    ${renderBossEgg(week)}
    ${opponentBrief(boss, 'Kỹ năng boss', boss.stats, boss.skills)}
    <ol class="collection rank-track" aria-label="Tiến độ chặng Boss tuần chung">${stages}</ol>`;
}

function opponentBrief(opponent, heading, attributes, skillIds) {
  if (!opponent.focus && !skillIds.length) return '';
  const skillList = (ids) => `<ul class="combat-skills">${enemySkillPreview(ids, attributes).map(({ name, cost, description }) =>
    `<li><div><strong>${name}</strong><small>${description}</small></div><span>${cost ? `${cost} Sấm` : '1 lần/trận'}</span></li>`).join('')}</ul>`;
  const focus = opponent.focus ? [opponent.role, `Ưu tiên ghép ${tileNames[opponent.focus]}`].filter(Boolean).join(' · ') : '';
  return `<section class="boss-brief" aria-label="${heading}"><h3>${heading}</h3>
    ${focus ? `<p>${opponent.attackPhase ? 'Thế thủ · ' : ''}${focus}</p>` : ''}
    ${skillIds.length ? skillList(skillIds) : ''}
    ${opponent.attackPhase ? `<p>Thế công từ nửa HP · Ưu tiên ghép ${tileNames[opponent.attackPhase.focus]}</p>${skillList(opponent.attackPhase.skills)}` : ''}
    ${opponent.attackPhase?.cleanse ? '<p>Giải Ấn một lần khi chuyển thế · Xóa Độc, Xuất huyết, Câm lặng, Áp lực và Khiêu khích.</p>' : ''}
    ${opponent.tip ? `<p><strong>Cách đối phó</strong> · ${opponent.tip}</p>` : ''}</section>`;
}

function renderBattle() {
  const boss = battle.opponent ?? { title: 'Hình nộm tập luyện', sprite: 'guardian' };
  const isGuard = battle.opponent && battle.stage < 2;
  const active = battle.outcome === 'active';
  const { player, enemy } = battle.actors;
  const eggReceived = battle.captured && companion(progress, `${battle.week}:${battle.stage}`);
  const stance = boss.attackPhase ? (battle.attackingPhase ? 'Thế công · Ưu tiên Kiếm' : 'Thế thủ · Ưu tiên Khiên') : '';
  const siege = enemySkillPreview(enemy.skillIds, enemy.stats).find(({ id }) => id === 'enemy-siege');
  const queuedSiege = battle.pending.enemy.find(({ skillId }) => skillId === 'enemy-siege');
  const warning = siege && (queuedSiege ? `${siege.name} chờ tính cuối vòng · ${queuedSiege.amount} sát thương · ${queuedSiege.stunOnHit ?? stunChance}% Choáng khi trúng.` :
    enemy.siegeChargeRound >= battle.round ? `Nạp Lò · Nện Lò vòng ${enemy.siegeChargeRound} có ${bossStunChances.chargedSiege}% Choáng khi trúng · ${enemy.bolts}/${siege.cost} Sấm.` :
    enemy.bolts >= siege.cost ? `Đã đủ Sấm để dùng ${siege.name}. ${siege.description}` :
      `Tích lực ${siege.name} · ${enemy.bolts}/${siege.cost} Sấm. ${siege.description}`);
  const queuedQuake = battle.pending.enemy.some(({ skillId }) => skillId === 'enemy-quake');
  const quakeWarning = queuedQuake ? `Chấn Địa chờ tính cuối vòng · ${bossStunChances.quake}% Choáng khi trúng.` :
    enemy.quakeReady ? `Chấn Địa đã mở cho vòng này · ${enemy.bolts}/5 Sấm · ${bossStunChances.quake}% Choáng khi trúng.` : '';
  const queuedThunderclap = battle.pending.enemy.some(({ skillId }) => skillId === 'enemy-thunderclap');
  const thunderWarning = queuedThunderclap ? `Lôi Kích chờ tính cuối vòng · ${bossStunChances.thunderclap}% Choáng khi trúng.` :
    enemy.thunderCastRound && !enemy.spent.includes('enemy-thunderclap') ?
      `Lôi Kích ${battle.round < enemy.thunderCastRound ? `đang tích lực, sớm nhất ở vòng ${enemy.thunderCastRound}` : 'sẵn sàng'} · ${bossStunChances.thunderclap}% Choáng khi trúng.` : '';
  const wardWarning = enemy.skillIds.includes('enemy-status-ward') && !enemy.spent.includes('enemy-status-ward') ?
    `Boss chuẩn bị Hộ Ấn từ vòng ${bossWardRound} · ${enemy.bolts}/3 Sấm · Chặn 1 hiệu ứng mới.` : '';
  const cleanseWarning = boss.attackPhase?.cleanse && !battle.attackingPhase ?
    'Boss sẽ Giải Ấn một lần khi xuống nửa HP và chuyển thế.' : '';
  const thunder = active && player.career?.branch?.id === 'thunder';
  const thunderMeter = thunder && (player.career.level === 120
    ? `Thiên Lôi · ${player.bolts}/10 Sấm · Tụ Điện ${player.charges}/2 · ${puzzleSkillEffect('career-thunder', player, battle).damage} sát thương dự kiến`
    : `Tụ Điện ${player.charges}/2`);
  const alerts = [stance, warning, quakeWarning, thunderWarning, wardWarning, cleanseWarning, thunderMeter]
    .filter(Boolean).map((message) => `<p>${message}</p>`).join('');
  const headingText = active ? `Vòng ${battle.round} · ${battle.current === 'player' ? 'Lượt bạn' : 'Lượt đối thủ'}` :
    eggReceived ? 'Thu phục thành công' : battle.outcome === 'won' ? 'Chiến thắng' : battle.outcome === 'draw' ? 'Hòa · Cả hai hết HP' : 'Bạn đã hết HP';
  const status = impactPlayback ? `Đang tính đợt ${impactPlayback.index + 1}/${impactPlayback.frames.length}` : active ? !battleStarted ? `DEX ${player.stats.dex} – ${enemy.stats.dex} · ${battle.message} ${pushSeconds} giây mỗi nước đẩy.` :
    battle.merchantOffer ? 'Chọn phần nối tiếp của Ném Xu hoặc ném thường.' :
    battle.actors[battle.current].stunned ? battle.message :
    animation ? 'Đang tính combo…' : battle.current === 'enemy' ? enemyIntent() :
      battle.phase === 'push' ? 'Dịch một hàng hoặc cột để ghép từ 3 ấn.' : 'Bấm số để dùng kỹ năng hoặc Esc để bỏ qua.' :
    battle.outcome === 'won' ? battle.practice ? 'Đã hoàn thành trận tập.' :
      isGuard ? `${eggReceived ? 'Đã nhận trứng · ' : ''}+${guardGold} vàng · Hoàn lại 1 lượt · Đã mở trận tiếp theo.` : `Đã mở danh hiệu ${boss.badge}.` :
      battle.practice ? 'Bạn có thể đánh lại trận tập.' : 'Đã dùng 1 lượt. Về chặng tuần để xem số lượt còn lại.';
  return heading(boss.title, headingText) + `
    <div class="battle-controls"><div class="puzzle-turn"><p class="battle-intel">${status}</p>
    ${!battleStarted ? `<button class="primary" data-start-puzzle>${battle.practice ? 'Bắt đầu' : isGuard ? 'Bắt đầu · Thắng lính hoàn lượt' : 'Bắt đầu · Dùng 1 lượt boss'}</button>` : ''}</div>
    <div class="arena puzzle-arena">
      ${renderBattleClock()}
      ${fighter(player, battle.vocation, 'hero', battle.pet, careerPortrait(player.career, player.classId, player.druidForm))}
      ${puzzleBoard()}${fighter(enemy, boss.title, boss.sprite)}
    </div>
    <p class="puzzle-legend">${tileTypes.map((type) => `<span class="tile-${type}">${tileSymbols[type]} ${tileNames[type]}</span>`).join('')}<span>Túi: ${battle.grid.bag.length} ô</span></p>
    <div class="battle-buttons">
    ${eggReceived ? `<button class="secondary" data-pet-inventory="${eggReceived.id}">Về Trang bị mở trứng</button>` : ''}
    ${canSkipSkill() ? `<button class="secondary" data-end-puzzle aria-keyshortcuts="Escape">${battle.cast ? 'Kết thúc lượt' : 'Bỏ qua dùng phép'} <kbd>Esc</kbd></button>` : ''}
    <button class="text-button" data-leave-battle>${active ? 'Rời trận' : battle.practice && (battle.career || !battle.opponent) ? 'Về Chức nghiệp' : !battle.practice && isGuard && battle.outcome === 'won' ? 'Tiếp tục chặng' : 'Về Boss tuần'}</button></div>
    ${active && player.career?.branch?.id === 'merchant' ? `<p class="battle-intel">${battle.practice ? 'Ví trận tập' : 'Ví'} · ${player.merchantGold} Vàng · Giao Dịch ${player.trades}/2</p>${renderMerchantOffer(player)}` : ''}
    ${active ? renderPotions() : ''}
    ${active && isGuard && !battle.practice ? `<div class="battle-buttons"><button class="secondary" data-capture
      ${battleStarted && !animation && !impactPlayback && canCapture(battle) ? '' : 'disabled'}>Thu phục · ${captureChance(player.stats.cha)}%</button>
      ${battle.captureTried ? '<p class="battle-intel">Thu phục thất bại.</p>' : ''}</div>` : ''}
    ${battleStarted ? `<div class="battle-history">${renderLastRound(battle.lastRound)}</div>` : ''}
    ${!active && !battle.practice && !isGuard && battle.outcome === 'won' ? renderChest(battle.week, boss) + renderBossEgg(battle.week) : ''}
    ${active && (alerts || battle.opponent) ? `<details class="fight-details"><summary>Thông tin đối thủ và luật trận</summary>
      ${alerts}<p>Mỗi ô Khiên cho 2 Giáp và đỡ đòn ngay trong vòng. Sấm cũng tính khi ghép.
      Cuối vòng, bên đi trước hồi HP và đánh trước. Bên đi sau chỉ hồi và đánh nếu còn HP.</p>
      ${battle.opponent ? opponentBrief(boss, isGuard ? 'Lối đánh của lính' : 'Kỹ năng boss', enemy.stats, boss.skills ?? enemy.skillIds) : ''}
    </details>` : ''}</div>`;

}

function renderRoundTiles(side) {
  const frame = impactPlayback?.frames[impactPlayback.index];
  const matching = frame?.actors[side].counters ?? (battle.outcome === 'active' ? roundCounters(battle, side) : {});
  const units = { sword: 'sát thương Kiếm', shield: 'Giáp', heart: 'HP chờ hồi', bolt: 'Sấm đã ghép' };
  const chips = tileTypes.filter((type) => matching[type] > 0).map((type) =>
    `<span class="round-chip tile-${type}" aria-label="${matching[type]} ${units[type]}">
      <span aria-hidden="true">${tileSymbols[type]}</span> ×${matching[type]}</span>`).join('');
  return `<div class="round-tiles round-tiles-${side}" ${chips ?
    `role="group" aria-label="Điểm vòng của ${side === 'player' ? 'bạn' : 'đối thủ'}"` : 'aria-hidden="true"'}>${chips}</div>`;
}

function renderBattleClock() {
  const running = battleStarted && battle.outcome === 'active' && !animation && !impactPlayback;
  const label = !battleStarted ? 'Chờ bắt đầu' : animation || impactPlayback ? 'Đang xử lý' :
    battle.outcome !== 'active' ? 'Đã kết thúc' :
      `${battle.current === 'player' ? 'Lượt bạn' : 'Lượt đối thủ'} · ${battle.phase === 'push' ? 'Đẩy ô' : 'Kỹ năng'}`;
  return `<div class="battle-clock${running ? '' : ' is-paused'}"><span>${label}</span>
    <strong id="puzzle-clock" role="timer">${running ? '' : '—'}</strong></div>`;
}

function renderLastRound(round) {
  if (!round) return '<section class="turn-history"><h3>Vòng vừa rồi</h3><p>Hiện khi cả hai bên đã đi xong.</p></section>';
  const summary = ['player', 'enemy'].map((id) => {
    const { actions = [], roll } = round.turns.find(({ actor }) => actor === id) ?? {};
    const actor = round.actors[id];
    const entries = [roll, ...actions].filter(Boolean).map((message) => `<li>${message}</li>`).join('');
    return `<div><dt>${id === 'player' ? 'Bạn' : 'Đối thủ'}</dt><dd>
      <ul>${entries || '<li>Không có thao tác.</li>'}</ul><strong>${actor.hp}/${actor.maxHp} HP</strong>
      <span>ϟ ${actor.bolts} Sấm</span>${ailmentText(actor) ? `<p>${ailmentText(actor)}</p>` : ''}</dd></div>`;
  }).join('');
  return `<section class="turn-history" aria-label="Vòng vừa rồi"><h3>Vòng vừa rồi · Vòng ${round.round}</h3>
    <dl>${summary}</dl><p>${round.resolution}</p></section>`;
}

function canDrinkPotion() {
  const actor = battle.actors.player;
  return battle.current === 'player' && !actor.stunned && !battle.potionUsed && actor.hp < actor.maxHp &&
    potions.some(({ id }) => battle.potions?.[id] > 0);
}

function renderPotions() {
  const available = potions.filter(({ id }) => battle.potions?.[id] > 0);
  if (battle.potionUsed) return '<p class="battle-intel">Đã dùng bình máu trong trận này.</p>';
  if (!available.length) return '';
  const disabled = !battleStarted || animation || impactPlayback || !canDrinkPotion();
  return `<section class="battle-potions"><h3>Bình máu</h3><div class="battle-buttons">${available.map(({ id, title, heal }) =>
    `<button class="secondary" data-potion="${id}" ${disabled ? 'disabled' : ''}>${title} · +${heal} HP · Còn ${battle.potions[id]}</button>`).join('')}</div>
    ${battle.practice ? '<p class="battle-intel">Dùng thử từ túi. Bình chỉ bị trừ khi dùng trong trận tuần.</p>' : ''}</section>`;
}

function renderMerchantOffer(player) {
  if (!battle.merchantOffer) return '';
  const { choice, damage } = battle.merchantOffer;
  const odds = bigSpendOdds.map(({ chance, multiplier }) => `×${String(multiplier).replace('.', ',')} (${chance}%)`).join(' · ');
  const options = choice === 'big-spend' ? [{ id: 'big-spend', title: 'Chi Đậm', price: coinTossPrice }] :
    merchantSupplies(player.stats.int).map(({ title, amount, ...item }) => ({ ...item, title: `${title} +${amount}` }));
  return `<section class="turn-history"><h3>${choice === 'big-spend' ? 'Chi Đậm' : 'Buôn Vật Tư'}</h3>
    ${choice === 'big-spend' ? `<p>Tổng phí nếu Chi Đậm là ${2 * coinTossPrice} Vàng. ${odds}</p>` : ''}
    <div class="battle-buttons">${options.map(({ id, title, price }) =>
      `<button class="secondary" data-merchant-option="${id}" ${player.merchantGold < price ? 'disabled' : ''}>${title} · Thêm ${price} Vàng</button>`).join('')}
      <button class="secondary" data-merchant-option="normal">Ném thường · ${damage} sát thương</button></div></section>`;
}

function ailmentText(actor) {
  return [
    actor.poison.length && `${ailmentNames.poison} (${actor.poison.length} lớp) · ${actor.poison.map(({ amount, rounds }) => `${amount} HP × ${rounds} vòng`).join(' + ')}`,
    actor.bleed && `${ailmentNames.bleed} · ${actor.bleed.amount} HP × ${actor.bleed.rounds} vòng`,
    actor.silenced && 'Câm lặng · Khóa kỹ năng',
    actor.stunned && 'Choáng · Mất lượt',
    actor.statusWard && 'Hộ Ấn · Chặn 1 hiệu ứng',
  ].filter(Boolean).join(' · ');
}

function fighter(actor, name, portrait, pet, appearance) {
  const frame = impactPlayback?.frames[impactPlayback.index];
  const displayed = frame?.actors[actor.id];
  const shown = displayed ? { ...actor, ...displayed.ailments } : actor;
  const effects = ailmentText(shown);
  const stateGlow = shown.stunned ? ' status-stun' : shown.silenced ? ' status-silence' :
    shown.poison.length ? ' status-poison' : shown.bleed ? ' status-bleed' : '';
  const effect = frame ? (frame.event.actor === actor.id && frame.event.kind !== 'consume' ? impactEffect(frame.event) : null) :
    actorEffects && performance.now() < actorEffects.until ? actorEffects.byActor[actor.id] : null;
  const hp = displayed?.hp ?? actor.hp;
  const armored = (displayed?.armor ?? actor.shield) > 0;
  const impact = effect ? `<span class="battle-effect effect-${effect.kind}" aria-hidden="true">
    <i></i>${effect.text ? `<b>${effect.text}</b>` : ''}</span>` : '';
  return `<div class="fighter ${actor.id === 'enemy' ? 'foe' : ''}">${renderRoundTiles(actor.id)}<span class="fighter-portrait${stateGlow}${armored ? ' has-armor' : ''}${effect ? ` impact-${effect.kind}` : ''}">
    ${sprite(portrait, appearance)}${impact}</span><span>${name}</span>
    <progress aria-label="HP ${name}" value="${hp}" max="${actor.maxHp}"></progress><b>${hp}/${actor.maxHp} HP</b>
    <div class="puzzle-meter">ϟ ${actor.bolts} Sấm</div>${pet?.skill ? `<span>🐾 ${pet.guard.title} · ${rarities[pet.rarity]}</span>` : ''}
    ${actor.career?.branch?.id === 'strategist' ? `<span>Sơ hở ${actor.openings}/2</span>` : ''}
    ${actor.career?.branch?.id === 'rebound' ? `<span>Dư Chấn ${actor.aftershock}/10</span>` : ''}
    ${actor.petCommand ? '<span>Có Hiệu Lệnh</span>' : ''}${actor.holyPower !== undefined ? `<span>Thánh Lực ${actor.holyPower}/${holyPowerLimit}</span>` : ''}
    ${actor.druidForm ? `<span>${druidFormNames[actor.druidForm]}</span>` : ''}
    ${actor.machine ? `<span>Máy hàng ${'ABCDE'[actor.machine.row]}</span>` : ''}
    ${actor.machinePower ? '<span>Có Dư Điện</span>' : ''}
    ${actor.career?.mimic ? `<span>${actor.mimicSpent ? 'Đã dùng bản sao' : actor.mimicReady ? 'Đã ghi' : 'Đang chờ'} · ${actor.career.mimic.name}</span>` : ''}
    ${effects ? `<span class="fighter-ailments">${effects}</span>` : ''}${renderFighterSkills(actor.id)}</div>`;
}

function enemyIntent() {
  const skill = enemySkillChoice(battle);
  if (skill) return `Đối thủ chuẩn bị dùng ${skill.name}${skill.cost ? ` (${skill.cost} Sấm)` : ''}.`;
  if (battle.phase === 'skill') return 'Đối thủ đang kết thúc lượt.';
  const move = chooseMove(battle);
  const type = move && [...tileTypes].sort((a, b) => move.counts[b] - move.counts[a])[0];
  return type ? `Đối thủ đang nhắm ghép ${tileNames[type]}.` : 'Đối thủ đang tìm nước đi.';
}

function puzzleBoard() {
  const frame = animation?.waves[animation.index];
  const board = frame?.board ?? battle.grid.board;
  const enabled = battleStarted && !animation && !impactPlayback && !battle.merchantOffer && battle.outcome === 'active' && battle.current === 'player' && !battle.actors.player.stunned && battle.phase === 'push';
  const direction = {
    'row:-1': ['←', 'trái'], 'row:1': ['→', 'phải'],
    'column:-1': ['↑', 'lên'], 'column:1': ['↓', 'xuống'],
  };
  const arrow = (axis, index, step) => {
    const [icon, name] = direction[`${axis}:${step}`];
    const hint = battle.hint?.axis === axis && battle.hint.index === index && battle.hint.step === step;
    const key = axis === 'row' ? 'ABCDE'[index] : index + 1;
    return `<button class="puzzle-arrow ${hint ? 'puzzle-hint' : ''}" data-push="${axis}:${index}:${step}" ${enabled ? '' : 'disabled'} aria-label="Đẩy ${axis === 'row' ? 'hàng' : 'cột'} ${key} ${axis === 'row' ? 'sang ' : ''}${name}">${icon}</button>`;
  };
  const columns = (step) => Array.from({ length: size }, (_, index) => arrow('column', index, step)).join('');
  const rows = Array.from({ length: size }, (_, index) => arrow('row', index, -1) +
    board.slice(index * size, (index + 1) * size).map((type, column) =>
      `<span class="puzzle-tile tile-${type}${battle.actors.player.machine?.row === index ? ' machine-row' : ''} ${frame?.cells.includes(index * size + column) ? 'puzzle-match' : ''}" aria-label="${tileNames[type]}">${tileSymbols[type]}</span>`).join('') +
    arrow('row', index, 1)).join('');
  return `<div class="puzzle-grid" role="group" aria-label="Bàn đấu 5×5"><i></i>${columns(-1)}<i></i>${rows}<i></i>${columns(1)}<i></i></div>`;
}

function skillSlots(side) {
  let number = 0;
  return skillOptions(battle, side).map((skill) => ({ ...skill, number: skill.passive ? 0 : ++number }));
}

function renderFighterSkills(side) {
  const player = side === 'player';
  const skills = skillSlots(side);
  const used = battle.roundSkills?.[side];
  if (!skills.length) return '';
  const usable = battleStarted && !animation && !impactPlayback;
  const slots = skills.map((skill) => {
    const cost = skill.passive ? 'Nội tại' : skill.gold ? `${skill.gold} Vàng` : skill.cost ? `${skill.cost} Sấm` : '0 Sấm';
    const actor = battle.actors[side];
    const missing = skill.gold && actor.merchantGold < skill.gold ? 'Chưa đủ vàng' :
      actor.bolts < skill.cost ? 'Chưa đủ Sấm' : 'Chưa đủ điều kiện';
    const state = skill.id === used?.id ? 'Vừa dùng' : skill.spent ? 'Đã dùng' : skill.unavailable ? 'Chưa có bản sao' :
      skill.passive ? 'Tự kích hoạt' : !battleStarted ? 'Chờ bắt đầu' : skill.ready && usable ? 'Sẵn sàng' :
        battle.current !== side ? 'Chờ lượt' : missing;
    const id = `tip-${side}-${skill.id}`;
    const playable = player && !skill.passive;
    const action = playable ? `data-cast="${skill.id}" aria-keyshortcuts="${skill.number}" aria-disabled="${!usable || !skill.ready}"` : '';
    const spent = state === 'Vừa dùng' || state === 'Đã dùng';
    return `<span class="skill-slot"><button type="button" class="skill-key${skill.passive ? ' is-passive' : ''}${state === 'Sẵn sàng' ? ' is-ready' : ''}${spent ? ' is-spent' : ''}"
      ${action} aria-label="${playable ? 'Dùng ' : ''}${skill.name} · ${cost}" aria-describedby="${id}">${skill.passive ? 'NT' : skill.number}</button>
      <span id="${id}" class="skill-tooltip" role="tooltip"><strong>${skill.name}</strong>
        <small>${cost} · ${state}</small><span>${skill.description}</span></span></span>`;
  }).join('');
  const chooseRow = player && choosingMachineRow && usable && skills.some(({ id, ready }) => id === 'career-install-machine' && ready);
  const rows = chooseRow ? `<div class="machine-picker" role="group" aria-label="Chọn hàng để Lắp Máy">
    <span>Đặt máy vào hàng</span><div>${Array.from({ length: size }, (_, row) =>
      `<button type="button" class="skill-key is-ready" data-cast="career-install-machine" data-machine-row="${row}" aria-label="Lắp Máy hàng ${'ABCDE'[row]}">${'ABCDE'[row]}</button>`).join('')}</div></div>` : '';
  return `<div class="fighter-skills" role="group" aria-label="Kỹ năng ${player ? 'của bạn' : 'đối thủ'}">
    <div class="fighter-skill-keys">${slots}</div>${rows}</div>
    ${used ? `<p class="skill-callout">Dùng ${used.name}</p>` : ''}`;
}

function canSkipSkill() {
  return panel === 'boss' && battleStarted && battle?.outcome === 'active' &&
    battle.current === 'player' && battle.phase === 'skill' && !battle.merchantOffer &&
    !battle.actors.player.stunned && !animation && !impactPlayback;
}

function skipPlayerSkill() {
  if (!canSkipSkill()) return false;
  const round = battle.round;
  tickPuzzle();
  return canSkipSkill() && battle.round === round && setPuzzle(advancePuzzle(battle));
}

function usePlayerSkill(id, row) {
  if (panel !== 'boss' || !battleStarted || battle?.outcome !== 'active' || battle.current !== 'player' || animation || impactPlayback) return false;
  const before = battle;
  tickPuzzle();
  if (battle !== before || !skillSlots('player').some((skill) => skill.id === id && skill.ready)) return false;
  if (id === 'career-install-machine' && row === undefined) {
    choosingMachineRow = !choosingMachineRow;
    render();
    content.querySelector(choosingMachineRow ? '[data-machine-row="0"]' : '[data-cast="career-install-machine"]')?.focus();
    return true;
  }
  return setPuzzle(castPuzzle(battle, id, { row }));
}

function describe(action, id, details = {}) {
  if (action === 'allocate_stat') return { icon: stats[id].icon, title: stats[id].label, label: 'Phân điểm', description: `+1 ${id.toUpperCase()}` };
  if (action === 'join_weekly_path') return { icon: '↪', title: 'Chặng Boss tuần', label: 'Tiếp tục chặng chung', description: 'Dùng đội hình đã khóa trong tuần.' };
  if (action.startsWith('career_')) {
    const base = careerBases.find((entry) => entry.id === id);
    const branch = careerBranches.find((entry) => entry.id === id);
    const choice = careerBranches.find((entry) => entry.id === progress.careerBranch)?.choices.find((entry) => entry.id === id);
    const value = action === 'career_ultimate' ? branch.ultimate : base ?? branch ?? choice;
    return { icon: '✦', title: value.title ?? value.name, label: action === 'career_base' ? 'Chọn chức nghiệp' : 'Thăng chức',
      description: value.description ?? value.skill.description };
  }
  if (['buy_weekly', 'buy_potion', 'sell_gear', 'use_potion'].includes(action)) {
    const item = [...equipment, ...potions].find((entry) => entry.id === id);
    const labels = { buy_weekly: 'Mua trang bị', buy_potion: 'Mua bình máu', sell_gear: 'Bán trang bị', use_potion: 'Dùng bình máu' };
    const price = details.price ?? (action === 'buy_weekly' ?
      shopPrice(progress, weeklyStock(details.week).find((entry) => entry.id === id), true) :
      action === 'buy_potion' ? shopPrice(progress, item, true) : action === 'sell_gear' ? shopPrice(progress, item, false) : null);
    return { icon: item.icon ?? '🧪', title: item.title, label: labels[action],
      description: price ? `${action === 'sell_gear' ? '+' : '−'}${price} vàng` : `Hồi tối đa ${item.heal} HP` };
  }
  if (action === 'merchant_spend') return { icon: '◈', title: 'Giao dịch trong trận', label: 'Thương gia', description: `−${details.price} vàng` };
  if (action === 'hatch_pet' || action === 'equip_pet') {
    const pet = companion(progress, id);
    return { icon: '🐾', title: pet?.guard.title ?? 'Tháo pet', label: action === 'hatch_pet' ? 'Trứng đã nở' : 'Đổi pet',
      description: pet ? rarities[pet.rarity] : 'Đã để trống ô pet.' };
  }
  if (action === 'equip') {
    return { icon: '🧥', title: equipment.find((entry) => entry.id === id)?.title ?? 'Tháo trang bị',
      label: 'Đổi trang bị', description: equipmentPositions[details.position].title };
  }
  if (action === 'wear_title') return { icon: '✦', title: bosses.find((entry) => entry.id === id)?.badge ?? 'Không mang danh hiệu',
    label: 'Đổi danh hiệu', description: 'Đã đổi danh hiệu trên hồ sơ.' };
  if (action === 'open_chest') return { icon: '🧰', title: chestTiers[progress.weeklyChests[id].tier].title,
    label: 'Mở rương', description: chestRewardText(progress.weeklyChests[id].reward) };

  if (action === 'work_reward') {
    const reward = workRewards[details.category];
    return { icon: '✓', title: reward.title, label: 'Phần thưởng nhiệm vụ',
      description: workRewardLabel(details.category, details) };
  }
  if (action === 'work_day') return { icon: '✦', title: 'Hoàn tất nhiệm vụ trong ngày', label: 'Thử thách tuần', description: 'Đủ điều kiện mở một lượt thêm trong tuần.' };
  if (action === 'promote') {
    const entry = classes.find((candidate) => candidate.id === progress.classId);
    const skill = puzzlePath(entry)[promotionLevels.indexOf(id)];
    return { icon: entry.icon, title: skill.name, label: 'Mở kỹ năng', description: skill.description };
  }
  if (action === 'enlist') {
    const entry = classes.find((candidate) => candidate.id === id);
    return { icon: entry.icon, title: entry.title, label: 'Chọn chức nghiệp', description: `${entry.description} Mở ${entry.skills[0].name}.` };
  }
  if (action === 'buy') {
    const item = items.find((candidate) => candidate.id === id);
    return { icon: item.icon, title: item.title, label: 'Mua trang bị', description: `−${item.cost} vàng · +${item.boost} ${item.stat.toUpperCase()}` };
  }
  if (action === 'weekly_guard_1' || action === 'weekly_guard_2') {
    const opponent = weeklyPath(id, progress)[action === 'weekly_guard_1' ? 0 : 1];
    return { icon: opponent.icon ?? '⚔️', title: opponent.title, label: 'Vượt qua lính', description: `+${guardGold} vàng · Đã mở trận kế tiếp.` };
  }
  if (action === 'guard_attempt_1' || action === 'guard_attempt_2') {
    const guard = weeklyPath(id, progress)[action === 'guard_attempt_1' ? 0 : 1];
    return { icon: guard.icon ?? '⚔️', title: guard.title, label: 'Bắt đầu trận lính', description: 'Giữ 1 lượt tuần, thắng trận sẽ hoàn lượt.' };
  }
  if (action === 'boss_attempt') return { icon: '⚔️', title: bossForWeek(id, progress).title, label: 'Dùng một lượt boss', description: 'Bắt đầu trận boss trong chặng tuần.' };
  const boss = bossForWeek(id, progress);
  return { icon: boss.icon, title: boss.title, label: 'Thắng boss', description: `${details.chest ? 'Đã nhận rương' : `+${boss.gold} vàng`} · Danh hiệu: ${boss.badge}` };
}

function levelRewardText(event) {
  if (event.levelPoints) return ` · Thưởng lên cấp +${event.levelPoints} điểm chỉ số`;
  return event.levelGold ? ` · Thưởng lên cấp +${event.levelGold} vàng` : '';
}

function levelUpMessage(before, after, event) {
  if (after <= before) return '';
  const next = careerNext(progress);
  const career = next && next.level > before && next.level <= after ?
    (progress.careerBase ? ' · Có thể thăng chức' : ' · Có thể chọn nghề') : '';
  return ` · Lên cấp ${after}!${levelRewardText(event)}${career}`;
}

function renderLog() {
  const cards = progress.log.map((entry) => {
    const event = describe(entry.action, entry.id, entry);
    return row(event.icon, event.title, `${event.label} · ${event.description}${levelRewardText(entry)}`, '', '');
  }).join('');
  const won = new Set(progress.won);
  const collection = Array.from({ length: promotionLevels.length + 1 }, (_, tier) => {
    const entries = bosses.filter((boss) => boss.tier === tier);
    const unlocked = entries.filter(({ id }) => won.has(id)).length;
    const titles = entries.map((boss) =>
      `<li class="${won.has(boss.id) ? 'unlocked' : ''}"><span aria-hidden="true">${boss.icon}</span>
      <strong>${boss.badge}</strong><span>${won.has(boss.id) ? 'Đã mở' : `Thắng ${boss.title} để mở`}</span></li>`).join('');
    return `<details class="title-tier"><summary>${entries[0].range} · ${unlocked}/${entries.length}</summary><ul class="collection">${titles}</ul></details>`;
  }).join('');
  return heading('Bộ sưu tập danh hiệu', `${progress.won.length}/${bosses.length} danh hiệu đã mở`) +
    collection + heading('Nhật ký nhân vật', 'Các mốc bạn đạt được trong Hành trình.') +
    (cards ? `<div class="cards">${cards}</div>` : '<p class="empty">Hoàn thành nhiệm vụ đầu tiên để bắt đầu nhật ký.</p>');
}

function render() {
  const hero = profile(progress);
  const activeCharacter = roster.characters.find(({ id }) => id === activeCharacterId);
  const lockCharacter = characterLocked();
  const characterOptions = roster.characters.map(({ id, name }) =>
    `<option value="${id}" ${id === activeCharacterId ? 'selected' : ''}>${escapeText(name)}</option>`).join('');
  const currentClass = progress.careerBase ? null : classes.find(({ id }) => id === progress.classId);
  const title = activeTitle(progress);
  const appearance = careerPortrait(selectedCareer(progress), progress.classId);
  const titleLabel = title ? `✦ ${title.badge}` : progress.won.length ? '◇ Chọn danh hiệu' : '◇ Danh hiệu chưa mở';
  const canPromote = (careerNext(progress)?.level ?? Infinity) <= hero.level;
  character.innerHTML = `
    <header class="character-hero">
      <div class="portrait"><span class="level">Cấp ${hero.level}</span>${sprite('hero', appearance)}</div>
      <div class="character-identity">
        <h2>${escapeText(activeCharacter.name)}</h2>
        <button class="character-vocation" data-class-link>${currentClass ? `${currentClass.icon} ` : ''}${vocationName(progress)} <span aria-hidden="true">›</span></button>
        ${canPromote ? `<button class="title-link earned" data-class-link>↑ Có thể ${progress.careerBase ? 'thăng chức' : 'chọn nghề'}</button>` : ''}
      </div>
    </header>
    <div class="character-body">
      <dl class="character-vitals">
        <div><dt><span aria-hidden="true">♥</span> HP tối đa</dt><dd>${puzzleMaxHp(hero.vit)}</dd></div>
        <div><dt><span aria-hidden="true">◈</span> Vàng</dt><dd>${hero.gold}</dd></div>
      </dl>
      <div class="character-experience">
        <div class="xp-caption"><span>Kinh nghiệm</span><span>${hero.levelXp} / ${hero.threshold} EXP</span></div>
        <progress aria-label="EXP tới cấp tiếp theo" value="${hero.levelXp}" max="${hero.threshold}"></progress>
        ${hero.statPoints ? `<p class="level-reward">${hero.statPoints} điểm chưa dùng · Bấm chỉ số để cộng</p>` :
          hero.level >= progress.levelRewardThrough ? `<p class="level-reward">Cấp ${hero.level + 1} · Thưởng +${levelUpPoints(hero.level + 1)} điểm chỉ số</p>` : ''}
      </div>
      <h3 class="character-stats-heading">Chỉ số</h3>
      <div class="stats">${Object.entries(stats).map(([key, info]) => `<button type="button" class="stat ${key}" data-stat="${key}" aria-haspopup="dialog"><span><span aria-hidden="true">${info.icon}</span> ${key.toUpperCase()}</span><strong>${hero[key]}</strong><small>${info.label}</small></button>`).join('')}</div>
      <button class="character-title title-link ${title ? 'earned' : ''}" data-title-link aria-haspopup="dialog" aria-label="Chọn danh hiệu · ${titleLabel}"><span>${titleLabel}</span><span aria-hidden="true">›</span></button>
      <details class="character-switch">
        <summary>Quản lý nhân vật</summary>
        <label class="equipment-slot">Đổi nhân vật<select data-character-select ${lockCharacter ? 'disabled' : ''}>${characterOptions}</select></label>
        <div class="character-actions">
          <button class="secondary" data-create-character ${lockCharacter ? 'disabled' : ''}>Tạo nhân vật</button>
          <button class="text-button" data-rename-character ${lockCharacter ? 'disabled' : ''}>Đổi tên</button>
          ${roster.characters.length > 1 ? `<button class="text-button" data-delete-character ${lockCharacter ? 'disabled' : ''}>Xóa nhân vật</button>` : ''}
        </div>
        ${battle?.outcome === 'active' ? '<small>Rời trận để đổi nhân vật.</small>' : ''}
      </details>
    </div>`;
  const renderers = { quests: renderQuests, class: renderClasses, shop: renderShop, boss: renderBosses, gear: renderEquipment, log: renderLog };
  for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.panel === panel));
  content.setAttribute('aria-label', tabs.find((tab) => tab.dataset.panel === panel).textContent);
  content.innerHTML = renderers[panel]();
}

function prompt(action, id, button) {
  const item = action === 'work_reward' ? work?.items.find((entry) => entry.key === id && entry.ready) : null;
  if (action === 'work_reward' && (!item || claiming)) return;
  const week = button.dataset.week === undefined ? undefined : Number(button.dataset.week);
  pending = { action, id, button, week, characterId: activeCharacterId, day: item ? work.day : undefined };
  const event = item ? {
    title: item.title,
    description: item.kind === 'calendar'
      ? 'Xác nhận bạn đã thực hiện buổi này. Phần thưởng chỉ lưu trong Hành trình.'
      : 'Todo đã hoàn thành trong Trợ lý. Chọn nhóm để nhận phần thưởng.',
  } : action === 'delete_character' ? {
    title: `Xóa ${roster.characters.find((entry) => entry.id === id).name}?`,
    description: 'Tiến độ, trang bị và pet của nhân vật sẽ bị xóa vĩnh viễn. Chặng Boss tuần chung được giữ.',
  } : describe(action, id, { week });
  document.querySelector('#dialog-title').textContent = event.title;
  const recipient = item ? ` Nhân vật nhận thưởng: ${roster.characters.find(({ id: key }) => key === activeCharacterId).name}.` : '';
  document.querySelector('#dialog-description').textContent = action.startsWith('career_')
    ? `${event.description} Lựa chọn này giữ nguyên trong suốt lượt chơi.` : event.description + recipient;
  document.querySelector('#dialog-accept').textContent = { work_reward: 'Xác nhận nhận thưởng', career_base: 'Chốt nghề', buy_weekly: 'Xác nhận mua', buy_potion: 'Xác nhận mua', sell_gear: 'Xác nhận bán', delete_character: 'Xóa nhân vật' }[action] ?? 'Xác nhận';
  document.querySelector('#category-field').hidden = !item;
  workCategory.value = 'general';
  dialog.returnValue = '';
  dialog.showModal();
}

for (const tab of tabs) tab.addEventListener('click', () => {
  if (tab.disabled) return;
  panel = tab.dataset.panel;
  if (persistent) progress = readProgress();
  if (panel === 'quests') void loadWork();
  else render();
});

function clearBattle() {
  battle = undefined;
  battleStarted = false;
  battleJournalSize = undefined;
  clock = undefined;
  animation = undefined;
  actorEffects = undefined;
  impactPlayback = undefined;
  choosingMachineRow = false;
}

function equipPet(id) {
  if (battle?.outcome === 'active') return;
  if (persistent) progress = readProgress();
  const next = apply(progress, 'equip_pet', id || null);
  if (!next) return;
  progress = next;
  saveProgress();
  render();
  content.querySelector('[data-equip-pet]')?.focus();
}

function setPuzzle(next) {
  if (next === battle) return false;
  const previous = battle;
  if (!next.practice && next.actors.player.merchantGold < previous.actors.player.merchantGold) {
    if (persistent) progress = readProgress();
    const charged = settleMerchantSpend(progress, previous, next);
    if (!charged) {
      notice.textContent = 'Không thể trừ vàng. Hãy kiểm tra lại số dư hoặc trận đang mở.';
      return false;
    }
    progress = charged;
    saveProgress();
  }
  if (next.impacts?.length) {
    const actors = Object.fromEntries(Object.entries(previous.actors).map(([id, actor]) => [id, {
      hp: actor.hp, armor: actor.shield, ailments: visibleAilments(actor), counters: roundCounters(previous, id),
    }]));
    const frames = replayImpacts(actors, next.impacts);
    impactPlayback = { frames, index: 0, elapsed: 0 };
    actorEffects = undefined;
  } else {
    const byActor = battleEffects(previous, next);
    for (const id of ['player', 'enemy']) {
      const used = next.roundSkills?.[id];
      if (used && used !== previous.roundSkills?.[id]) byActor[id] = { kind: 'skill', text: used.name };
    }
    if (Object.keys(byActor).length) actorEffects = { byActor, until: performance.now() + finalEffectMs };
  }
  battle = next;
  choosingMachineRow = false;
  if (next.fx?.waves.length && typeof window !== 'undefined') {
    animation = { waves: next.fx.waves.slice(0, 8), elapsed: 0, index: 0 };
  }
  if (next.outcome === 'won' && previous.outcome === 'active' && !next.practice) {
    const characterId = activeCharacterId;
    settlingBattle = true;
    lockWeeklyAttempts(() => {
      settlingBattle = false;
      if (activeCharacterId !== characterId) return;
      if (persistent) progress = readProgress();
      const rewarded = next.week === weeklyEncounter().week ? claimWeeklyWin(progress, next) : null;
      if (rewarded) {
        progress = rewarded;
        saveProgress();
      } else {
        notice.textContent = 'Chặng chung đã thay đổi. Trận này không có thêm phần thưởng.';
        if (battle === next) clearBattle();
      }
      render();
    });
  }
  lastTick = performance.now();
  render();
  syncPuzzleClock();
  return true;
}

function syncPuzzleClock() {
  if (!battleStarted || animation || impactPlayback || battle?.outcome !== 'active') return;
  const key = `${battle.round}:${battle.current}:${battle.phase}`;
  if (clock?.key !== key) {
    const duration = (battle.actors[battle.current].stunned ? 1 : battle.phase === 'push' ? pushSeconds : skillSeconds) * 1000;
    clock = { key, left: duration, duration };
  }
  const display = content.querySelector('#puzzle-clock');
  if (display) {
    const seconds = Math.ceil(clock.left / 1000);
    const label = `${seconds}s`;
    if (display.textContent !== label) display.textContent = label;
    display.setAttribute?.('data-urgent', String(seconds <= 5));
  }
}

function tickPuzzle() {
  const now = performance.now();
  const elapsed = now - lastTick;
  lastTick = now;
  if (!battleStarted || !battle || panel !== 'boss' || document.hidden) return;
  if (animation) {
    animation.elapsed += elapsed;
    const frame = Math.floor(animation.elapsed / comboFrameMs);
    if (frame >= animation.waves.length) {
      animation = undefined;
      render();
      syncPuzzleClock();
    } else if (frame !== animation.index) {
      animation.index = frame;
      // Keep the fighter elements while tiles animate so their effects play once.
      const grid = content.querySelector('.puzzle-grid');
      if (grid && 'outerHTML' in grid) grid.outerHTML = puzzleBoard();
      else content.innerHTML = renderBattle();
    }
    return;
  }
  if (impactPlayback) {
    impactPlayback.elapsed += elapsed;
    const frames = impactPlayback.frames;
    const last = impactPlayback.index === frames.length - 1;
    const duration = frames[impactPlayback.index].event.kind === 'consume' ? 600 : last ? finalEffectMs : impactFrameMs;
    if (impactPlayback.elapsed >= duration) {
      if (last) impactPlayback = undefined;
      else {
        impactPlayback.index += 1;
        impactPlayback.elapsed = 0;
      }
      render();
      syncPuzzleClock();
    }
    return;
  }
  if (battle.outcome !== 'active') return;
  syncPuzzleClock();
  clock.left = Math.max(0, clock.left - elapsed);
  syncPuzzleClock();
  if (clock.left === 0) {
    setPuzzle(advancePuzzle(battle));
  } else if (battle.actors[battle.current].stunned) {
    return;
  } else if (battle.current === 'enemy' && clock.duration - clock.left >= 780) {
    setPuzzle(enemyPuzzle(battle));
  } else if (battle.phase === 'skill' && clock.duration - clock.left >= 550 &&
      !battle.merchantOffer && !canDrinkPotion() && !canCapture(battle) && !skillOptions(battle, battle.current).some(({ ready }) => ready)) {
    setPuzzle(advancePuzzle(battle));
  }
}

function lockWeeklyAttempts(action) {
  const locks = globalThis.navigator?.locks;
  if (!locks) {
    action();
    return;
  }
  void locks.request(rosterKey, action).catch(() => {
    settlingBattle = false;
    render();
    notice.textContent = 'Chưa thể cập nhật lượt tuần. Thử lại từ màn Boss tuần.';
  });
}

function startBattle() {
  if (persistent) progress = readProgress();
  if (!battle.practice && battleJournalSize !== progress.log.length) {
    const setup = openBattle(progress, undefined, battle.career?.mimic?.id);
    if (setup?.id === battle.id && setup.week === battle.week && setup.bossId === battle.bossId) {
      battle = startPuzzle(setup);
      battleJournalSize = progress.log.length;
      render();
      notice.textContent = 'Tiến độ đã thay đổi. Xem lại thông tin trận rồi bấm Bắt đầu.';
      content.querySelector('[data-start-puzzle]')?.focus();
      return;
    }
    clearBattle();
    render();
    notice.textContent = 'Chặng tuần đã thay đổi. Hãy chọn lại trận.';
    return;
  }
  const started = beginWeeklyBattle(progress, battle);
  if (!started) {
    clearBattle();
    render();
    notice.textContent = 'Trận đã thay đổi hoặc bạn đã hết lượt tuần. Xem lại chặng tuần.';
    return;
  }
  if (started.progress !== progress) {
    progress = started.progress;
    saveProgress();
  }
  battle = started.battle;
  battleStarted = true;
  lastTick = performance.now();
  render();
  syncPuzzleClock();
  content.querySelector('[data-push]:enabled')?.focus();
}

content.addEventListener('click', (event) => {
  if (event.target.closest('button[data-refresh-work]')) {
    void loadWork();
    return;
  }
  const petInventory = event.target.closest('button[data-pet-inventory]');
  if (petInventory && battle?.outcome !== 'active' && companion(progress, petInventory.dataset.petInventory)?.rank === null) {
    clearBattle();
    panel = 'gear';
    render();
    content.querySelector(`[data-action="hatch_pet"][data-id="${petInventory.dataset.petInventory}"]`)?.focus();
    return;
  }
  const capture = event.target.closest('button[data-capture]');
  if (capture && !capture.disabled && battleStarted && battle && !animation) {
    const before = battle;
    tickPuzzle();
    if (battle === before) setPuzzle(attemptCapture(battle));
    return;
  }
  const merchantChoice = event.target.closest('button[data-merchant-option]');
  if (merchantChoice && !merchantChoice.disabled && battleStarted && battle) {
    tickPuzzle();
    if (battle.merchantOffer) setPuzzle(resolveMerchantOffer(battle, merchantChoice.dataset.merchantOption));
    return;
  }
  if (event.target.closest('button[data-start-puzzle]') && battle && !battleStarted) {
    const preview = battle;
    const start = () => {
      if (battle === preview && !battleStarted) startBattle();
    };
    if (battle.practice) start();
    else lockWeeklyAttempts(start);
    return;
  }
  if (event.target.closest('button[data-leave-battle]')) {
    panel = battle?.practice ? 'class' : 'boss';
    clearBattle();
    render();
    tabs.find((tab) => tab.dataset.panel === panel).focus();
    return;
  }
  const potionButton = event.target.closest('button[data-potion]');
  if (potionButton && !potionButton.disabled && battleStarted && battle && !animation) {
    const potion = potions.find(({ id }) => id === potionButton.dataset.potion);
    if (!potion) return;
    const next = drinkPuzzlePotion(battle, potion);
    if (next === battle) return;
    if (persistent) progress = readProgress();
    const updated = consumePotion(progress, battle, potion.id);
    if (!updated) return;
    if (updated !== progress) {
      progress = updated;
      saveProgress();
    }
    setPuzzle(next);
    return;
  }
  const push = event.target.closest('button[data-push]');
  const cast = event.target.closest('button[data-cast]');
  const end = event.target.closest('button[data-end-puzzle]');
  if (cast) {
    if (cast.getAttribute?.('aria-disabled') !== 'true') usePlayerSkill(cast.dataset.cast,
      cast.dataset.machineRow === undefined ? undefined : Number(cast.dataset.machineRow));
    return;
  }
  if (end) {
    skipPlayerSkill();
    return;
  }
  if (push && battleStarted && battle?.outcome === 'active' && !animation && !impactPlayback) {
    const before = battle;
    tickPuzzle();
    if (battle !== before || battle.current !== 'player') return;
    if (push && !push.disabled) {
      const [axis, index, step] = push.dataset.push.split(':');
      if (!setPuzzle(pushPuzzle(battle, { axis, index: Number(index), step: Number(step) }))) {
        notice.textContent = 'Nước này không tạo dãy từ 3 ô. Thử một hướng khác.';
      } else notice.textContent = '';
    }
    return;
  }
  const button = event.target.closest('button[data-action]');
  if (button && !button.disabled && button.dataset.action === 'equip_pet') {
    equipPet(button.dataset.id);
    return;
  }
  if (button && !button.disabled && button.dataset.action === 'hatch_pet') {
    if (battle?.outcome === 'active') return;
    if (persistent) progress = readProgress();
    const id = button.dataset.id;
    const next = apply(progress, 'hatch_pet', id);
    if (!next) return;
    progress = next;
    saveProgress();
    render();
    const { guard, rarity } = companion(progress, id);
    notice.textContent = `Trứng đã nở · ${guard.title} · ${rarities[rarity]}.`;
    content.querySelector('[data-equip-pet]')?.focus();
    return;
  }
  if (button && !button.disabled && button.dataset.action === 'open_chest') {
    if (battle?.outcome === 'active') return;
    if (persistent) progress = readProgress();
    const week = Number(button.dataset.id);
    const beforeLevel = profile(progress).level;
    const next = apply(progress, 'open_chest', week);
    if (next) {
      progress = next;
      saveProgress();
    }
    render();
    if (next) notice.textContent = chestRewardText(next.weeklyChests[week].reward) +
      levelUpMessage(beforeLevel, profile(next).level, next.log[0]);
    else if (week !== weeklyEncounter().week) notice.textContent = 'Rương này đã hết hạn khi sang tuần mới.';
    tabs.find((tab) => tab.dataset.panel === panel).focus();
    return;
  }
  if (button && !button.disabled && ['fight', 'career_trial'].includes(button.dataset.action)) {
    const { action } = button.dataset;
    if (persistent) progress = readProgress();
    const copy = content.querySelector('[data-weekly-mimic]')?.value;
    const next = action === 'fight' ? openBattle(progress, undefined, copy) : openCareerTrial(progress, careerSelection);
    if (next && battle?.outcome !== 'active') {
      clearBattle();
      battle = startPuzzle(next);
      battleJournalSize = progress.log.length;
      panel = 'boss';
      render();
      content.querySelector('[data-start-puzzle]').focus();
    }
  } else if (button && !button.disabled) {
    const { action, id } = button.dataset;
    prompt(action, id, button);
  }
});

content.addEventListener('change', (event) => {
  const mimic = event.target.closest('select[data-weekly-mimic]');
  if (mimic) {
    const preview = openBattle(progress);
    if (preview) weeklyMimic = { week: preview.week, opponent: preview.id, id: mimic.value };
    return;
  }
  const petSelect = event.target.closest('select[data-equip-pet]');
  if (petSelect) {
    equipPet(petSelect.value);
    return;
  }
  const careerField = event.target.closest('select[data-career-field]');
  if (careerField && battle?.outcome !== 'active') {
    const { careerField: field } = careerField.dataset;
    careerSelection = { ...careerSelection, [field]: ['level', 'trialPetRank'].includes(field) ? Number(careerField.value) : careerField.value };
    if (['baseId', 'branchId', 'level', 'opponentId'].includes(field)) delete careerSelection.mimicSkillId;
    if (field === 'baseId') careerSelection.branchId = careerBranches.find(({ base }) => base === careerField.value).id;
    if (field === 'baseId' || field === 'branchId') {
      careerSelection.choiceId = careerBranches.find(({ id }) => id === careerSelection.branchId).choices[0].id;
    }
    render();
    content.querySelector('.career-preview').open = true;
    content.querySelector(`[data-career-field="${field}"]`)?.focus();
    return;
  }
  const select = event.target.closest('select[data-equip-position]');
  if (!select || battle?.outcome === 'active') return;
  if (persistent) progress = readProgress();
  const { equipPosition: position } = select.dataset;
  const next = apply(progress, 'equip', select.value || null, { position });
  if (next) {
    progress = next;
    saveProgress();
  }
  render();
  content.querySelector(`[data-equip-position="${position}"]`)?.focus();
});

character.addEventListener('change', (event) => {
  const select = event.target.closest('[data-character-select]');
  if (select && select.value !== activeCharacterId && !activateCharacter(select.value)) select.value = activeCharacterId;
});

character.addEventListener('click', (event) => {
  const deletion = event.target.closest('[data-delete-character]');
  if (deletion) {
    if (!characterLocked() && roster.characters.length > 1) prompt('delete_character', activeCharacterId, deletion);
    return;
  }
  const rename = event.target.closest('[data-rename-character]');
  if (rename || event.target.closest('[data-create-character]')) {
    if (characterLocked()) return;
    editingCharacter = rename ? activeCharacterId : null;
    const heading = rename ? 'Đổi tên nhân vật' : 'Tạo nhân vật';
    document.querySelector('#character-dialog-title').textContent = heading;
    document.querySelector('#character-submit').textContent = rename ? 'Lưu tên' : 'Tạo nhân vật';
    characterName.value = rename ? roster.characters.find(({ id }) => id === activeCharacterId).name : '';
    characterName.setCustomValidity('');
    characterDialog.returnValue = '';
    characterDialog.showModal();
    return;
  }
  const statButton = event.target.closest('button[data-stat]');
  if (statButton) {
    if (persistent) progress = readProgress();
    const key = statButton.dataset.stat;
    selectedStat = key;
    const plus = document.querySelector('#allocate-stat');
    plus.hidden = !profile(progress).statPoints;
    plus.disabled = battle?.outcome === 'active';
    plus.textContent = `Cộng 1 ${key.toUpperCase()}`;
    const stat = stats[key];
    document.querySelector('#stat-help-title').textContent = `${key.toUpperCase()} · ${stat.label}`;
    const hero = profile(progress);
    const current = key === 'dex' ? ` Tỉ lệ né hiện tại của bạn là ${puzzleDodgeChance(hero.dex)}%.` :
      key === 'cha' ? ` Hiện tại bạn tạo ${pressureFromCha(hero.cha)} Áp lực khi ghép dãy và có ${captureChance(hero.cha)}% tỉ lệ thu phục.` : '';
    document.querySelector('#stat-help-text').textContent = stat.help + current;
    statHelp.returnValue = '';
    statHelp.showModal();
    return;
  }
  if (event.target.closest('[data-title-link]')) {
    if (persistent) progress = readProgress();
    const choices = bosses.filter(({ id }) => progress.won.includes(id));
    titleSelect.innerHTML = '<option value="">Không mang danh hiệu</option>' + choices.map(({ id, badge }) =>
      `<option value="${id}">${badge}</option>`).join('');
    titleSelect.value = activeTitle(progress)?.id ?? '';
    titleDialog.returnValue = '';
    titleDialog.showModal();
    return;
  }
  if (!event.target.closest('[data-class-link]')) return;
  panel = 'class';
  render();
  tabs.find((tab) => tab.dataset.panel === panel).focus();
});

characterDialog.addEventListener('submit', (event) => {
  if (event.submitter?.value === 'cancel') return;
  event.preventDefault();
  const name = characterName.value.trim();
  if (!name || name.length > 24) {
    characterName.setCustomValidity('Nhập tên từ 1 đến 24 ký tự.');
    characterName.reportValidity();
    return;
  }
  const saved = editingCharacter ? renameCharacter(editingCharacter, name) : activateCharacter(crypto.randomUUID(), name);
  if (saved) characterDialog.close();
});

characterName.addEventListener('input', () => characterName.setCustomValidity(''));

statHelp.addEventListener('close', () => {
  if (statHelp.returnValue !== 'allocate' || !selectedStat || battle?.outcome === 'active') return;
  if (persistent) progress = readProgress();
  const next = apply(progress, 'allocate_stat', selectedStat);
  if (next) {
    progress = next;
    saveProgress();
    notice.textContent = `+1 ${selectedStat.toUpperCase()} · Còn ${profile(progress).statPoints} điểm chỉ số`;
  }
  render();
  character.querySelector(`[data-stat="${selectedStat}"]`)?.focus();
});

titleDialog.addEventListener('close', () => {
  if (titleDialog.returnValue === 'wear') {
    if (persistent) progress = readProgress();
    const next = apply(progress, 'wear_title', titleSelect.value || null);
    if (next) {
      progress = next;
      saveProgress();
    }
    render();
  }
  character.querySelector('[data-title-link]')?.focus();
});

dialog.addEventListener('close', async () => {
  if (!pending) return;
  const { action, id, button, day, week: purchaseWeek, characterId } = pending;
  pending = undefined;
  if (dialog.returnValue !== 'accept' || activeCharacterId !== characterId) {
    button.focus();
    return;
  }
  if (action === 'delete_character') {
    lockWeeklyAttempts(() => deleteCharacter(id));
    return;
  }
  if (persistent) progress = readProgress();
  const before = profile(progress);
  const { week } = weeklyEncounter();
  const hadBonus = bossAllowance(progress, week).bonus;
  if (action !== 'work_reward' && battle?.outcome === 'active') return;
  if (action === 'buy_weekly' && purchaseWeek !== week) {
    render();
    notice.textContent = 'Cửa hàng đã đổi hàng tuần mới. Chọn lại món bạn muốn mua.';
    return;
  }
  let category;
  let next;
  if (action === 'work_reward') {
    if (claiming) return;
    claiming = true;
    category = document.querySelector('#work-category').value;
    try {
      const snapshot = await workSnapshot();
      const claim = () => {
        if (activeCharacterId !== characterId || !readRoster().characters.some(({ id: key }) => key === characterId)) return;
        if (persistent) progress = readProgress();
        if (snapshot.day === day) next = claimWork(progress, snapshot, id, category);
        if (next) {
          progress = next;
          saveProgress();
        }
      };
      const locks = globalThis.navigator?.locks;
      if (locks) await locks.request(rosterKey, claim);
      else claim();
      work = snapshot;
      if (!next) {
        render();
        notice.textContent = 'Việc này đã nhận thưởng hoặc trạng thái đã thay đổi.';
        return;
      }
    } catch (error) {
      notice.textContent = workFailure(error);
      return;
    } finally {
      claiming = false;
    }
  } else {
    next = apply(progress, action, id, { week: purchaseWeek });
  }
  if (!next) return;
  progress = next;
  if (action !== 'work_reward') saveProgress();
  render();
  const after = profile(progress);
  const receipt = action === 'work_reward'
    ? progress.log.find((entry) => entry.action === action && entry.id === id)
    : progress.log[0];
  const event = describe(action, id, receipt);
  notice.textContent = `${event.label}. ${event.description}${levelUpMessage(before.level, after.level, receipt)}`;
  if (!hadBonus && bossAllowance(progress, week).bonus) notice.textContent += ' · Mở thêm 1 lượt Boss tuần!';
  if (!persistent) notice.textContent += ' · Chỉ lưu trong tab này.';
  (button.isConnected ? button : tabs.find((tab) => tab.dataset.panel === panel)).focus();
});

document.addEventListener('keydown', (event) => {
  if (panel !== 'boss' || !battleStarted || battle?.current !== 'player' || event.repeat ||
      event.ctrlKey || event.altKey || event.metaKey || event.defaultPrevented ||
      event.target?.closest?.('input, select, textarea, dialog, [contenteditable]')) return;
  if (choosingMachineRow) {
    const key = event.key.toUpperCase();
    if (/^[A-E]$/.test(key) && usePlayerSkill('career-install-machine', 'ABCDE'.indexOf(key))) {
      event.preventDefault();
      return;
    }
    if (key === 'ESCAPE') {
      choosingMachineRow = false;
      render();
      content.querySelector('[data-cast="career-install-machine"]')?.focus();
      event.preventDefault();
      return;
    }
  }
  if (event.key === 'Escape') {
    if (skipPlayerSkill()) event.preventDefault();
    return;
  }
  if (!/^[1-9]$/.test(event.key)) return;
  const skill = skillSlots('player').find(({ number }) => number === Number(event.key));
  if (skill && usePlayerSkill(skill.id)) event.preventDefault();
});

void loadWork();

function refreshWeeklyBoss() {
  if (['boss', 'shop'].includes(panel) && (!battle || battle.outcome !== 'active') && weeklyEncounter().week !== displayedWeek) render();
  if (panel === 'quests' && localDay() !== displayedDay) void loadWork();
}

if (typeof window !== 'undefined') {
  window.addEventListener?.('storage', (event) => {
    if (event.key !== rosterKey) return;
    roster = readRoster();
    if (!roster.characters.some(({ id }) => id === activeCharacterId)) showCharacter(roster.active);
    else render();
  });
  window.setInterval(refreshWeeklyBoss, 30_000);
  window.setInterval(tickPuzzle, 80);
  document.addEventListener('visibilitychange', () => {
    lastTick = performance.now();
    refreshWeeklyBoss();
  });
}
