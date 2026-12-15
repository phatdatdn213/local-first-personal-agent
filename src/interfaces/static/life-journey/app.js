import { apply, beginWeeklyBattle, bossAllowance, bossForWeek, bosses, claimWeeklyWin, claimWork, classes, emptyProgress, guardGold, items, localDay, nextPromotion, openBattle, openPractice, profile, promotionLevels, recommendations, restoreProgress, stats, vocationName, weeklyEncounter, weeklyPath, weeklyStage, workRewards, workStatus } from './game.js';
import { api } from '../js/api.js';
import { size, tileNames, tileSymbols, tileTypes } from './board.js';
import { puzzlePath } from './puzzle-skills.js';
import { advancePuzzle, castPuzzle, chooseMove, enemyPuzzle, puzzleMaxHp, pushPuzzle, pushSeconds, skillOptions, skillSeconds, startPuzzle } from './puzzle.js';

const storageKey = 'tro-li-life-journey-v1';
const character = document.querySelector('#character');
const content = document.querySelector('#panel');
const notice = document.querySelector('#notice');
const dialog = document.querySelector('#confirm');
const tabs = [...document.querySelectorAll('.tabs button')];
let progress = readProgress();
let panel = 'quests';
let pending;
let battle;
let battleStarted = false;
let clock;
let animation;
let lastResult = '';
let lastTick = performance.now();
let displayedWeek;
let displayedDay;
let persistent = true;
let work;
let workMessage = 'Đang đọc công việc và lịch trên máy…';
let requestRevision = 0;
let claiming = false;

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

function sprite(id) {
  return `<span class="sprite sprite-${id}" aria-hidden="true">${sprites[id].join('').split('').map((pixel) => `<i class="px-${pixel === '.' ? 'empty' : pixel}"></i>`).join('')}</span>`;
}

function readProgress() {
  try {
    return restoreProgress(JSON.parse(localStorage.getItem(storageKey)));
  } catch {
    return emptyProgress();
  }
}

