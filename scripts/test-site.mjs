/**
 * Rules the built site must always meet. Run after `npm run build`:
 *   node scripts/test-site.mjs
 * The weekly workbook job runs this before publishing, so a rule belongs here
 * only if breaking it is worse than skipping that week's update.
 */
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { TAALS } from '../src/data/taals.js';
import { foldLetters, toFirstLetters } from '../src/lib/first-letters.js';

const read = (f) => readFileSync(f, 'utf8');
const json = (f) => JSON.parse(read(f));
const index = json('dist/search-index.json');
const drafts = json('src/data/draft-notation.json');
const shabads = json('src/data/shabads.json');

let failed = 0;
function rule(name, problems) {
  const list = [...problems];
  if (list.length) failed++;
  console.log(`${list.length ? 'FAIL' : 'ok  '} ${name}${list.length ? ` (${list.length}): ${list.slice(0, 5).join('; ')}` : ''}`);
}
const expect = (cases) => cases.filter(([, ok]) => !ok).map(([label]) => label);

// ---- Data ----
const ids = index.map((s) => s.id);
rule('shabad IDs are unique and well formed', ids.filter((id, i) => ids.indexOf(id) !== i || !/^[A-Z0-9]{3}$/.test(id)));
rule('every shabad has text, raag and writer', index.filter((s) => !s.preview || !s.raag || !s.writer || !s.lines.length).map((s) => s.id));
rule('no HTML in shabad text', index.filter((s) => /[<>]/.test(JSON.stringify(s))).map((s) => s.id));
rule('no shabads lost', index.length < 12000 ? [`only ${index.length}`] : []);

// ---- Drafts (LX8's taal is explained on its page; 25S holds two labelled sets) ----
rule('draft taals work in the tabla player', Object.keys(drafts).filter((id) => id !== 'LX8' && !TAALS[drafts[id].taal]));
rule('draft tempos fit the player', Object.keys(drafts).filter((id) => drafts[id].tempo && !(drafts[id].tempo >= 40 && drafts[id].tempo <= 200)));
const NOTE = "\\.?[SRGMPDNrgmdn]'?";
const LINE = new RegExp(`^(?:\\*?(?:${NOTE}|\\((?:${NOTE})+\\)|[-_])\\*?| )+$`);
const badLines = [];
for (const [id, d] of Object.entries(drafts)) {
  for (const line of `${d.sthayi || ''}\n${d.antara || ''}`.split('\n')) {
    if (!line || (id === '25S' && /^\d, \d \(\w+\)$/.test(line))) continue;
    if (!LINE.test(line)) { badLines.push(`${id} "${line}"`); continue; }
    const beats = line.replace(/\([^)]*\)/g, 'x').replace(/[.'* ]/g, '').length;
    const cycle = TAALS[id === 'LX8' ? 'Deepchandi' : d.taal]?.beats.length; // both 14 beats
    if (beats > cycle) badLines.push(`${id} "${line}" has ${beats} beats`);
  }
}
rule('draft lines are valid notes and fit the taal', badLines);

// ---- Search ----
rule('search accepts Roman, Gurmukhi and pasted lines', expect([
  ['kmrns', toFirstLetters('kmrns') === 'ਕਮਰਨਸ'],
  ['spaces', toFirstLetters(' k m r n s ') === 'ਕਮਰਨਸ'],
  ['ਕਮਰਨਸ', toFirstLetters('ਕਮਰਨਸ') === 'ਕਮਰਨਸ'],
  ['ਕ ਮ ਰ', toFirstLetters('ਕ ਮ ਰ') === 'ਕਮਰ'],
  ['full line', toFirstLetters('ਕਲ ਮਹਿ ਰਾਮ ਨਾਮੁ ਸਾਰੁ ॥') === 'ਕਮਰਨਸ'],
  ['one word', toFirstLetters('ਮਹਿ') === 'ਮ'],
  ['vowels', toFirstLetters('ਆਪੇ ਇਕੁ ਉਤਮ') === 'ਅੲੳ'],
  ['nukta', toFirstLetters('Sz') === foldLetters('ਸ਼ਜ਼') && toFirstLetters('S') === 'ਸ'],
  ['symbols', toFirstLetters('!?#') === ''],
]));
const typeable = new Set(toFirstLetters("aAeEsShkKgGcCjJztTfFxqQdDnpPbBmXrlLvVZ<|\\0123456789"));
const isLetter = (c) => !/[\u0a01-\u0a03\u0a3e-\u0a4d]/.test(c); // a few source lines start with a stray vowel sign
rule('every first letter can be typed', new Set(index.flatMap((s) => s.lines.flatMap((l) => [...foldLetters(l.fl)].filter((c) => isLetter(c) && !typeable.has(c))))));

// ---- Pages ----
const pages = readdirSync('dist', { recursive: true }).filter((f) => f.endsWith('.html'));
const broken = new Set(), junk = [], headings = [], external = new Set(), leaks = [];
const checked = new Set();
for (const page of pages) {
  const html = read(path.join('dist', page));
  const body = html.replace(/<(script|style)\b[\s\S]*?<\/\1>/g, '');
  const tags = html.replace(/(<script\b[^>]*>)[\s\S]*?<\/script>/g, '$1');
  for (const [, url] of tags.matchAll(/\s(?:href|src)="([^"]*)"/g)) {
    if (/^(https?:|#|data:)/.test(url)) continue;
    const file = decodeURIComponent(url.replace(/&#38;|&amp;/g, '&').split(/[?#]/)[0]);
    if (checked.has(file)) continue;
    checked.add(file);
    const target = path.join('dist', file);
    if (!existsSync(target) || (statSync(target).isDirectory() && !existsSync(path.join(target, 'index.html')))) broken.add(`${file} in ${page}`);
  }
  for (const [, url] of html.matchAll(/<(?:script|img|iframe)\b[^>]*\ssrc="(https?:[^"]*)"/g)) external.add(url);
  if (/>[^<]*\b(undefined|NaN|\[object Object\])\b/.test(body) || />\s*null\s*</.test(body)) junk.push(page);
  if ((body.match(/<h1\b/g) || []).length !== 1 || !/<title>[^<]+<\/title>/.test(html)) headings.push(page);
  if (/[\w.]+@gmail\.com|docs\.google\.com\/spreadsheets/.test(html)) leaks.push(page);
}
rule('internal links and files exist', broken);
rule('nothing loads from other sites', external);
rule('no "undefined" or "null" on pages', junk);
rule('every page has a title and one main heading', headings);
rule('no private email or workbook link on pages', leaks);
rule('every shabad has a page', ids.filter((id) => !existsSync(`dist/shabad/${id}/index.html`)));
rule('unknown addresses get a "not found" page', existsSync('dist/404.html') ? [] : ['dist/404.html is missing']);

const isDraftPage = (id) => read(`dist/shabad/${id}/index.html`).includes('Draft for class');
const published = shabads.filter((s) => (s.sthayi || s.antara) && !drafts[s.shabadId]).map((s) => s.shabadId);
rule('drafts are labelled, published notation is not', [
  ...Object.keys(drafts).filter((id) => !isDraftPage(id)), ...published.filter(isDraftPage)]);
const count = index.filter((s) => s.hasNotation).length;
rule('notated counts agree', expect([
  ['home', read('dist/index.html').includes(`${count} with sur`)],
  ['notated list', read('dist/notated/index.html').includes(`${count} shabads with`)],
]));

console.log(failed ? `\n${failed} rule(s) broken` : '\nAll rules hold');
process.exit(failed ? 1 : 0);
