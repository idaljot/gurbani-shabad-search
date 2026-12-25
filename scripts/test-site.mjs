/**
 * Rules the built site must always meet. Run after `npm run build`:
 *   node scripts/test-site.mjs
 * The weekly workbook job runs this before publishing, so a rule belongs here
 * only if breaking it is worse than skipping that week's update.
 */
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import path from 'node:path';
import { TAALS } from '../src/data/taals.js';
import { hasNotation, longDate, recentlyAdded } from '../src/data/apply-drafts.js';
import { GRID_TAALS, readCell, thekasFor } from '../src/lib/beat-grid.js';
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

// ---- Workbook notation (Ada Chautaal is not in the player; the page says so) ----
const beatCount = (taal) => GRID_TAALS[taal]?.vibhags.reduce((a, b) => a + b, 0);
const sections = Object.entries(drafts).flatMap(([id, d]) => d.versions.flatMap((v) => v.sections.map((s) => ({ id, v, ...s }))));
rule('grid taals agree with the tabla player', Object.keys(GRID_TAALS).filter((t) => t !== 'Ada Chautaal' && TAALS[t]?.vibhags.join() !== GRID_TAALS[t].vibhags.join()));
rule('workbook taals have a grid', sections.filter((s) => !beatCount(s.taal)).map((s) => `${s.id} ${s.taal}`));
rule('tempos fit the player', Object.entries(drafts).flatMap(([id, d]) => d.versions.filter((v) => v.tempo && !(v.tempo >= 40 && v.tempo <= 200)).map(() => id)));
const NOTE = "\\.?[SRGMPDNrgmdn]'?";
const CELL = new RegExp(`^(?:·|[-_]|\\*?(?:${NOTE}|\\((?:${NOTE}){2,}\\))\\*?)$`);
rule('every beat is a valid note or empty, one per beat of the taal', sections.flatMap((s) => s.cycles
  .filter((line) => line.split(' ').length !== beatCount(s.taal) || !line.split(' ').every((c) => CELL.test(c)) || !/[A-Za-z]/.test(line))
  .map((line) => `${s.id} "${line}"`)));
rule('thekas have one bol per beat, in Gurmukhi', sections.flatMap((s) => thekasFor(s.taal, s.v)
  .filter((t) => t.length !== beatCount(s.taal) || t.some((b) => !/^([\u0a00-\u0a7f]+|-)$/.test(b))).map((t) => `${s.id} ${t.join(' ')}`)));
rule('no beat is read as fewer notes than typed', sections.flatMap((s) => s.cycles.flatMap((l) => l.split(' ')))
  .filter((c) => c !== '·' && readCell(c).notes.length !== (c.match(/[A-Za-z_-]/g) || []).length));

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

// ---- Notation on pages ----
const shabadPage = (id) => read(`dist/shabad/${id}/index.html`);
const isDraftPage = (id) => shabadPage(id).includes('Draft for class');
const form = shabads.filter((s) => hasNotation(s) && !drafts[s.shabadId]);
rule('workbook notation is labelled as a draft, form notation is not', [
  ...Object.keys(drafts).filter((id) => !isDraftPage(id)), ...form.map((s) => s.shabadId).filter(isDraftPage)]);
rule('every beat in the data is on its page, in order', Object.entries(drafts).filter(([id, d]) => {
  const shown = [...shabadPage(id).matchAll(/data-beat="(\d+)" data-cell="([^"]*)"/g)].map(([, n, c]) => `${n}${c.replace(/&#39;/g, "'")}`);
  return shown.join(' ') !== d.versions.flatMap((v) => v.sections.flatMap((s) => s.cycles.flatMap((l) => l.split(' ').map((c, i) => `${i + 1}${c}`)))).join(' ');
}).map(([id]) => id));
const lines = (t) => t.replace(/\r\n?/g, '\n');
const unescape = (t) => t.replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&gt;/g, '>').replace(/&lt;/g, '<').replace(/&amp;/g, '&');
rule('form notation is shown as typed', form.filter((s) => ['sthayi', 'antara', 'alaap'].some((f) => (
  s[f] && !lines(unescape(shabadPage(s.shabadId))).includes(lines(s[f]).trim())))).map((s) => s.shabadId));
rule('replaced notation is never shown', [
  ...pages.filter((p) => /notation-history|savedAt/.test(read(path.join('dist', p)))),
  ...['src/pages', 'src/components', 'src/layouts', 'src/lib'].flatMap((d) => readdirSync(d, { recursive: true }).map((f) => path.join(d, f)))
    .filter((f) => statSync(f).isFile() && read(f).includes('notation-history'))]);

// ---- Counts and dates ----
const notated = index.filter((s) => s.hasNotation);
rule('notated counts agree', expect([
  ['home', read('dist/index.html').includes(`${notated.length} with sur`)],
  ['notated list', read('dist/notated/index.html').includes(`${notated.length} shabads with`)],
  ['data', notated.length === new Set([...Object.keys(drafts), ...form.map((s) => s.shabadId)]).size],
]));
const firstDates = json('src/data/first-notated.json');
rule('every notated shabad has the date it was first added', notated.filter((s) => !/^20\d\d-\d\d-\d\d$/.test(firstDates[s.id])).map((s) => s.id));
const newest = Object.values(firstDates).sort().at(-1);
const recent = recentlyAdded(notated.map((s) => ({ ...s, firstNotated: firstDates[s.id] })));
const homeList = read('dist/index.html').match(/id="recently-added"[\s\S]*?<\/section>/)?.[0] || '';
rule('the homepage lists the latest week of new shabads', [
  ...(homeList.includes(longDate(newest)) ? [] : [`${newest} is missing`]),
  ...(homeList.match(/\/shabad\//g)?.length === recent.length ? [] : ['wrong number listed']),
  ...recent.filter((s) => !homeList.includes(`/shabad/${s.id}/`)).map((s) => s.id)]);
const listed = JSON.parse(read('dist/notated/index.html').match(/id="notated-data">([\s\S]*?)<\/script>/)[1]).map((s) => s.firstNotated);
rule('the notated page is newest first', listed.join() === [...listed].sort().reverse().join() ? [] : ['out of order']);

console.log(failed ? `\n${failed} rule(s) broken` : '\nAll rules hold');
process.exit(failed ? 1 : 0);
