// A seven-pixel figure sits between two three-pixel equipment strips.
const figures = {
  swordsman: [
    '...a...', '..aaa..', '.abbba.', '.abcca.', '.adeda.', '..ada..',
    '.abfba.', 'abbcbba', 'aabfbaa', '.accba.', '.ab.ba.', '.aa.aa.',
  ],
  assassin: [
    '..aaa..', '.abbba.', 'abcccba', 'abdedba', '.accca.', '..aba..',
    '.abcba.', 'acbbbca', '.acbca.', '.abbca.', '.ab.ba.', 'aa...aa',
  ],
  scholar: [
    '...a...', '..aba..', '..abba.', '.abbba.', 'aaaaaaa', '.adeda.',
    '..ada..', '.abfba.', 'acbbbca', '.abbba.', 'abcccba', 'aaaaaaa',
  ],
  guardian: [
    '...a...', '..afa..', '.accba.', '.abbba.', '.adeca.', '..aca..',
    'aabfbaa', 'abbcbba', 'aabfbaa', '.abbba.', '.ac.ca.', 'aaa.aaa',
  ],
  emissary: [
    '...f...', '..afa..', '.abbba.', '.aacaa.', '.adeda.', '..ada..',
    '.acbca.', 'abfcbba', 'aabfbaa', '.abcba.', '.ac.ca.', '.aa.aa.',
  ],
  monk: [
    '.......', '..aaa..', '.addda.', '.adeda.', '..ada..', '.abbba.',
    'abcfcba', 'abbfbba', '.abbba.', '.abcba.', 'abbcbba', 'aaaaaaa',
  ],
};

const gear = {
  sword: ['..a', '.af', '.af', '.af', '.af', '.af', 'afb', '.ab', '..a'],
  blade: ['.fa', 'afa', 'afa', '.fa', 'abb', '.ab', '..a'],
  greatsword: ['.aa', 'aff', 'aff', 'afc', 'afc', 'afc', 'fcb', 'aba', '.ba', '.aa'],
  shield: ['aaa', 'abb', 'aff', 'afc', 'abc', '.ab', '..a'],
  staff: ['.fa', 'afa', '.aa', '.ga', '.ga', '.ga', '.ga', '.ga', '.ga', '.aa'],
  scroll: ['afa', 'fff', 'fcf', 'fff', 'afa'],
  book: ['aaa', 'bbc', 'bfc', 'bbc', 'aaa'],
  bow: ['.aa', 'a.f', 'a.f', 'a.f', 'aff', '.aa', '..a'],
  lightning: ['.fa', 'ffa', '.fa', '.ff', '.fa', 'fa.', 'a..'],
  mirror: ['.aa', 'aff', 'afc', '.aa', '.ga', '.ga', '.aa'],
  lantern: ['.aa', 'afa', 'fff', 'ffc', 'afa', 'aaa'],
  hammer: ['aaa', 'fcc', 'fcc', 'aaa', '.ga', '.ga', '.ga', '.aa'],
  kit: ['.aa', 'afa', 'bbb', 'bfb', 'bbb', 'aaa'],
  coin: ['.fa', 'fff', 'fcf', '.fa', '.ga'],
  lure: ['..f', '.fa', 'f.a', 'fga', '.ga', '.aa'],
  flask: ['.aa', '.fa', '.ca', 'afa', 'aff', 'aaa'],
  antler: ['f.f', 'fff', '.fa', '.ga', '.ga', '.aa'],
};

const baseGear = {
  swordsman: ['sword'],
  assassin: ['blade'],
  scholar: ['staff', 'book'],
  guardian: ['shield', 'sword'],
  emissary: ['scroll'],
  monk: ['staff'],
};

const branchGear = {
  'sword-dance': ['sword', 'blade'],
  'heavy-sword': ['greatsword'],
  paladin: ['shield', 'greatsword'],
  duelist: ['blade', 'blade'],
  hunter: ['bow', 'blade'],
  thunder: ['lightning', 'staff'],
  strategist: ['scroll', 'book'],
  mimic: ['mirror', 'book'],
  hexweaver: ['lantern', 'staff'],
  bulwark: ['shield', 'shield'],
  rebound: ['shield', 'hammer'],
  engineer: ['kit', 'hammer'],
  merchant: ['coin', 'kit'],
  tamer: ['lure', 'flask'],
  healer: ['lantern', 'flask'],
  sealer: ['scroll', 'lantern'],
  druid: ['antler', 'staff'],
};

const oldPortraits = {
  warden: ['guardian', 'bulwark'],
  blade: ['swordsman', 'sword-dance'],
  tactician: ['scholar', 'strategist'],
  sage: ['monk', 'sealer'],
  healer: ['monk', 'healer'],
  bard: ['emissary', 'bard'],
  envoy: ['emissary'],
  wanderer: ['assassin'],
};

function strip(item, row, right = false) {
  const column = gear[item] ?? [];
  const pattern = column[row - (12 - column.length)] ?? '...';
  return right ? [...pattern].reverse().join('') : pattern;
}

export function careerPortrait(career, classId, form) {
  const [base, branch] = career ? [career.base.id, career.branch?.id] : oldPortraits[classId] ?? [];
  if (!Object.hasOwn(figures, base)) return null;
  const [left, right] = branchGear[branch] ?? baseGear[base];
  const look = branch === 'druid' && form === 'hunt' ? 'druid-hunt' : branch ?? base;
  const rows = figures[base].map((middle, row) => strip(left, row) + middle + strip(right, row, true));
  return { look, rows };
}