function saveProgress() {
  try {
    localStorage.setItem(storageKey, JSON.stringify([...progress.log].reverse()));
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
  const cards = work.items.map((item) => {
    const calendar = item.kind === 'calendar';
    const claimed = Object.hasOwn(progress.claims, item.key);
    const description = `${calendar ? 'Lịch nội bộ' : 'Todo'} · ${item.required ? 'Tính mục tiêu hôm nay' : 'Thưởng thêm'}`;
    const action = claimed ? '<span class="done">✓ Đã nhận</span>' :
      item.ready ? `<button class="primary" data-action="work_reward" data-id="${item.key}">${calendar ? 'Xác nhận buổi lịch' : 'Nhận thưởng'}</button>` :
        `<span class="done">${calendar ? 'Chưa kết thúc' : 'Chưa hoàn thành trong Trợ lý'}</span>`;
    return row(calendar ? '◷' : '✓', escapeText(item.title), description, '', action);
  }).join('');
  return heading('Nhiệm vụ hôm nay', `${today.completed}/${today.total} việc trong mục tiêu · ${note}`) + navigation +
    (cards ? `<div class="cards">${cards}</div>` : '<p class="empty">Hôm nay chưa có Todo đến hạn, Todo vừa hoàn thành hoặc lịch nội bộ.</p>');
}

function renderShop() {
  const hero = profile(progress);
  const cards = items.map((item) => {
    const owned = progress.owned.includes(item.id);
    const action = owned ? '<span class="done">✓ Đã trang bị</span>' :
      `<button class="secondary" data-action="buy" data-id="${item.id}" ${hero.gold < item.cost ? 'disabled' : ''}>${hero.gold < item.cost ? 'Chưa đủ vàng' : 'Mua và trang bị'}</button>`;
    return row(item.icon, item.title, `+${item.boost} ${item.stat.toUpperCase()} khi trang bị`,
      `<div class="chips"><span class="chip gold">${item.cost} vàng</span></div>`, action);
  }).join('');
  return heading('Cửa hàng', `Bạn có ${hero.gold} vàng. Đồ mua được trang bị ngay.`) + `<div class="cards">${cards}</div>`;
}

function renderClasses() {
  const selected = classes.find(({ id }) => id === progress.classId);
  if (selected) return renderPromotion(selected);
  const next = nextPromotion(progress);
  const ready = next.remainingXp === 0;
  const inBattle = battle?.outcome === 'active';
  const picks = recommendations(progress);
  const advice = picks.map(({ entry, evidence, gains }) => {
    const statsText = entry.stats.filter((stat) => gains[stat]).map((stat) => `+${gains[stat]} ${stat.toUpperCase()}`).join(' · ');
    return `<li><strong>${entry.title}</strong><span>${statsText} từ ${evidence.length} việc đã nhận thưởng, ví dụ nhóm ${evidence[0].title.toLowerCase()}.</span></li>`;
  }).join('');
  const cards = classes.map((entry) => {
    const pair = entry.stats.map((stat) => stat.toUpperCase()).join(' + ');
    const buttons = ready ? `<div class="job-buttons"><button class="secondary" data-action="practice" data-id="${entry.id}" ${inBattle ? 'disabled' : ''} aria-label="Tập thử ${entry.title}">Tập thử</button>
      <button class="${picks.some((pick) => pick.entry.id === entry.id) ? 'primary' : 'secondary'}" data-action="enlist" data-id="${entry.id}" ${inBattle ? 'disabled' : ''} aria-label="Chọn nghề ${entry.title}">Chọn nghề</button></div>` : '';
    return row(entry.icon, entry.title, `${pair} · ${entry.description}`, skillTrack(entry, 0), buttons);
  }).join('');
  return heading(ready ? 'Chọn chức nghiệp đầu tiên' : 'Con đường của Tân thủ',
    ready ? 'Tập thử nghề, rồi chốt một nhánh để phát triển.' : 'Hoàn thành việc để tăng chỉ số. Đạt cấp 10 để chọn nghề.') +
    `<p class="practice-entry"><button class="secondary" data-action="practice" ${inBattle ? 'disabled' : ''}>Trận tập Tân thủ</button></p>` +
    `<div class="class-advice"><strong>Gợi ý từ việc đã hoàn thành</strong>${advice ? `<ul class="job-advice">${advice}</ul>` : '<p>Hoàn thành vài việc có thưởng chỉ số để nhận gợi ý.</p>'}
    ${ready ? '' : `<p>Còn ${next.remainingXp} EXP để đạt cấp 10.</p>`}</div><div class="cards">${cards}</div>`;
}

function skillTrack(entry, rank) {
  return `<ol class="collection rank-track">${puzzlePath(entry).map((skill, index) =>
    `<li class="${index < rank ? 'unlocked' : ''}" ${index === rank ? 'aria-current="step"' : ''}><span>Cấp ${promotionLevels[index]}</span><strong>${skill.name}</strong><span>${skill.passive ? 'Nội tại' : `${skill.cost} Sấm`}</span><small>${skill.description}</small></li>`).join('')}</ol>`;
}

function renderPromotion(entry) {
  const { xp } = profile(progress);
  const next = nextPromotion(progress);
  const inBattle = battle?.outcome === 'active';
  const path = heading('Con đường chức nghiệp', entry.description) +
    `<div class="promotion"><div class="rank-path"><strong>${entry.icon} ${vocationName(progress)}</strong><button class="secondary" data-action="practice" data-id="${entry.id}" ${inBattle ? 'disabled' : ''}>Tập với kỹ năng đã mở</button></div>${skillTrack(entry, progress.rank)}`;
  if (!next) return path + '<p>Đã đạt bậc cuối của nhánh.</p></div>';
  const ready = next.remainingXp === 0;
  const status = inBattle ? 'Kết thúc hoặc rời trận để tiếp tục thăng chức.' : ready
    ? 'Đã đủ cấp. Bạn có thể thăng chức.'
    : `Còn ${next.remainingXp} EXP để đạt cấp ${next.level}.`;
  const action = ready
    ? `<button class="primary" data-action="promote" data-id="${next.level}" ${inBattle ? 'disabled' : ''}>Mở ${next.skill.name}</button>`
    : '';
  return path + `<progress aria-label="EXP để thăng chức" value="${Math.min(xp, next.requiredXp)}" max="${next.requiredXp}"></progress>
    <div class="promotion-action"><p>${status}</p>${action}</div></div>`;
}

function renderBosses() {
  if (battle) return renderBattle();
  const { boss, week, range } = weeklyEncounter();
  displayedWeek = week;
  const stage = weeklyStage(progress, week);
  const allowance = bossAllowance(progress, week);
  const stages = weeklyPath(week).map((opponent, index) =>
    `<li class="${index < stage ? 'unlocked' : ''}" ${index === stage ? 'aria-current="step"' : ''}><span>${index === 2 ? 'Boss' : `Lính ${index + 1}`}</span>
      <strong>${opponent.title}</strong><span>${index < stage ? '✓ Đã vượt qua' : index === stage ? 'Sẵn sàng' : 'Đang khóa'}</span></li>`).join('');
  const action = stage === 3 ? '<span class="done">✓ Đã nhận thưởng tuần này</span>' :
    !allowance.remaining ? '<span class="done">Đã hết lượt tuần</span>' :
      `<button class="primary" data-action="fight">${stage === 2 ? 'Đánh boss' : `Đánh lính ${stage + 1}`}</button>`;
  const bonusText = allowance.bonus ? 'Đã mở lượt thứ 4 từ nhiệm vụ ngày.' : 'Hoàn tất nhiệm vụ một ngày để mở lượt thứ 4.';
  return heading('Boss tuần', `${range} · Giờ Việt Nam`) +
    `<div class="encounter-preview weekly-boss"><div><h3>${boss.title}</h3><p>${boss.description}</p>
    <div class="chips"><span class="chip gold">Boss +${boss.gold} vàng</span><span class="chip">Mỗi lính +${guardGold} vàng</span><span class="chip">${boss.badge}</span></div>
    <p>Còn ${allowance.remaining}/${allowance.total} lượt chặng tuần · ${bonusText}</p>
    <div class="battle-buttons">${action}</div></div>${sprite(boss.id)}</div><ol class="collection rank-track" aria-label="Tiến độ chặng Boss tuần">${stages}</ol>`;
}

function renderBattle() {
  const boss = battle.practice ? { title: 'Hình nộm tập luyện', sprite: 'guardian' } : battle.opponent;
  const isGuard = !battle.practice && battle.stage < 2;
  const active = battle.outcome === 'active';
  const { player, enemy } = battle.actors;
  const headingText = active ? `Vòng ${battle.round} · ${battle.current === 'player' ? 'Lượt bạn' : 'Lượt đối thủ'}` :
    battle.outcome === 'won' ? 'Chiến thắng' : battle.outcome === 'draw' ? 'Hòa · Cả hai hết HP' : 'Bạn đã hết HP';
  const status = active ? !battleStarted ? `DEX ${player.stats.dex} – ${enemy.stats.dex} · ${battle.message} ${pushSeconds} giây mỗi nước đẩy.` :
    animation ? 'Đang tính combo…' : battle.current === 'enemy' ? enemyIntent() :
      battle.phase === 'push' ? 'Dịch một hàng hoặc cột để ghép từ 3 ấn.' : 'Dùng kỹ năng hoặc kết thúc lượt.' :
    battle.outcome === 'won' ? battle.practice ? 'Đã hoàn thành trận tập.' :
      isGuard ? `+${guardGold} vàng · Hoàn lại 1 lượt · Đã mở trận tiếp theo.` : `+${boss.gold} vàng · Danh hiệu: ${boss.badge}` :
      battle.practice ? 'Bạn có thể đánh lại trận tập.' : 'Đã dùng 1 lượt. Về chặng tuần để xem số lượt còn lại.';
  return heading(boss.title, headingText) +
    `<div class="arena puzzle-arena">${fighter(player, battle.vocation, 'hero')}${fighter(enemy, boss.title, boss.sprite)}</div>
    ${active ? '<p class="battle-intel round-rule">Kiếm và kỹ năng gây sát thương cuối vòng. Giáp dựng trong vòng này sẽ chặn được.</p>' : ''}
    <div class="battle-controls"><div class="puzzle-turn"><p class="battle-intel">${status}</p>${active && battleStarted && !animation ? '<span id="puzzle-clock" class="puzzle-clock"></span>' : ''}
    ${!battleStarted ? `<button class="primary" data-start-puzzle>${battle.practice ? 'Bắt đầu' : isGuard ? 'Bắt đầu · Thắng lính hoàn lượt' : 'Bắt đầu · Dùng 1 lượt boss'}</button>` : ''}</div>
    ${puzzleBoard()}<p class="puzzle-legend">${tileTypes.map((type) => `<span class="tile-${type}">${tileSymbols[type]} ${tileNames[type]}</span>`).join('')}<span>Túi: ${battle.grid.bag.length} ô</span></p>
    <p class="battle-log" aria-live="polite">${lastResult || battle.message}</p><div class="battle-buttons">
    ${active && battleStarted && battle.current === 'player' && battle.phase === 'skill' && !animation ? '<button class="secondary" data-end-puzzle>Kết thúc lượt</button>' : ''}
    <button class="text-button" data-leave-battle>${active ? 'Rời trận' : battle.practice ? 'Về Chức nghiệp' : isGuard && battle.outcome === 'won' ? 'Tiếp tục chặng' : 'Về Boss tuần'}</button></div>
    ${active ? renderAbilities() : ''}</div>`;
}

function fighter(actor, name, portrait) {
  const pending = battle.pending[actor.id].reduce((sum, hit) => sum + hit.amount, 0);
  const meters = [`⛨ ${actor.shield} giáp`, `ϟ ${actor.bolts} Sấm`,
    actor.pressure && `Áp lực ${actor.pressure}`, actor.rhythm && `Nhịp ${actor.rhythm}`,
    actor.openings && `Sơ hở ${actor.openings}`, actor.ward && `Chặn ${actor.ward}`,
    actor.dodge && `Né ${actor.dodge}`].filter(Boolean).join(' · ');
  return `<div class="fighter ${actor.id === 'enemy' ? 'foe' : ''}"><span>${name}</span><progress aria-label="HP ${name}" value="${actor.hp}" max="${actor.maxHp}"></progress><b>${actor.hp}/${actor.maxHp} HP</b>
    ${sprite(portrait)}<div class="puzzle-meter">${meters}</div>${pending ? `<div class="pending-strike">⚔ ${pending} sát thương chờ</div>` : ''}</div>`;
}

function enemyIntent() {
  if (skillOptions(battle, 'enemy').some(({ ready }) => ready)) return 'Đối thủ đã đủ Sấm để dùng kỹ năng.';
  if (battle.phase === 'skill') return 'Đối thủ đang kết thúc lượt.';
  const move = chooseMove(battle);
  const type = move && [...tileTypes].sort((a, b) => move.counts[b] - move.counts[a])[0];
  return type ? `Đối thủ đang nhắm ghép ${tileNames[type]}.` : 'Đối thủ đang tìm nước đi.';
}

function puzzleBoard() {
  const frame = animation?.waves[animation.index];
  const board = frame?.board ?? battle.grid.board;
  const enabled = battleStarted && !animation && battle.outcome === 'active' && battle.current === 'player' && battle.phase === 'push';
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
      `<span class="puzzle-tile tile-${type} ${frame?.cells.includes(index * size + column) ? 'puzzle-match' : ''}" aria-label="${tileNames[type]}">${tileSymbols[type]}</span>`).join('') +
    arrow('row', index, 1)).join('');
  return `<div class="puzzle-grid" role="group" aria-label="Bàn đấu 5×5"><i></i>${columns(-1)}<i></i>${rows}<i></i>${columns(1)}<i></i></div>`;
}

