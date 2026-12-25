#!/usr/bin/env python3
"""Weekly, unattended sync: class workbook -> src/data/draft-notation.json.

Run by .github/workflows/sync-workbook.yml. Nobody reviews the result first, so:

NOTHING IS EVER REMOVED. A deleted, emptied, hidden or renamed tab changes
nothing. An edit replaces that tab's notation, however short it is; a section or
version it leaves out keeps its last saved copy. A tab that can't be read keeps
what is on the site, and /workbook/ says why. Replaced notation goes to
src/data/notation-history.json, which is add-only and never shown.

READING A TAB. One cell under a beat number is one beat. A tab needs a taal and a
row of beat numbers above its notes; notes without beat numbers are held back.
Each row keeps the beat it is typed on. A row that carries on where the last one
stopped joins the same cycle. "Sthayi" and "Antara" labels start sections; a
second Sthayi starts another version. A label can name its own taal.

ONLY WHAT CHANGED. data/workbook-tabs.json holds a fingerprint of every tab. A tab
is read again only when its fingerprint or READER_VERSION changes, or when last
time it could not be matched or read in full.

WHICH SHABAD. A Shabad ID or link in the tab, then the match saved in
data/workbook-tabs.json, then a search by title (match_shabad.py), which is saved
so that it never changes by itself.

Usage: WORKBOOK_URL=... python3 scripts/sync_workbook.py [--file x.xlsx] [--dry-run]
Standard library only. Never writes shabads.json.
"""
import argparse, copy, datetime, difflib, hashlib, io, json, os, re, sys, unicodedata
import urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import match_shabad

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / 'src/data/draft-notation.json'
STATUS = ROOT / 'src/data/workbook-status.json'
HISTORY = ROOT / 'src/data/notation-history.json'
FIRST = ROOT / 'src/data/first-notated.json'
KNOWN = ROOT / 'data/workbook-tabs.json'
SHABADS = ROOT / 'src/data/shabads.json'

# Raise this with every change to how a tab is read or matched (including
# match_shabad.py): it makes the next run read every tab again. A test enforces it.
READER_VERSION = 1

REFERENCE_TABS = {'Mapping', 'Test Sheet', 'Taals'}
REST = '·'  # a beat with nothing typed on it

# name used on the site: (beats, spellings; the odd-looking ones are the
# GurbaniAkhar font's key codes for the Gurmukhi name). Keep in step with
# src/lib/beat-grid.js.
TAALS = {
    'Ada Chautaal': (14, r'(?i:\bar?da ?ch(?:a|o)u?ta+l)'),
    'Teentaal': (16, r'iqMnqwl|(?i:teen ?taal|tintal|teental)'),
    'Kaherva': (8, r'kihrvw|(?i:kaherva|keherva|keherwa|kehrwa|kaharwa|kehrva)'),
    'Rupak': (7, r'rUpk|(?i:r(?:u|oo)pak)'),
    'Ektaal': (12, r'iekqwl|(?i:\bek ?taal|ektal)'),
    'Dadra': (6, r'dwdrw|(?i:dadra)'),
    'Deepchandi': (14, r'dIpcMdI|(?i:deepchandi|dipchandi)'),
    'Jhaptaal': (10, r'Jpqwl|(?i:jhap ?taal|jhaptal)'),
}
NO_PLAYER = {'Ada Chautaal'}
SIDE_NOTE = re.compile(r'(?i)^(aroh|avroh|arohi|avrohi|akhaa?r|mukh ang)\b')
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


class Skip(Exception):
    """The tab cannot be read; the message is shown on /workbook/."""


class Akhar(str):
    """Text typed in a GurbaniAkhar-layout font, so "hir" means ਹਰਿ."""


# ---------- reading the workbook ----------

def column(ref):
    n = 0
    for ch in re.match('[A-Z]+', ref)[0]:
        n = n * 26 + ord(ch) - 64
    return n - 1


