export const size = 5;
export const tileTypes = ['sword', 'shield', 'heart', 'bolt'];
export const tileNames = { sword: 'Kiếm', shield: 'Khiên', heart: 'Hồi máu', bolt: 'Sấm' };
export const tileSymbols = { sword: '⚔', shield: '⛨', heart: '♥', bolt: 'ϟ' };
export const allMoves = ['row', 'column'].flatMap((axis) =>
  Array.from({ length: size }, (_, index) => [-1, 1].map((step) => ({ axis, index, step }))).flat());

export function roll(rng, length) {
  rng.seed = (Math.imul(rng.seed, 1664525) + 1013904223) >>> 0;
  return Math.floor(rng.seed / 4294967296 * length);
}

function shuffle(cells, rng) {
  const result = [...cells];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = roll(rng, i + 1);
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

function cellIndex(axis, line, offset) {
  return axis === 'row' ? line * size + offset : offset * size + line;
}

export function shift(board, move) {
  const { axis, index, step } = move;
  if (!['row', 'column'].includes(axis) || !Number.isInteger(index) ||
      index < 0 || index >= size || ![-1, 1].includes(step)) return null;
  const result = [...board];
  for (let i = 0; i < size; i += 1) {
    result[cellIndex(axis, index, (i + step + size) % size)] = board[cellIndex(axis, index, i)];
  }
  return result;
}

export function findMatches(board) {
  const cells = new Set();
  const longestByType = {};
  let longest = 0;
  for (const axis of ['row', 'column']) {
    for (let line = 0; line < size; line += 1) {
      let start = 0;
      while (start < size) {
        const type = board[cellIndex(axis, line, start)];
        let end = start + 1;
        while (end < size && board[cellIndex(axis, line, end)] === type) end += 1;
        if (type && end - start >= 3) {
          longest = Math.max(longest, end - start);
          longestByType[type] = Math.max(longestByType[type] ?? 0, end - start);
          for (let i = start; i < end; i += 1) cells.add(cellIndex(axis, line, i));
        }
        start = end;
      }
    }
  }
  const counts = Object.fromEntries(tileTypes.map((type) => [type, 0]));
  for (const index of cells) counts[board[index]] += 1;
  return { cells: [...cells], counts, longest, longestByType };
}

export function validMoves(board) {
  return allMoves.flatMap((move) => {
    const shifted = shift(board, move);
    const match = findMatches(shifted);
    return match.cells.length ? [{ ...move, ...match }] : [];
  });
}

export function tileCounts(tiles) {
  return Object.fromEntries(tileTypes.map((type) => [type, tiles.filter((tile) => tile === type).length]));
}

function playableLayout(tiles, rng) {
  for (let attempt = 0; attempt < 1500; attempt += 1) {
    const board = shuffle(tiles, rng);
    if (!findMatches(board).cells.length && validMoves(board).length) return board;
  }
  return null;
}

function initialLayout(extra) {
  const other = tileTypes.filter((type) => type !== extra);
  const types = { C: other[0], K: other[1], M: other[2], S: extra };
  return [...'CCKKCMCMKSSKSMSMSMSCKSCKM'].map((key) => types[key]);
}

export function newGrid(seed) {
  const rng = { seed: seed >>> 0 };
  const extra = tileTypes[roll(rng, tileTypes.length)];
  const tiles = tileTypes.flatMap((type) => Array(type === extra ? 7 : 6).fill(type));
  const bag = tileTypes.flatMap((type) => Array(type === extra ? 3 : 4).fill(type));
  return { board: playableLayout(tiles, rng) ?? initialLayout(extra), bag, seed: rng.seed };
}

function refill(board, removed, bag, rng) {
  const next = [...board];
  for (const index of removed) {
    bag.push(next[index]);
    next[index] = null;
  }
  for (let column = 0; column < size; column += 1) {
    const kept = [];
    for (let row = 0; row < size; row += 1) {
      const value = next[cellIndex('column', column, row)];
      if (value) kept.push(value);
    }
    const gap = size - kept.length;
    for (let row = 0; row < size; row += 1) {
      next[cellIndex('column', column, row)] = row < gap
        ? bag.splice(roll(rng, bag.length), 1)[0] : kept[row - gap];
    }
  }
  return next;
}

export function resolveShift(grid, move) {
  let board = shift(grid.board, move);
  if (!board) return null;
  let match = findMatches(board);
  if (!match.cells.length) return null;
  const rng = { seed: grid.seed };
  const bag = [...grid.bag];
  const waves = [];
  // A cap keeps pathological random cascades from ever trapping a turn.
  while (match.cells.length && waves.length < 24) {
    waves.push({ ...match, board });
    board = refill(board, match.cells, bag, rng);
    match = findMatches(board);
  }
  const needsShuffle = Boolean(match.cells.length || !validMoves(board).length);
  if (needsShuffle) {
    const settled = playableLayout(board, rng);
    if (!settled) return null;
    board = settled;
  }
  return { board, bag, seed: rng.seed, waves, reshuffled: needsShuffle };
}