function renderAbilities() {
  const skills = skillOptions(battle, 'player');
  if (!skills.length) return '<p class="battle-intel">Tân thủ chưa có kỹ năng dùng Sấm.</p>';
  return `<ul class="combat-skills">${skills.map((skill) => {
    const status = skill.spent ? 'Đã dùng' : skill.passive ? 'Nội tại' : `${skill.cost} Sấm`;
    return `<li><div><strong>${skill.name}</strong><small>${skill.description}</small></div>${skill.passive || skill.spent ? `<span>${status}</span>` :
      `<button class="secondary" data-cast="${skill.id}" ${battleStarted && !animation && skill.ready ? '' : 'disabled'} aria-label="Dùng ${skill.name} · ${status}">${status}</button>`}</li>`;
  }).join('')}</ul>`;
}

function describe(action, id, category) {
  if (action === 'work_reward') {
    const reward = workRewards[category];
    const values = [`+${reward.xp} EXP`, ...Object.entries(reward.gains ?? {}).map(([key, value]) =>
      `+${value} ${key.toUpperCase()}`), ...(reward.gold ? [`+${reward.gold} vàng`] : [])];
    return { icon: '✓', title: reward.title, label: 'Phần thưởng nhiệm vụ', description: values.join(' · ') };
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
    const opponent = weeklyPath(id)[action === 'weekly_guard_1' ? 0 : 1];
    return { icon: '⚔️', title: opponent.title, label: 'Vượt qua lính', description: `+${guardGold} vàng · Đã mở trận kế tiếp.` };
  }
  if (action === 'guard_attempt_1' || action === 'guard_attempt_2') {
    const guard = weeklyPath(id)[action === 'guard_attempt_1' ? 0 : 1];
    return { icon: '⚔️', title: guard.title, label: 'Bắt đầu trận lính', description: 'Giữ 1 lượt tuần, thắng trận sẽ hoàn lượt.' };
  }
  if (action === 'boss_attempt') return { icon: '⚔️', title: bossForWeek(id).title, label: 'Dùng một lượt boss', description: 'Bắt đầu trận boss trong chặng tuần.' };
  const boss = bossForWeek(id);
  return { icon: boss.icon, title: boss.title, label: 'Thắng boss', description: `+${boss.gold} vàng · Danh hiệu: ${boss.badge}` };
}

