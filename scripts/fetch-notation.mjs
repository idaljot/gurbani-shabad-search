/**
 * fetch-notation.mjs
 * ------------------
 * Reads the committed src/data/shabads-base.json (produced by
 * fetch-base.mjs — this script never touches the GurbaniNow API), fetches
 * ONLY the notation Google Sheet, merges Taal/Tempo/Key/Sthayi/Antara/Alaap
 * onto the base data, and writes the final src/data/shabads.json.
 *
 * This is the fast, routine script — one CSV fetch, no crawl — meant to
 * run every time someone submits new notation through the form (multiple
 * times a week). For the interactive version with a pre-publish diff and
 * confirmation prompt, use `npm run publish-notation` instead, which
 * imports fetchNotation() and mergeNotation() from this file.
 *
 * Run it with:  npm run fetch-notation
 */

import { readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';

const BASE_FILE = path.join('src', 'data', 'shabads-base.json');
const OUT_FILE = path.join('src', 'data', 'shabads.json');
export const HISTORY_FILE = path.join('src', 'data', 'notation-history.json');
export const FIRST_FILE = path.join('src', 'data', 'first-notated.json');

// Your published Google Sheet (Form responses), CSV format.
// The original sheet got corrupted; the form was remapped to a new sheet on
// 2026-07-06 — this URL points at that replacement.
const SHEET_CSV_URL =
  'https://docs.google.com/spreadsheets/d/e/2PACX-1vTOoQ5b4OoX5FDij7GProOjg5j-HeD_C76ryLQpYldkZRYeO4xnUdn_D7kAm4mVGyMrbQwiOqFsOCo_/pub?output=csv';

/**
 * Minimal CSV parser that correctly handles quoted fields containing commas
 * and newlines (notation blocks are multi-line, so this matters).
 */
function parseCSV(text) {
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQuotes) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; }
        else inQuotes = false;
      } else field += c;
    } else {
      if (c === '"') inQuotes = true;
      else if (c === ',') { row.push(field); field = ''; }
      else if (c === '\r') { /* ignore */ }
      else if (c === '\n') { row.push(field); rows.push(row); row = []; field = ''; }
      else field += c;
    }
  }
  if (field.length > 0 || row.length > 0) { row.push(field); rows.push(row); }
  return rows;
}

// Google Forms writes its own locale timestamp format into this column;
// normalize to ISO so the homepage can sort "recently notated" shabads.
// The sheet's locale is day-first ("06/07/2026 00:54:03" = 6 July), which
// `new Date()` would misread as month-first (June 7), so parse it explicitly.
// Anything else (e.g. ISO) falls back to `new Date()`.
export function parseTimestamp(raw) {
  if (!raw) return null;
  const m = raw.trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$/);
  let d;
  if (m) {
    const [, day, month, year, hh = 0, mm = 0, ss = 0] = m.map((v) => v && Number(v));
    d = new Date(year, month - 1, day, hh, mm, ss);
    // Reject impossible dates (e.g. 31/02) rather than letting them roll over.
    if (d.getDate() !== day || d.getMonth() !== month - 1) return null;
  } else {
    d = new Date(raw);
  }
  return Number.isNaN(d.getTime()) ? null : d.toISOString();
}

/**
 * Fetches the notation sheet and returns a map:
 * shabadId -> {taal, tempo, key, sthayi, antara, alaap, notatedAt}.
 * Matches columns by header NAME (not position), so reordering form fields
 * (or adding new ones, like Key/Alaap) won't break it.
 *
 * Returns null if the sheet can't be reached OR can't be parsed into
 * anything usable (no "Shabad ID" column) — either way, the caller should
 * treat this as "couldn't get valid data" rather than "sheet is empty",
 * since blindly proceeding with an unparseable sheet would silently wipe
 * every shabad's notation on the next merge.
 */
export async function fetchNotation() {
  let text;
  try {
    const res = await fetch(SHEET_CSV_URL);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    text = await res.text();
  } catch (err) {
    console.warn(`\nCould not fetch notation sheet (${err.message}).`);
    return null;
  }

  const rows = parseCSV(text);
  if (rows.length === 0) return {};

  const header = rows[0].map((h) => h.trim().toLowerCase());
  const col = (name) => header.findIndex((h) => h.includes(name));
  const idCol = col('shabad id');
  const sthayiCol = col('sthayi');
  const antaraCol = col('antara');
  const taalCol = col('taal');
  const tempoCol = col('tempo');
  const keyCol = col('key');
  const alaapCol = col('alaap');
  const timestampCol = col('timestamp');

  if (idCol === -1) {
    console.warn('\nNotation sheet has no "Shabad ID" column — treating as unreachable rather than risk wiping every shabad\'s notation.');
    return null;
  }

  const map = {};
  for (let r = 1; r < rows.length; r++) {
    const row = rows[r];
    const id = (row[idCol] || '').trim();
    if (!id) continue;
    // Last submission wins if the same shabad is submitted more than once.
    map[id] = {
      sthayi: sthayiCol !== -1 ? (row[sthayiCol] || '') : '',
      antara: antaraCol !== -1 ? (row[antaraCol] || '') : '',
      taal: taalCol !== -1 ? (row[taalCol] || '').trim() : '',
      tempo: tempoCol !== -1 ? (row[tempoCol] || '').trim() : '',
      key: keyCol !== -1 ? (row[keyCol] || '').trim() : '',
      alaap: alaapCol !== -1 ? (row[alaapCol] || '') : '',
      notatedAt: parseTimestamp(timestampCol !== -1 ? row[timestampCol] : null),
    };
  }
  return map;
}

