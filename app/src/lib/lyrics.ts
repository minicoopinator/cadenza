export interface LyricLine {
  time: number;
  text: string;
}

const TIME = /\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/g;

/** Parse plain or LRC text. Metadata tags and empty lines are ignored. */
export function parseLyrics(text: string): { lines: LyricLine[]; synced: boolean } {
  const lines: LyricLine[] = [];
  let offset = 0;
  let synced = false;
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    const offsetTag = line.match(/^\[offset:([+-]?\d+)\]$/i);
    if (offsetTag) { offset = Number(offsetTag[1]) / 1000; continue; }
    TIME.lastIndex = 0;
    const stamps = [...line.matchAll(TIME)];
    if (!stamps.length) continue;
    const body = line.replace(TIME, "").trim();
    if (!body) continue;
    synced = true;
    for (const stamp of stamps) {
      const minutes = Number(stamp[1]);
      const seconds = Number(stamp[2]);
      const fraction = stamp[3] ? Number(stamp[3]) / 10 ** stamp[3].length : 0;
      const time = minutes * 60 + seconds + fraction + offset;
      if (time >= 0) lines.push({ time, text: body });
    }
  }
  lines.sort((a, b) => a.time - b.time);
  return { lines, synced };
}

export function activeLine(lines: LyricLine[], position: number) {
  let low = 0;
  let high = lines.length - 1;
  let found = -1;
  while (low <= high) {
    const middle = (low + high) >> 1;
    if (lines[middle].time <= position) { found = middle; low = middle + 1; }
    else high = middle - 1;
  }
  return found;
}