function renderLog() {
  const cards = progress.log.map(({ action, id, category }) => {
    const event = describe(action, id, category);
    return row(event.icon, event.title, `${event.label} · ${event.description}`, '', '');
  }).join('');
  const collection = bosses.map((boss) => {
    const won = progress.won.includes(boss.id);
    return `<li class="${won ? 'unlocked' : ''}"><span aria-hidden="true">${won ? '✦' : '◇'}</span> <strong>${boss.badge}</strong><span>${won ? 'Đã mở' : `Thắng ${boss.title} để mở`}</span></li>`;
  }).join('');
  return heading('Bộ sưu tập danh hiệu', `${progress.won.length}/${bosses.length} danh hiệu đã mở`) +
    `<ul class="collection">${collection}</ul>` + heading('Nhật ký nhân vật', 'Các mốc bạn đạt được trong Hành trình.') +
    (cards ? `<div class="cards">${cards}</div>` : '<p class="empty">Hoàn thành nhiệm vụ đầu tiên để bắt đầu nhật ký.</p>');
}

function render() {
  const hero = profile(progress);
  const currentClass = classes.find(({ id }) => id === progress.classId);
  const latestTitle = bosses.find(({ id }) => id === progress.won.at(-1));
  character.innerHTML = `
    <div class="portrait"><span class="level">Cấp ${hero.level}</span><span class="balance">◈ ${hero.gold} vàng</span>${sprite('hero')}</div>
    <div class="character-body"><h2>Nhà phiêu lưu</h2>
    <div class="character-class"><button class="text-button" data-class-link>${currentClass ? `${currentClass.icon} ` : ''}${vocationName(progress)}</button><span>♥ ${puzzleMaxHp(hero.vit)} HP tối đa</span></div>
    ${nextPromotion(progress)?.remainingXp === 0 ? `<button class="title-link earned" data-class-link>↑ Có thể ${currentClass ? 'thăng chức' : 'chọn nghề'}</button>` : ''}
    <button class="title-link ${latestTitle ? 'earned' : ''}" data-title-link aria-label="Xem bộ sưu tập danh hiệu">${latestTitle ? `✦ ${latestTitle.badge}` : '◇ Danh hiệu chưa mở'}</button>
    <div class="xp-caption"><span>Kinh nghiệm</span><span>${hero.levelXp}/${hero.threshold} EXP</span></div>
    <progress aria-label="EXP tới cấp tiếp theo" value="${hero.levelXp}" max="${hero.threshold}"></progress>
    <div class="stats">${Object.entries(stats).map(([key, info]) => `<div class="stat ${key}"><span>${info.icon} ${key.toUpperCase()}</span><strong>${hero[key]}</strong><small>${info.label}</small></div>`).join('')}</div>
    </div>`;
  const renderers = { quests: renderQuests, class: renderClasses, shop: renderShop, boss: renderBosses, log: renderLog };
  for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.panel === panel));
  content.setAttribute('aria-label', tabs.find((tab) => tab.dataset.panel === panel).textContent);
  content.innerHTML = renderers[panel]();
}

