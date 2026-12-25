// The beat grid's taals, thekas and note marks. Used by NotationGrid.astro.
import gurmukhi from 'gurmukhi-utils';

// Marks and thekas are from the workbook's Taals tab (thekas in the GurbaniAkhar
// font's key codes, converted below). Separate from taals.js, which is what the
// tabla player plays. Beat counts must match TAALS in scripts/sync_workbook.py.
// `marks` line up with `vibhags`.
export const GRID_TAALS = {
  Teentaal: { vibhags: [4, 4, 4, 4], marks: ['X', '2', '0', '3'], thekas: ['Dw iDM iDM Dw Dw iDM iDM Dw Dw iqM iqM qw qw iDM iDM Dw'] },
  Kaherva: {
    vibhags: [4, 4], marks: ['X', '0'],
    thekas: ['Dw iDM iDM nw Dw iqM iqM nw', 'Dw gy nw iq nw ik iDM nw', 'Dw iqt k iq qk iqt iDM iDM'],
  },
  Dadra: { vibhags: [3, 3], marks: ['X', '0'], thekas: ['Dw iDM nw Dw iqM nw'] },
  Jhaptaal: { vibhags: [2, 3, 2, 3], marks: ['X', '2', '0', '3'], thekas: ['iDM nw iDM iDM nw iqM nw iDM iDM nw'] },
  Ektaal: {
    vibhags: [2, 2, 2, 2, 2, 2], marks: ['X', '0', '2', '0', '3', '4'],
    thekas: ['iDM iDM Dwgy iqrkt qU nw kq qw Dwgy iqrkt iDM nw'],
  },
  Rupak: { vibhags: [3, 2, 2], marks: ['0', '1', '2'], thekas: ['iqM iqM nw iDM nw iDM nw'] },
  // The Taals tab marks beat 11 with a 4; the owner chose 3 (2026-12-25).
  Deepchandi: { vibhags: [3, 4, 3, 4], marks: ['X', '2', '0', '3'], thekas: ['Dw iDM - Dw gy iqM - qw iqM - Dw gy iDM -'] },
  // Not in the Taals tab: its shabad's tab marks only the sam and has no theka.
  'Ada Chautaal': { vibhags: [2, 2, 2, 2, 2, 2, 2], marks: ['X'], thekas: [] },
};

const bol = (code) => (code === '-' ? '-' : gurmukhi.toUnicode(code));

/** The thekas to show for a taal: the tab's own if it has them, else the Taals tab's. */
export const thekasFor = (taal, version) =>
  (version.thekas?.[taal] || GRID_TAALS[taal].thekas).map((t) => t.split(' ').map(bol));

/** Beats of a taal: number, taal mark, and whether a vibhag starts there. */
export function beatsOf(taal) {
  const { vibhags, marks } = GRID_TAALS[taal];
  return vibhags.flatMap((size, v) => Array.from({ length: size }, (_, i) => ({
    starts: i === 0, mark: i === 0 ? marks[v] || '' : '',
  }))).map((b, i) => ({ ...b, n: i + 1 }));
}

const NAMES = { S: 'Sa', R: 'Re', G: 'Ga', M: 'Ma', P: 'Pa', D: 'Dha', N: 'Ni' };

/** "(S'n)" -> the notes sharing that beat. "·" (nothing typed) -> no notes. */
export function readCell(cell) {
  const [, before, body, after] = cell.match(/^(\*?)(.*?)(\*?)$/);
  const notes = body === '·' ? [] : [...body.matchAll(/(\.?)([SRGMPDNrgmdn_-])('?)/g)].map(([, low, letter, high]) => {
    const upper = letter.toUpperCase();
    const teevra = letter === 'm';
    const komal = !teevra && letter !== upper;
    return {
      letter: upper, komal, teevra, low: Boolean(low), high: Boolean(high),
      name: NAMES[upper]
        ? [komal && 'komal', teevra && 'teevra', NAMES[upper], low && '(lower octave)', high && '(upper octave)'].filter(Boolean).join(' ')
        : 'held',
    };
  });
  return { notes, star: before ? 'before' : after ? 'after' : '' };
}

/** Words typed under a row. "~" marks one typed in the GurbaniAkhar font. */
export const readWords = (line) =>
  (line ? line.split('|').map((w) => (w.startsWith('~') ? gurmukhi.toUnicode(w.slice(1)) : w)) : null);
