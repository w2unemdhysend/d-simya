// Spaced repetition of the trainers' mistakes. Only what went wrong is kept: a mistake comes back the same day, then
// after 1, 3, 7, 16 and 35 days while it is answered right; after that it counts as learned and is dropped.
// state: {items: {"<trainer>:<key>": {box, due, bad, at}}, gone: {"<trainer>:<key>": at}, days: {"YYYY-MM-DD": answers}}
// at: when it was last answered (seconds); gone: when it was learned, so an older copy from another phone does not bring it back
export const STEPS = [0, 1, 3, 7, 16, 35];
const KEEP_GONE = 120 * 86400;
const plus = (day, n) => new Date(Date.parse(day + 'T12:00:00Z') + n * 86400000).toISOString().slice(0, 10);

export const empty = () => ({ items: {}, gone: {}, days: {} });
export function grade(state, trainer, key, ok, today, at = Math.floor(Date.now() / 1000)) {
  const id = trainer + ':' + key, it = state.items[id];
  state.days[today] = (state.days[today] || 0) + 1;
  if (!ok) { state.items[id] = { box: 0, due: today, bad: ((it && it.bad) || 0) + 1, at }; if (state.gone) delete state.gone[id]; return state; }
  if (!it) return state;   // right the first time: nothing to repeat
  const box = it.box + 1;
  if (box >= STEPS.length) drop(state, id, at);
  else state.items[id] = { ...it, box, due: plus(today, STEPS[box]), at };
  return state;
}
// no longer to be repeated
export function drop(state, id, at = Math.floor(Date.now() / 1000)) { delete state.items[id]; (state.gone = state.gone || {})[id] = at; return state; }
// the keys of a trainer due by today, the oldest first (all trainers when trainer is null)
export function due(state, trainer, today) {
  return Object.entries(state.items).filter(([id, it]) => it.due <= today && (!trainer || id.startsWith(trainer + ':')))
    .sort((a, b) => (a[1].due < b[1].due ? -1 : a[1].due > b[1].due ? 1 : b[1].bad - a[1].bad))
    .map(([id]) => { const i = id.indexOf(':'); return { trainer: id.slice(0, i), key: id.slice(i + 1) }; });
}
// days in a row (up to today, or up to yesterday while today is not done yet) with at least `goal` answers
export function streak(state, today, goal = 10) {
  let n = 0, d = (state.days[today] || 0) >= goal ? today : plus(today, -1);
  while ((state.days[d] || 0) >= goal && n < 3650) { n++; d = plus(d, -1); }
  return n;
}
// drop what is long over (days older than 60, notes about words learned 120 days ago) so the record stays small
export function tidy(state, today) {
  const cut = plus(today, -60);
  for (const d of Object.keys(state.days)) if (d < cut) delete state.days[d];
  const old = Date.parse(today + 'T12:00:00Z') / 1000 - KEEP_GONE;
  for (const [id, at] of Object.entries(state.gone || {})) if (at < old) delete state.gone[id];
  return state;
}

/* ---------------- the same record on several phones ---------------- */
// Takes over what `other` knows better: for each item the later answer wins, whatever it was. Nothing is ever removed
// because it is missing in `other` (that copy may be older or cut short). Returns whether anything changed.
export function merge(state, other) {
  let changed = false;
  const gone = (state.gone = state.gone || {});
  const mine = (id) => (state.items[id] ? state.items[id].at || 0 : id in gone ? gone[id] : -1);
  for (const [id, it] of Object.entries((other && other.items) || {})) if ((it.at || 0) > mine(id)) { state.items[id] = it; delete gone[id]; changed = true; }
  for (const [id, at] of Object.entries((other && other.gone) || {})) if (at > mine(id)) { drop(state, id, at); changed = true; }
  for (const [d, n] of Object.entries((other && other.days) || {})) if (n > (state.days[d] || 0)) { state.days[d] = n; changed = true; }
  return changed;
}
// For Telegram's cloud, where one record holds 4 096 characters: the items spread over PARTS texts by their id, so an
// answer changes one part. A line per item: id, box (or "-": learned), due day, mistakes, at. If a part is full, the
// oldest answers stay on the phone only.
export const PARTS = 16;
const LIMIT = 4000, bytes = (x) => new TextEncoder().encode(x).length;
const partOf = (id) => { let h = 0; for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0; return h % PARTS; };
const dayNo = (d) => Math.round(Date.parse(d + 'T00:00:00Z') / 86400000), n36 = (n) => Number(n || 0).toString(36);
export function pack(state) {
  const lines = [...Object.entries(state.items).map(([id, it]) => [id, it.at || 0, `${id}\t${it.box}\t${n36(dayNo(it.due))}\t${it.bad}\t${n36(it.at)}`]),
    ...Object.entries(state.gone || {}).map(([id, at]) => [id, at, `${id}\t-\t\t\t${n36(at)}`])].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  const parts = Array.from({ length: PARTS }, () => []), size = parts.map(() => 0);
  for (const [id, , line] of lines) { const p = partOf(id), n = bytes(line) + 1; if (size[p] + n <= LIMIT) { parts[p].push(line); size[p] += n; } }
  return parts.map((p) => p.join('\n'));
}
export function unpack(parts) {
  const out = { items: {}, gone: {} };
  for (const line of parts.flatMap((p) => String(p || '').split('\n'))) {
    const [id, box, due, bad, at] = line.split('\t'), when = parseInt(at, 36), day = parseInt(due, 36);
    if (!/^[a-z]+:./.test(id) || !Number.isFinite(when)) continue;
    if (box === '-') out.gone[id] = when;
    else if (/^\d$/.test(box) && Number.isFinite(day)) out.items[id] = { box: Number(box), due: new Date(day * 86400000).toISOString().slice(0, 10), bad: Number(bad) || 1, at: when };
  }
  return out;
}