function prompt(action, id, button) {
  const item = action === 'work_reward' ? work?.items.find((entry) => entry.key === id && entry.ready) : null;
  if (action === 'work_reward' && (!item || claiming)) return;
  pending = { action, id, button, day: item ? work.day : undefined };
  const event = item ? {
    title: item.title,
    description: item.kind === 'calendar'
      ? 'Xác nhận bạn đã thực hiện buổi này. Phần thưởng chỉ lưu trong Hành trình.'
      : 'Todo đã hoàn thành trong Trợ lý. Chọn nhóm để nhận phần thưởng.',
  } : describe(action, id);
  document.querySelector('#dialog-title').textContent = event.title;
  document.querySelector('#dialog-description').textContent = action === 'enlist'
    ? `${event.description} Lựa chọn này giữ nguyên trong suốt lượt chơi.` : event.description;
  document.querySelector('#dialog-accept').textContent = { work_reward: 'Xác nhận nhận thưởng', enlist: 'Chốt nhánh', promote: 'Xác nhận thăng chức', buy: 'Xác nhận mua' }[action];
  document.querySelector('#category-field').hidden = !item;
  document.querySelector('#work-category').value = 'general';
  dialog.returnValue = '';
  dialog.showModal();
}

for (const tab of tabs) tab.addEventListener('click', () => {
  if (tab.disabled) return;
  panel = tab.dataset.panel;
  if (panel === 'quests') void loadWork();
  else render();
});

