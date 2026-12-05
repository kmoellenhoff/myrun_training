// Reine Baumoperationen für den Editor. JSON v1 behält den Schlüssel „segments“.
export const MAX_REPEAT_DEPTH = 3;

export function mapBlocks(blocks, segment, repeat, depth = 0, path = []) {
  return blocks.map((block, index) => {
    const currentPath = [...path, index + 1];
    if (block.type !== 'repeat') return segment(block, currentPath);
    if (depth >= MAX_REPEAT_DEPTH) throw new Error('Wiederholungen dürfen höchstens 3 Ebenen tief sein');
    return repeat(block, mapBlocks(block.segments, segment, repeat, depth + 1, currentPath), currentPath);
  });
}

export function moveBlock(list, index, offset) {
  const target = index + offset;
  if (target < 0 || target >= list.length) return false;
  [list[index], list[target]] = [list[target], list[index]];
  return true;
}
