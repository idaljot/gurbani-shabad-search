// node --test scripts/test-notation.mjs — the form Sheet's merge, the grid and the dates.
import assert from 'node:assert/strict';
import test from 'node:test';
import { applyDrafts, recentlyAdded } from '../src/data/apply-drafts.js';
import { beatsOf, readCell, readWords, thekasFor } from '../src/lib/beat-grid.js';
import { addChanges, mergeNotation } from './fetch-notation.mjs';

const base = [{ shabadId: 'AAA' }, { shabadId: 'BBB' }];
const old = [
  { shabadId: 'AAA', sthayi: 'SSSS', antara: 'PPPP', taal: 'Kaherva', tempo: null, key: 'C#', alaap: null, notatedAt: '2026-11-01' },
  { shabadId: 'BBB', sthayi: null },
];
const notationOf = (list, id) => { const { shabadId, ...rest } = list.find((s) => s.shabadId === id); return rest; };

test('emptying the form Sheet, or failing to read it, removes nothing', () => {
  for (const sheet of [{}, null, { AAA: { sthayi: '', antara: '', taal: '' } }]) {
    assert.deepEqual(notationOf(mergeNotation(base, sheet, old).shabads, 'AAA'), notationOf(old, 'AAA'));
  }
});

test('a crawl that loses a shabad does not lose its notation', () => {
  assert.equal(notationOf(mergeNotation([base[1]], {}, old).shabads, 'AAA').sthayi, 'SSSS');
});

test('a form edit goes live, keeps what it leaves out, and saves the old copy', () => {
  const { shabads } = mergeNotation(base, { AAA: { sthayi: 'GG', notatedAt: '2027-01-01' }, BBB: { sthayi: 'MM' } }, old);
  assert.deepEqual(notationOf(shabads, 'AAA'), { ...notationOf(old, 'AAA'), sthayi: 'GG', notatedAt: '2027-01-01' });
  const history = {}, first = { AAA: '2026-11-01' };
  addChanges(old, shabads, history, first, '2027-01-02T00:00:00.000Z');
  addChanges(old, shabads, history, first, '2027-01-09T00:00:00.000Z');
  assert.equal(history.AAA.length, 1);
  assert.equal(history.AAA[0].notation.sthayi, 'SSSS');
  assert.deepEqual(first, { AAA: '2026-11-01', BBB: '2027-01-02' }); // an edit is not new
});

test('the workbook is shown over the form, which still fills the gaps', () => {
  const versions = [{ tab: 't', sections: [{ kind: 'sthayi', taal: 'Rupak', cycles: ['S S S S S S S'] }] }];
  const [a] = applyDrafts(old, { AAA: { notatedAt: 'x', versions } });
  assert.deepEqual([a.versions, a.taal, a.sthayi, a.antara, a.key], [versions, 'Rupak', null, 'PPPP', 'C#']);
});

test('recently added is the latest week, newest first', () => {
  const days = ['2026-11-01', '2026-12-18', '2026-12-25', '2026-12-19', null];
  assert.deepEqual(recentlyAdded(days.map((firstNotated) => ({ firstNotated }))).map((s) => s.firstNotated), ['2026-12-25', '2026-12-19']);
  assert.deepEqual(recentlyAdded([]), []);
});

test('taal marks sit on the vibhags', () => {
  const marks = (t) => beatsOf(t).filter((b) => b.starts).map((b) => b.n + b.mark).join(' ');
  assert.equal(marks('Teentaal'), '1X 52 90 133');
  assert.equal(marks('Kaherva'), '1X 50');
  assert.equal(marks('Dadra'), '1X 40');
  assert.equal(marks('Jhaptaal'), '1X 32 60 83');
  assert.equal(marks('Ektaal'), '1X 30 52 70 93 114');
  assert.equal(marks('Rupak'), '10 41 62');
  assert.equal(marks('Deepchandi'), '1X 42 80 113');
});

test('marks on notes', () => {
  assert.deepEqual(readCell("(.nS')").notes.map((n) => n.name), ['komal Ni (lower octave)', 'Sa (upper octave)']);
  assert.deepEqual(readCell('m').notes.map((n) => [n.letter, n.teevra, n.komal]), [['M', true, false]]);
  assert.equal(readCell('*N').star, 'before');
  assert.equal(readCell('S*').star, 'after');
  assert.equal(readCell('·').notes.length, 0);
  assert.deepEqual(readWords('Vi||~hir'), ['Vi', '', 'ਹਰਿ']);
  assert.deepEqual(thekasFor('Rupak', {}), [['ਤਿੰ', 'ਤਿੰ', 'ਨਾ', 'ਧਿੰ', 'ਨਾ', 'ਧਿੰ', 'ਨਾ']]);
});