function clearBattle() {
  battle = undefined;
  battleStarted = false;
  clock = undefined;
  animation = undefined;
  lastResult = '';
}

function setPuzzle(next) {
  if (next === battle) return false;
  const previous = battle;
  battle = next;
  if (next.resolution !== previous.resolution) lastResult = next.resolution;
  else if (previous.round === next.round && previous.current === next.current) lastResult = next.message;
  if (next.fx?.waves.length && typeof window !== 'undefined') {
    animation = { waves: next.fx.waves.slice(0, 8), elapsed: 0, index: 0 };
  }
  if (next.outcome === 'won' && previous.outcome === 'active' && !next.practice) {
    if (persistent) progress = readProgress();
    const rewarded = claimWeeklyWin(progress, next);
    if (rewarded) {
      progress = rewarded;
      saveProgress();
    }
  }
  lastTick = performance.now();
  render();
  syncPuzzleClock();
  return true;
}

function syncPuzzleClock() {
  if (!battleStarted || animation || battle?.outcome !== 'active') return;
  const key = `${battle.round}:${battle.current}:${battle.phase}`;
  if (clock?.key !== key) {
    const duration = (battle.phase === 'push' ? pushSeconds : skillSeconds) * 1000;
    clock = { key, left: duration, duration };
  }
  const display = content.querySelector('#puzzle-clock');
  if (display) display.textContent = `${Math.ceil(clock.left / 1000)}s`;
}

function tickPuzzle() {
  const now = performance.now();
  const elapsed = now - lastTick;
  lastTick = now;
  if (!battleStarted || !battle || panel !== 'boss' || document.hidden) return;
  if (animation) {
    animation.elapsed += elapsed;
    const frame = Math.floor(animation.elapsed / 210);
    if (frame >= animation.waves.length) {
      animation = undefined;
      render();
      syncPuzzleClock();
    } else if (frame !== animation.index) {
      animation.index = frame;
      content.innerHTML = renderBattle();
    }
    return;
  }
  if (battle.outcome !== 'active') return;
  syncPuzzleClock();
  clock.left = Math.max(0, clock.left - elapsed);
  syncPuzzleClock();
  if (clock.left === 0) {
    setPuzzle(advancePuzzle(battle));
  } else if (battle.current === 'enemy' && clock.duration - clock.left >= 780) {
    setPuzzle(enemyPuzzle(battle));
  } else if (battle.phase === 'skill' && clock.duration - clock.left >= 550 &&
      !skillOptions(battle, battle.current).some(({ ready }) => ready)) {
    setPuzzle(advancePuzzle(battle));
  }
}

