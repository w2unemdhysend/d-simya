// The mistakes to repeat: one record for «Тренажери» and «Leben in Deutschland», on this phone and in Telegram's cloud,
// so another phone goes on where this one stopped. The rules (what wins, how it is split into records) are in srs.js.
import { tg, load, store } from '../../igry/kit.js';
import * as srs from './srs.js?v=b891fad3';

const KEY = 'a1-trener', PARTS = Array.from({ length: srs.PARTS }, (_, i) => `${KEY}-${i}`);
const cloud = tg && tg.CloudStorage && tg.isVersionAtLeast && tg.isVersionAtLeast('6.9') ? tg.CloudStorage : null;
const ask = (method, ...args) => new Promise((res) => { try { cloud[method](...args, (err, v) => res(err ? null : v)); } catch (e) { res(null); } });

export const book = Object.assign(srs.empty(), load(KEY) || {});

let timer = null;
// Keeps an answer: on the phone at once, in the cloud a moment later (or the next time a page with the record opens)
export function save(today) {
  srs.merge(book, load(KEY));   // the other page may have written since this one was opened (Back shows the old page again)
  srs.tidy(book, today); store(KEY, book);
  clearTimeout(timer); timer = setTimeout(sync, 800);
}
// Reads the cloud, puts both sides together and writes only the parts that differ. A cloud that does not answer is left
// as it is. Returns whether something new came from it.
export async function sync() {
  const got = cloud && await ask('getItems', [KEY, ...PARTS]);
  if (!got) return false;
  let old = null; try { old = JSON.parse(got[KEY] || 'null'); } catch (e) { /* broken */ }   // the single record from before December 2026
  const a = srs.merge(book, srs.unpack(PARTS.map((k) => got[k]))), b = srs.merge(book, old);
  if (a || b) store(KEY, book);
  const done = await Promise.all(srs.pack(book).map((text, i) => text === (got[PARTS[i]] || '') || ask('setItem', PARTS[i], text)));
  if (got[KEY] && done.every(Boolean)) ask('removeItem', KEY);
  return a || b;
}