const NOTATION_FIELDS = ['sthayi', 'antara', 'taal', 'tempo', 'key', 'alaap'];

function hasNotation(n) {
  return Boolean(n && (n.sthayi || n.antara || n.taal || n.key || n.alaap));
}

/**
 * Merges the form Sheet onto the base shabads. Notation is never removed: a
 * shabad, or a field, that the Sheet no longer has keeps what
 * `existingShabads` (the committed shabads.json) holds. That covers an emptied
 * Sheet ({}), an unreachable one (null), and a crawl that lost a shabad.
 */
export function mergeNotation(base, notation, existingShabads = []) {
  const existingMap = new Map(existingShabads.map((s) => [s.shabadId, s]));
  const known = new Set(base.map((s) => s.shabadId));
  const dropped = existingShabads.filter((s) => hasNotation(s) && !known.has(s.shabadId));
  let notationCount = 0;

  const shabads = [...base, ...dropped].map((shabad) => {
    const old = existingMap.get(shabad.shabadId) || {};
    const fresh = notation?.[shabad.shabadId];
    const source = hasNotation(fresh) ? fresh : old;
    const notated = hasNotation(source);
    if (notated) notationCount++;

    const merged = { ...shabad };
    for (const field of NOTATION_FIELDS) {
      merged[field] = source[field]?.trim() ? source[field] : old[field] || null;
    }
    merged.notatedAt = notated ? (source.notatedAt || old.notatedAt || null) : null;
    return merged;
  });

  return { shabads, notationCount };
}

/**
 * Saves every replaced form notation to the add-only history file, and the day
 * each newly notated shabad first got its notation.
 */
export async function recordChanges(oldShabads, newShabads, now = new Date().toISOString()) {
  const load = async (file) => JSON.parse(await readFile(file, 'utf-8').catch(() => '{}'));
  const history = await load(HISTORY_FILE);
  const first = await load(FIRST_FILE);
  addChanges(oldShabads, newShabads, history, first, now);
  await writeFile(HISTORY_FILE, JSON.stringify(history, null, 1) + '\n', 'utf-8');
  await writeFile(FIRST_FILE, JSON.stringify(first, null, 1) + '\n', 'utf-8');
}

export function addChanges(oldShabads, newShabads, history, first, now) {
  const pick = (s) => Object.fromEntries(
    ['sthayi', 'antara', 'alaap', 'taal', 'tempo', 'key', 'notatedAt'].filter((k) => s[k]).map((k) => [k, s[k]]));
  const oldMap = new Map(oldShabads.map((s) => [s.shabadId, s]));
  for (const s of newShabads) {
    if (!hasNotation(s)) continue;
    const old = oldMap.get(s.shabadId);
    if (!hasNotation(old)) first[s.shabadId] ??= now.slice(0, 10);
    else if (NOTATION_FIELDS.some((f) => (old[f] || null) !== s[f])) {
      const entries = (history[s.shabadId] ??= []);
      const notation = pick(old);
      if (!entries.some((e) => e.source === 'form' && JSON.stringify(e.notation) === JSON.stringify(notation))) {
        entries.push({ savedAt: now, source: 'form', notation });
      }
    }
  }
}

async function main() {
  const base = JSON.parse(await readFile(BASE_FILE, 'utf-8'));

  const notation = await fetchNotation();
  if (notation === null) console.warn('Keeping the existing notation in src/data/shabads.json.');
  // Without this file nothing can be kept, so failing to read it stops the run.
  const existingShabads = JSON.parse(await readFile(OUT_FILE, 'utf-8'));

  const { shabads, notationCount } = mergeNotation(base, notation, existingShabads);
  await recordChanges(existingShabads, shabads);
  await writeFile(OUT_FILE, JSON.stringify(shabads), 'utf-8');

  console.log(`\nDone. Wrote ${shabads.length} shabads to ${OUT_FILE}`);
  console.log(`${notationCount} of them have Sur/Taal notation.`);
  console.log('Commit this file to git so the site builds without depending on live services.');
}

// Only run the CLI flow when this file is executed directly (`node
// scripts/fetch-notation.mjs`), not when publish-notation.mjs imports
// fetchNotation()/mergeNotation() from it.
if (import.meta.url === `file://${process.argv[1]}`) {
  main().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