content.addEventListener('click', (event) => {
  if (event.target.closest('button[data-refresh-work]')) {
    void loadWork();
    return;
  }
  if (event.target.closest('button[data-start-puzzle]') && battle && !battleStarted) {
    if (persistent) progress = readProgress();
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
    return;
  }
  if (event.target.closest('button[data-leave-battle]')) {
    panel = battle?.practice ? 'class' : 'boss';
    clearBattle();
    render();
    tabs.find((tab) => tab.dataset.panel === panel).focus();
    return;
  }
  const push = event.target.closest('button[data-push]');
  const cast = event.target.closest('button[data-cast]');
  const end = event.target.closest('button[data-end-puzzle]');
  if ((push || cast || end) && battleStarted && battle?.outcome === 'active' && !animation) {
    const before = battle;
    tickPuzzle();
    if (battle !== before || battle.current !== 'player') return;
    if (push && !push.disabled) {
      const [axis, index, step] = push.dataset.push.split(':');
      if (!setPuzzle(pushPuzzle(battle, { axis, index: Number(index), step: Number(step) }))) {
        notice.textContent = 'Nước này không tạo dãy từ 3 ô. Thử một hướng khác.';
      } else notice.textContent = '';
    } else if (cast && !cast.disabled) {
      setPuzzle(castPuzzle(battle, cast.dataset.cast));
    } else if (end && battle.phase === 'skill') {
      setPuzzle(advancePuzzle(battle));
    }
    return;
  }
  const button = event.target.closest('button[data-action]');
  if (button && !button.disabled && ['fight', 'practice'].includes(button.dataset.action)) {
    const { action, id } = button.dataset;
    const next = action === 'fight' ? openBattle(progress) :
      openPractice(progress, id || null, id ? progress.rank || 1 : 0);
    if (next && battle?.outcome !== 'active') {
      clearBattle();
      battle = startPuzzle(next);
      panel = 'boss';
      render();
      content.querySelector('[data-start-puzzle]').focus();
    }
  } else if (button && !button.disabled) {
    const { action, id } = button.dataset;
    prompt(action, action === 'promote' ? Number(id) : id, button);
  }
});

character.addEventListener('click', (event) => {
  if (event.target.closest('[data-class-link]')) panel = 'class';
  else if (event.target.closest('[data-title-link]')) panel = 'log';
  else return;
  render();
  tabs.find((tab) => tab.dataset.panel === panel).focus();
});

dialog.addEventListener('close', async () => {
  if (!pending) return;
  const { action, id, button, day } = pending;
  pending = undefined;
  if (dialog.returnValue !== 'accept') {
    button.focus();
    return;
  }
  if (persistent) progress = readProgress();
  const before = profile(progress);
  const { week } = weeklyEncounter();
  const hadBonus = bossAllowance(progress, week).bonus;
  if (['promote', 'enlist'].includes(action) && battle?.outcome === 'active') return;
  let category;
  let next;
  if (action === 'work_reward') {
    if (claiming) return;
    claiming = true;
    category = document.querySelector('#work-category').value;
    try {
      const snapshot = await workSnapshot();
      if (persistent) progress = readProgress();
      if (snapshot.day === day) next = claimWork(progress, snapshot, id, category);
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
    next = apply(progress, action, id);
  }
  if (!next) return;
  progress = next;
  saveProgress();
  render();
  const after = profile(progress);
  const event = describe(action, id, category);
  notice.textContent = `${event.label}. ${event.description}${after.level > before.level ? ` · Lên cấp ${after.level}!` : ''}`;
  if (after.level > before.level && nextPromotion(progress)?.remainingXp === 0) notice.textContent += progress.classId ? ' · Có thể thăng chức.' : ' · Có thể chọn nghề.';
  if (!hadBonus && bossAllowance(progress, week).bonus) notice.textContent += ' · Mở thêm 1 lượt Boss tuần!';
  if (!persistent) notice.textContent += ' · Chỉ lưu trong tab này.';
  (button.isConnected ? button : tabs.find((tab) => tab.dataset.panel === panel)).focus();
});

void loadWork();

function refreshWeeklyBoss() {
  if (panel === 'boss' && !battle && weeklyEncounter().week !== displayedWeek) render();
  if (panel === 'quests' && localDay() !== displayedDay) void loadWork();
}

if (typeof window !== 'undefined') {
  window.setInterval(refreshWeeklyBoss, 30_000);
  window.setInterval(tickPuzzle, 80);
  document.addEventListener('visibilitychange', () => {
    lastTick = performance.now();
    refreshWeeklyBoss();
  });
}