def column_name(c):
    return (chr(64 + c // 26) if c >= 26 else '') + chr(65 + c % 26)


def akhar_styles(z):
    """Cell style numbers whose font is a GurbaniAkhar-layout one."""
    if 'xl/styles.xml' not in z.namelist():
        return set()
    xml = ET.fromstring(z.read('xl/styles.xml'))
    fonts = [(f.find(NS + 'name').get('val') if f.find(NS + 'name') is not None else '')
             for f in xml.find(NS + 'fonts')] if xml.find(NS + 'fonts') is not None else []
    formats = xml.find(NS + 'cellXfs')
    return {str(i) for i, x in enumerate(formats if formats is not None else [])
            if int(x.get('fontId', 0)) < len(fonts)
            and re.search('(?i)amr ?lipi|akhar|gurbani', fonts[int(x.get('fontId', 0))] or '')}


def read_workbook(data):
    """-> [(tab name, {row number: {column: text}})], visible tabs only."""
    z = zipfile.ZipFile(io.BytesIO(data))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        shared = [''.join(t.text or '' for t in si.iter(NS + 't'))
                  for si in ET.fromstring(z.read('xl/sharedStrings.xml'))]
    akhar = akhar_styles(z)
    tabs = []
    for sheet in ET.fromstring(z.read('xl/workbook.xml')).find(NS + 'sheets'):
        if sheet.get('state', 'visible') != 'visible':
            continue
        target = rels[sheet.get(REL)].lstrip('/')
        xml = ET.fromstring(z.read(target if target.startswith('xl/') else 'xl/' + target))
        rows = {}
        for r in xml.iter(NS + 'row'):
            cells = {}
            for c in r.findall(NS + 'c'):
                v = c.find(NS + 'v')
                if c.get('t') == 'inlineStr':
                    text = ''.join(t.text or '' for t in c.iter(NS + 't'))
                elif v is None or v.text is None:
                    continue
                else:
                    text = shared[int(v.text)] if c.get('t') == 's' else re.sub(r'\.0$', '', v.text)
                if text.strip():
                    cells[column(c.get('r'))] = (Akhar if c.get('s') in akhar else str)(text.strip())
            if cells:
                rows[int(r.get('r'))] = cells
        tabs.append((sheet.get('name'), rows))
    return tabs


def fingerprint(rows):
    flat = [[r, sorted(cells.items())] for r, cells in sorted(rows.items())]
    return hashlib.sha256(json.dumps(flat, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------- notes ----------

NOTE = re.compile("(\\.?)([SRGMPDN])([\u0300-\u036f]*)('?)")


def convert_cell(text):
    """One beat, e.g. 'Ṡ͜N̲' -> "(S'n)". Raises ValueError on anything unknown."""
    if text in ('-', '_'):
        return text
    s = unicodedata.normalize('NFD', text).replace('\u035c', '').replace(' ', '').replace('\u2019', "'")
    pre, s, post = re.fullmatch(r'(\*?)(.*?)(\*?)', s, re.S).groups()
    notes, pos = [], 0
    while pos < len(s):
        m = NOTE.match(s, pos)
        if not m:
            raise ValueError(text)
        dot, letter, marks, tick = m.groups()
        marks = set(marks)
        komal, teevra = marks & {'\u0332', '\u0331'}, marks & {'\u0365', '\u030d'}
        low, high = dot or '\u0323' in marks, tick or '\u0307' in marks
        if (marks - set('\u0332\u0331\u0365\u030d\u0323\u0307')
                or (komal and letter not in 'RGDN') or (teevra and letter != 'M') or (low and high)):
            raise ValueError(text)
        notes.append(('.' if low else '') + (letter.lower() if komal or teevra else letter) + ("'" if high else ''))
        pos = m.end()
    if not notes:
        raise ValueError(text)
    return pre + (notes[0] if len(notes) == 1 else '(' + ''.join(notes) + ')') + post


def note_or_none(text):
    try:
        return None if isinstance(text, Akhar) and text not in '-_' else convert_cell(text)
    except ValueError:
        return None


# ---------- one tab ----------

def taal_in(texts):
    found = {name for t in texts for name, (_, rx) in TAALS.items() if re.search(rx, t)}
    if len(found) > 1:
        raise Skip('It names more than one taal in the same place: ' + ', '.join(sorted(found)) + '.')
    return found.pop() if found else None


def label_in(cells):
    """-> (column, 'sthayi' or 'antara', number such as "3, 4") or None. Allows misspelling."""
    for c, text in sorted(cells.items()):
        word = re.match(r'[A-Za-z]+', text)
        if not word or isinstance(text, Akhar) or len(text) > 40:
            continue
        w = word[0].lower()
        for kind, names in (('sthayi', ('sthayi', 'sthai', 'asthai', 'asthayi')), ('antara', ('antara', 'antra'))):
            exact = w in names + ('sithayi',)
            if not exact and re.search('[A-Za-z]', text[word.end():]) and not taal_in([text]):
                continue  # a title such as "Antar ki gat"
            if len(w) > 3 and not SIDE_NOTE.match(w) and difflib.get_close_matches(w, names, 1, .8):
                rest = [text[word.end():]] + [t for k, t in sorted(cells.items()) if k > c]
                numbers = next((re.findall(r'\d+', t) for t in rest if re.fullmatch(r"[\s\d,&.'\-:]*\d[\s\d,&.\-]*", t)), [])
                return c, kind, ', '.join(numbers)
    return None


def beat_row(cells):
    """The columns under beat numbers 1, 2, 3 ... when this is such a row."""
    nums = [(c, t) for c, t in sorted(cells.items()) if re.fullmatch(r'\d+', t)]
    if len(nums) >= 5 and [int(t) for _, t in nums] == list(range(1, len(nums) + 1)):
        cols = [c for c, _ in nums]
        if cols != list(range(cols[0], cols[0] + len(cols))):
            raise Skip('There are gaps between the columns of beat numbers.')
        return cols
    return None


def row_list(rows):
    rows = sorted(rows)
    return f'Row {rows[0]}' if len(rows) == 1 else f'Rows {rows[0]} to {rows[-1]}'


class Section:
    def __init__(self, kind, label, taal, per_cycle):
        self.kind, self.label, self.taal, self.per_cycle = kind, label, taal, per_cycle
        self.rows = []  # (row number, {beat within the row: note}, {beat: word})

    def blocks(self):
        out = []
        for row in self.rows:
            if out and row[0] == out[-1][-1][0] + 1 + bool(out[-1][-1][2]):
                out[-1].append(row)
            else:
                out.append([row])
        return out

    def finish(self):
        beats, out = TAALS[self.taal][0], []
        width = beats // self.per_cycle
        for block in self.blocks():
            if len(block) % self.per_cycle:
                raise Skip(f'{self.taal} has {beats} beats, typed {width} to a row, but {row_list(r[0] for r in block).lower()} '
                           'do not add up to whole cycles.')
            cycles = []
            for i, (_, notes, words) in enumerate(block):
                shift = i % self.per_cycle * width
                joins = shift if self.per_cycle > 1 else cycles and min(notes) > max(cycles[-1][0])
                if not joins:
                    cycles.append(({}, {}))
                cycles[-1][0].update({b + shift: n for b, n in notes.items()})
                cycles[-1][1].update({b + shift: w for b, w in words.items()})
            out += cycles
        section = {'kind': self.kind, 'taal': self.taal,
                   'cycles': [' '.join(n.get(b, REST) for b in range(1, beats + 1)) for n, _ in out]}
        if self.label:
            section['label'] = self.label
        if any(w for _, w in out):
            section['words'] = ['|'.join(w.get(b, '') for b in range(1, beats + 1)) if w else '' for _, w in out]
        return section


def parse_tab(rows, guesses=()):
    """-> (versions, problems to list on /workbook/). Raises Skip."""
    versions, problems, bare, loose = [], [], [], []
    texts, grid, grid_taal, taal, thekas = [], None, None, None, {}
    version, section, stopped, last_notes = None, None, False, None
    guesses, tempo, tempo_problem = list(guesses), None, None

    def new_version(label=''):
        nonlocal version
        version = {'label': label, 'sections': [], 'notes': []}
        versions.append(version)

    def new_section(kind, label=''):
        nonlocal section
        beats = TAALS[taal][0]
        if beats % len(grid):
            raise Skip(f'{taal} has {beats} beats, but the beat numbers go up to {len(grid)}.')
        section = Section(kind, label, taal, beats // len(grid))
        version['sections'].append(section)

    for r in sorted(rows):
        cells = rows[r]
        cols = beat_row(cells)
        if cols:
            named = next((t for t in map(lambda x: taal_in([x]), reversed(texts)) if t), None)
            if not named:
                raise Skip('No taal is named above the beat numbers. Use one of: ' + ', '.join(TAALS) + '.')
            if TAALS[named][0] != len(cols):
                raise Skip(f'{named} has {TAALS[named][0]} beats, but the beat numbers go up to {len(cols)}.')
            grid, grid_taal, taal, section, stopped, last_notes = cols, named, named, None, False, None
            for t in texts:
                m = re.search(r'(?i)\b(\d{2,3})\s*bpm\b', t) or re.search(rf'(?:{TAALS[named][1]})\s+(\d{{2,3}})$', t)
                if m and 40 <= int(m[1]) <= 200:
                    tempo = tempo or m[1]
                elif m:
                    tempo_problem = f'Tempo {m[1]} is outside the tabla player\'s range, 40 to 200, so it is left out.'
            texts = []
            continue

        label = label_in(cells)
        if label:
            c, kind, number = label
            if not grid:
                texts += cells.values()
                continue
            named = taal_in(cells.values())
            if kind == 'sthayi' or not version:
                if kind == 'sthayi':
                    taal = grid_taal
                if version is None or any(s.kind == 'sthayi' or kind == 'sthayi' for s in version['sections']):
                    new_version(number)
            taal = named or (grid_taal if section is None else taal)
            new_section(kind, number if kind == 'antara' and number and number != version['label'] else '')
            stopped, last_notes = False, None
            if c in grid:
                if any(note_or_none(t) for k, t in cells.items() if k in grid and k > c):
                    raise Skip(f'Row {r} has notes on the same row as the "{kind.capitalize()}" label.')
                continue
            cells = {k: t for k, t in cells.items() if k in grid}
            if not cells:
                continue

        if not grid:
            if sum(note_or_none(t) is not None for t in cells.values()) >= 2 and not any(map(SIDE_NOTE.match, cells.values())):
                bare.append(r)
            else:
                texts += [cells[c] for c in sorted(cells)]
            continue

        beside = [c for c in (grid[0] - 1, grid[-1] + 1) if c in cells and note_or_none(cells[c]) and cells[c] not in '-_']
        inside = {c: t for c, t in cells.items() if c in grid}
        if not inside:
            if beside and len(cells) == len(beside):
                raise Skip(f'Cell {column_name(beside[0])}{r} is a note outside the beat columns.')
            if grid[0] in range(5) and not stopped:
                texts += cells.values() if section is None else []
            continue
        notes = {c: note_or_none(t) for c, t in inside.items()}
        good = [c for c in notes if notes[c] is not None and inside[c] not in ('-', '_')]
        bad = [c for c in notes if notes[c] is None]

        if stopped or (bad and section is not None and SIDE_NOTE.match(inside[min(inside)])):
            stopped = True
            if len(good) >= 2 and not bad:
                loose.append(r)
            texts += [inside[c] for c in sorted(bad)]
            continue
        if section is None and len(good) <= len(bad):
            # still above the notes: taal marks, theka bols, or a line of text
            if all(re.fullmatch(r'[xX0-9]', t) for t in inside.values()):
                continue
            if len(inside) == len(grid) and all(isinstance(t, Akhar) or t == '-' for t in inside.values()):
                theka = ' '.join(re.sub(r'\s', '', inside[c]) for c in grid)
                if theka not in thekas.setdefault(grid_taal, []):
                    thekas[grid_taal].append(theka)
                continue
            if len(inside) == len(grid) and not good:
                continue  # bols typed in another font: the theka in the Taals tab is used
            texts += [inside[c] for c in sorted(inside)]
            continue
        if bad:
            if last_notes == r - 1 and len(bad) >= 2 and len(good) * 2 <= len(bad):
                section.rows[-1][2].update({c - grid[0] + 1: ('~' if isinstance(inside[c], Akhar) else '')
                                            + inside[c].replace('|', ' ') for c in sorted(inside)})
                last_notes = None
                continue
            if len(inside) == 1 and re.search('[A-Za-z]{3}|[\u0a00-\u0a7f]{2}', inside[bad[0]]):
                stopped = True
                texts.append(inside[bad[0]])
                continue
            raise Skip(f'Cell {column_name(bad[0])}{r} is not a note from the Mapping tab: "{inside[bad[0]][:20]}".')
        if beside:
            raise Skip(f'Cell {column_name(beside[0])}{r} is a note outside the beat columns.')
        if section is None:
            if version is None or version['sections']:
                new_version()
            version['unlabelled'] = True
            new_section('sthayi')
        elif section.rows and r - section.rows[-1][0] > 3 + bool(section.rows[-1][2]):
            stopped = True
            loose.append(r)
            continue

        typed = [inside.get(c, '') for c in grid]
        for g in guesses:
            if g['section'] == section.kind and g['cells'] == typed:
                for c, note in zip(grid, g['reads']):
                    notes[c] = note
                version['notes'].append(g['note'])
                guesses.remove(g)
                break
        section.rows.append((r, {c - grid[0] + 1: n for c, n in notes.items()}, {}))
        last_notes = r

    out = []
    for v in versions:
        sections = [s for s in v['sections'] if s.rows]
        if not sections:
            continue
        if len(sections) == 1 and sections[0].kind == 'sthayi':
            blocks = sections[0].blocks()
            if len(blocks) > 2:
                raise Skip('It has several groups of rows but no "Antara" label, so the sections can\'t be told apart.')
            if len(blocks) == 2:
                antara = Section('antara', '', sections[0].taal, sections[0].per_cycle)
                sections[0].rows, antara.rows = blocks
                sections.append(antara)
                v['notes'].append('Guess: the sheet does not label the antara, so it is split at the blank row.')
            elif v.get('unlabelled'):
                v['notes'].append('Guess: these lines are the sthayi; the sheet does not label them.')
        elif v.get('unlabelled'):
            v['notes'].append('Guess: the lines above the antara are the sthayi; the sheet does not label them.')
        done = {'sections': [s.finish() for s in sections], 'notes': v['notes']}
        if v['label']:
            done['label'] = v['label']
        if tempo:
            done['tempo'] = tempo
        used = {s.taal for s in sections}
        if any(t in used for t in thekas):
            done['thekas'] = {t: thekas[t] for t in thekas if t in used}
        if any('*' in line for s in done['sections'] for line in s['cycles']):
            done['notes'].append('The * is copied from the sheet; its meaning is not known.')
        for t in sorted(used & NO_PLAYER):
            done['notes'].append(f'The tabla player does not have {t} yet, so it starts on Teentaal. Do not use it for this shabad.')
        out.append(done)

    if bare:
        problems.append(f'{row_list(bare)}: needs beat numbers.')
    if loose:
        shown = ' / '.join(' '.join(note_or_none(rows[r][c]) or '' for c in grid if c in rows[r]) for r in loose[:4])
        problems.append(f'{row_list(loose)}: not under a "Sthayi" or "Antara" label.')
        if out:
            out[-1]['notes'].append(f'{row_list(loose)} of the tab are left out, because they are not under a label: {shown}')
    if tempo_problem:
        problems.append(tempo_problem)
    if not out:
        raise Skip('It needs beat numbers: a row 1, 2, 3 ... above the notes.' if bare or not grid
                   else 'There are no notes under the beat numbers yet.')
    return out, problems


# ---------- which shabad ----------

def named_ids(rows, ids):
    """Shabad IDs written in the tab, as a link or beside "Shabad ID"."""
    found = set()
    for cells in rows.values():
        line = [cells[c] for c in sorted(cells)]
        for i, text in enumerate(line):
            found |= {x.upper() for x in re.findall(r'/shabad/([A-Za-z0-9]{3})\b', text)}
            m = re.match(r'(?i)shabad\s*id\b[\s:\-]*(.*)', text)
            value = m and (m[1] or (line[i + 1] if i + 1 < len(line) else ''))
            if value and '/shabad/' not in value:
                # Sheets turns an ID such as 056 into the number 56
                found.add(value.upper().zfill(3) if value.isdigit() else value.upper())
    if len(found) > 1:
        raise Skip('It names more than one shabad: ' + ', '.join(sorted(found))[:80] + '.')
    for sid in found:
        if sid not in ids:
            raise Skip(f'Shabad ID "{sid[:12]}" does not exist. Paste the link to the shabad\'s page instead.')
    return sorted(found)


def head_texts(rows):
    """The text above a tab's notes."""
    out = []
    for r in sorted(rows):
        cells = rows[r]
        if any(map(SIDE_NOTE.match, cells.values())):
            continue
        nums = sum(t.isdigit() for t in cells.values())
        if nums >= 5 or label_in(cells) or sum(note_or_none(t) is not None for t in cells.values()) >= 2:
            break
        out += [cells[c] for c in sorted(cells)]
    return out


def find_by_title(name, rows, finder):
    """-> (shabad id, line). Raises Skip."""
    texts = head_texts(rows)
    raag = finder.raag_named([t for t in texts if re.search('(?i)raag', t) or len(t.split()) == 1]
                             + [re.split(r'\W', name.strip())[0]])
    hits = {}
    for source, text in [('tab name', name)] + [(f'"{t[:60]}"', t) for t in texts]:
        if any(re.search(rx, text) for _, rx in TAALS.values()) or re.match(r'(?i)(copy of )?sheet ?\d*$', text.strip()):
            continue
        if re.search('[\u0a00-\u0a7f]', text):
            words = match_shabad.sounds_gurmukhi(text)
        elif isinstance(text, Akhar):
            words = match_shabad.sounds_ascii(text)
        else:
            text = re.sub(r'(?i)\b\d+\s*bpm\b|^\s*(copy of|shabad|raag)\b', ' ', text)
            text = re.sub(r'^(\W|\d|(DN|Dn|GB|x)\b)+', '', text)
            words = match_shabad.sounds_roman(text)
            while words and finder.raag_named([words[0]]):
                words = [w for w in words[1:] if len(w) > 1]
        hit = finder.match(words, raag)
        if hit:
            hits.setdefault(hit[0], (source, hit[1]))
    if not hits:
        raise Skip('No shabad found from the title. Paste the link to the shabad\'s page above the notes.')
    if len(hits) > 1:
        raise Skip('It seems to name more than one shabad: ' + '; '.join(f'{s} is {i}' for i, (s, _) in hits.items())
                   + '. Paste the link to the right one.')
    sid, (_, line) = hits.popitem()
    return sid, line


# ---------- keeping what was saved ----------

def note_text(version):
    return ' '.join(line for s in version['sections'] for line in s['cycles'])


def alike(a, b):
    return difflib.SequenceMatcher(None, a.split(), b.split(), autojunk=False).ratio()


def keep_missing(old, new):
    """Fills in from `old` (a tab's saved versions) what an edited tab leaves out."""
    kept = []
    left = [v for v in new]
    pairs = []
    for o in old:
        match = next((n for n in left if n.get('label') == o.get('label')), None)
        if match is None:  # relabelled, rather than left out?
            free = [n for n in left if not any(x.get('label') == n.get('label') for x in old)]
            match = next((n for n in free if alike(note_text(o), note_text(n)) >= .5 or len(old) == len(new) == 1), None)
        if match is not None:
            left.remove(match)
        pairs.append((o, match))
    out = []
    for o, n in pairs:
        if n is None:
            out.append(o)
            kept.append(f'version {o["label"]}' if o.get('label') else 'one version')
            continue
        names = lambda v: [(s['kind'], sum(x['kind'] == s['kind'] for x in v['sections'][:i])) for i, s in enumerate(v['sections'])]
        have, sections = names(n), list(n['sections'])
        for key, s in zip(names(o), o['sections']):
            if key in have:
                continue
            sections.insert(0 if key[0] == 'sthayi' else len(sections), s)
            kept.append(s['kind'])
            n['notes'].append(f'The {s["kind"]} is no longer in the workbook. This is the last saved copy.')
        n['sections'] = sections
        if 'tempo' not in n and 'tempo' in o:
            n['tempo'] = o['tempo']
        out.append(n)
    return out + left, kept


def has_notation(s):
    return any(s.get(k) for k in ('sthayi', 'antara', 'alaap', 'taal', 'key'))


FORM_FIELDS = ('sthayi', 'antara', 'alaap', 'taal', 'tempo', 'key', 'notatedAt')


class Site:
    """Everything the sync reads and writes. All of it only ever grows."""

    def __init__(self, shabads, drafts=None, known=None, history=None, first=None, now='2027-01-03T13:17:00.000Z',
                 status=None, finder=None):
        self.shabads, self.now = shabads, now
        self.drafts, self.history, self.first = (copy.deepcopy(x or {}) for x in (drafts, history, first))
        self.known = copy.deepcopy((known or {}).get('tabs', {}))
        self.same_reader = (known or {}).get('readerVersion') == READER_VERSION
        self.last_status = {t['tab']: t for t in (status or {}).get('tabs', [])}
        self.read = []  # the tabs that were not skipped
        self.live = copy.deepcopy(self.drafts)  # what the site shows before this run
        self.ids = {s['shabadId'] for s in shabads}
        self._finder = finder
        self.status = []

    @property
    def finder(self):
        if self._finder is None:
            self._finder = match_shabad.Finder(self.shabads)
        return self._finder

    def remember(self, sid, source, notation):
        entries = self.history.setdefault(sid, [])
        if not any(e['source'] == source and e['notation'] == notation for e in entries):
            entries.append({'savedAt': self.now, 'source': source, 'notation': copy.deepcopy(notation)})

    def put(self, sid, tab, versions):
        """Shows these versions, from this tab, for this shabad."""
        old = self.drafts.get(sid)
        before = old.get('versions', []) if old else []
        mine = [{**v, 'tab': tab} for v in versions]
        at = next((i for i, v in enumerate(before) if v['tab'] == tab), len(before))
        rest = [v for v in before if v['tab'] != tab]
        after = rest[:at] + mine + rest[at:]
        if old and after == before:
            return
        if sid in self.live:
            self.remember(sid, 'workbook', self.live[sid])
        self.drafts[sid] = {'notatedAt': self.now, 'versions': after}
        self.first.setdefault(sid, self.now[:10])

    def saved(self, sid, tab):
        return [{k: x for k, x in v.items() if k != 'tab'}
                for v in self.drafts.get(sid, {}).get('versions', []) if v['tab'] == tab]

    def follow_renames(self, tabs):
        """A tab that is gone, and a new one that is nearly the same, are one tab renamed."""
        names = {n for n, _ in tabs}
        gone = [n for n in self.known if n not in names]
        if not gone:
            return
        for name, rows in tabs:
            if name in self.known or name in REFERENCE_TABS or not rows:
                continue
            print_ = fingerprint(rows)
            old = next((g for g in gone if self.known[g].get('hash') == print_), None)
            if not old:
                try:
                    text = ' '.join(note_text(v) for v in parse_tab(rows)[0])
                    written = named_ids(rows, self.ids)
                    title = written[0] if written else find_by_title(name, rows, self.finder)[0]
                except Skip:
                    continue
                old = next((g for g in gone if title in self.known[g]['ids'] and
                            alike(text, ' '.join(note_text(v) for v in self.saved(title, g))) >= .6), None)
            if old:
                gone.remove(old)
                self.known[name] = self.known.pop(old)
                if old in self.last_status:
                    self.last_status[name] = {**self.last_status[old], 'tab': name}
                for d in self.drafts.values():
                    for v in d.get('versions', []):
                        if v['tab'] == old:
                            v['tab'] = name

    def unchanged(self, name, rows):
        known, last = self.known.get(name), self.last_status.get(name)
        return bool(self.same_reader and known and last and rows and not known.get('retry')
                    and known['hash'] == fingerprint(rows)
                    and all(self.saved(sid, name) for sid in known['ids']))

    def read_tab(self, name, rows):
        """Reads one tab and saves its fingerprint, and whether to try it again next time."""
        if self.unchanged(name, rows):
            self.status.append(self.last_status[name])
            return
        self.read.append(name)
        self.read_changed_tab(name, rows)
        entry = self.known.setdefault(name, {'ids': []})
        if rows:
            entry['hash'] = fingerprint(rows)
        entry.pop('retry', None)
        if self.status[-1]['reason']:
            entry['retry'] = True

    def read_changed_tab(self, name, rows):
        known = self.known.get(name)
        if known and not known['ids']:
            known = None  # seen before, but not matched to a shabad yet
        row = {'tab': name, 'ids': [], 'reason': None}
        self.status.append(row)
        if known:
            row['ids'] = [i for i in known['ids'] if self.saved(i, name)]
            if known.get('title'):
                row['title'] = known['title']
        if not rows:
            row['reason'] = 'The tab is empty.'
            return
        try:
            written = named_ids(rows, self.ids)
            if not known and re.match('(?i)copy of ', name):
                raise Skip('It is still called "Copy of ...". Give it its own name when it is ready.')
            if written and not (known and written[0] in known['ids']):
                wanted = {'ids': written}
            elif known:
                wanted = known
            else:
                try:
                    sid, line = find_by_title(name, rows, self.finder)
                except Skip as e:
                    try:
                        parse_tab(rows)
                    except Skip as other:
                        raise Skip(f'{e} {other}')
                    raise
                wanted = {'ids': [sid], 'title': line}
        except Skip as e:
            row['reason'] = str(e)
            return

        # What the tab is matched to is saved even while its notes can't be read yet.
        if wanted is not known:
            if known:
                for sid in known['ids']:
                    self.moved(sid, name, wanted['ids'][0])
            known = self.known[name] = wanted
            row.pop('title', None)
            if known.get('title'):
                row['title'] = known['title']
        row['ids'] = [i for i in known['ids'] if self.saved(i, name)]
        row['shabads'] = known['ids']
        try:
            versions, problems = parse_tab(rows, known.get('guesses', ()))
        except Skip as e:
            row['reason'] = str(e)
            return
        for sid in known['ids']:
            fresh = copy.deepcopy(versions)
            old = self.saved(sid, name)
            twin = next((v['tab'] for v in self.drafts.get(sid, {}).get('versions', [])
                         if v['tab'] != name and all(any(v['sections'] == f['sections'] for v in
                                                          self.drafts[sid]['versions'] if v['tab'] != name) for f in fresh)), None)
            if twin and not old:
                row['reason'] = f'The notation is the same as the tab "{twin}", so it is not shown twice.'
                continue
            extra = known.get('idNotes', {}).get(sid)
            for v in fresh:
                v['notes'] = ([extra] if extra else []) + v['notes']
            fresh, kept = keep_missing(old, fresh)
            for v in fresh:
                if not any(s['kind'] == 'antara' for s in v['sections']):
                    note = 'No antara in the sheet yet.'
                    v['notes'] = [note] + [n for n in v['notes'] if n != note]
            self.put(sid, name, fresh)
            row['ids'].append(sid) if sid not in row['ids'] else None
            if kept:
                problems = problems + ['Left out of the tab, so the last saved copy is shown: ' + ', '.join(dict.fromkeys(kept)) + '.']
        if problems:
            row['problems'] = list(dict.fromkeys(problems))

    def moved(self, sid, tab, to):
        """The tab now names another shabad. Nothing is removed, but the page says so."""
        versions = [{**v, 'movedTo': to} for v in self.saved(sid, tab)]
        if versions and to != sid:
            self.put(sid, tab, versions)

    def sync(self, tabs):
        before = {i for i in self.drafts} | {s['shabadId'] for s in self.shabads if has_notation(s)}
        self.follow_renames(tabs)
        for name, rows in tabs:
            if name not in REFERENCE_TABS and (rows or self.known.get(name, {}).get('ids')):
                self.read_tab(name, rows)
        names = {n for n, _ in tabs}
        for name in self.known:
            ids = [i for i in self.known[name]['ids'] if self.saved(i, name)]
            if name not in names and ids:
                self.status.append({'tab': name, 'ids': ids, 'reason': 'The tab is no longer in the workbook.'})
        for s in self.shabads:
            if s['shabadId'] in self.drafts and has_notation(s):
                self.remember(s['shabadId'], 'form', {k: s[k] for k in FORM_FIELDS if s.get(k)})
        lost = before - {i for i in self.drafts} - {s['shabadId'] for s in self.shabads if has_notation(s)}
        if lost:
            raise SystemExit(f'Refusing to remove notation from {sorted(lost)}.')
        return self


def download(url):
    m = re.search(r'/spreadsheets/d/([\w-]+)', url)
    if not m:
        sys.exit('WORKBOOK_URL is not a Google Sheets link.')
    try:
        with urllib.request.urlopen(f'https://docs.google.com/spreadsheets/d/{m[1]}/export?format=xlsx', timeout=60) as r:
            data = r.read(20_000_001)
    except OSError as e:
        sys.exit(f'Could not download the workbook ({type(e).__name__}). Is it still shared by link?')
    if len(data) > 20_000_000 or not data.startswith(b'PK'):
        sys.exit('The download is not a workbook. Is it still shared by link?')
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--file', help='read a local .xlsx instead of WORKBOOK_URL')
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    tabs = read_workbook(Path(args.file).read_bytes() if args.file else download(os.environ.get('WORKBOOK_URL', '')))
    load = lambda p: json.loads(p.read_text('utf-8')) if p.exists() else {}
    drafts = load(DRAFTS)
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    site = Site(load(SHABADS), drafts, load(KNOWN), load(HISTORY), load(FIRST), now, load(STATUS)).sync(tabs)

    added, updated = (sorted(i for i, d in site.drafts.items() if d != drafts.get(i) and (i in drafts) == was) for was in (False, True))
    held = [t for t in site.status if t['reason'] and t['tab'] in dict(tabs)]
    listed = lambda ids: f"{len(ids)}{' (' + ', '.join(ids) + ')' if ids else ''}"
    print(f'Tabs read: {len(site.read)} of {len(site.status)}')
    print(f'Added: {listed(added)}')
    print(f'Updated: {listed(updated)}')
    print(f'Unchanged: {len(site.drafts) - len(added) - len(updated)}')
    print(f'Held back: {len(held)}')
    for t in held:
        print(f"  {t['tab'].strip()}: {t['reason']}")
    if not args.dry_run:
        for path, value in ((DRAFTS, site.drafts), (HISTORY, site.history), (FIRST, site.first), (KNOWN, {'readerVersion': READER_VERSION, 'tabs': site.known}),
                            (STATUS, {'checkedAt': now, 'tabs': site.status})):
            path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + '\n', 'utf-8')


if __name__ == '__main__':
    main()
