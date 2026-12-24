#!/usr/bin/env python3
"""Weekly, unattended sync: class workbook -> src/data/draft-notation.json.

Run by .github/workflows/sync-workbook.yml. Nobody reviews the result before it
goes live, so the rule is: convert a tab only when every part of it is certain,
otherwise skip the whole tab and say why on /workbook/. It never guesses.

A tab is published when it has
  - a Shabad ID, a link to the shabad's page, or a Gurmukhi line that belongs
    to exactly one shabad, somewhere above the "Sthayi" label;
  - one known taal, and a 1..N beat-number row matching that taal;
  - one "Sthayi" label and at most one "Antara" label;
  - only notes from the workbook's Mapping tab in the beat columns.

Never touched: src/data/shabads.json (reviewed notation), and drafts whose tab
was removed or no longer reads cleanly. Tabs converted by hand before this
script existed are listed, with a hash, in data/workbook-tabs.json; they are
left alone until someone edits them.

Usage: WORKBOOK_URL=... python3 scripts/sync_workbook.py   (or --file x.xlsx)
Standard library only.
"""
import argparse, datetime, hashlib, io, json, os, re, sys, unicodedata
import urllib.request, zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRAFTS = ROOT / 'src/data/draft-notation.json'
STATUS = ROOT / 'src/data/workbook-status.json'
KNOWN = ROOT / 'data/workbook-tabs.json'
SHABADS = ROOT / 'src/data/shabads.json'

REFERENCE_TABS = {'Mapping', 'Test Sheet', 'Taals'}
AUTO_NOTE = 'Added automatically from the class workbook.'

# name used on the site: (beats per vibhag, spellings; the odd-looking ones are
# the GurbaniAkhar font's key codes for the Gurmukhi name)
TAALS = {
    'Teentaal': ([4, 4, 4, 4], r'iqMnqwl|(?i:teen ?taal|tintal|teental)'),
    'Kaherva': ([4, 4], r'kihrvw|(?i:kaherva|keherva|keherwa|kehrwa|kaharwa|kehrva)'),
    'Rupak': ([3, 2, 2], r'rUpk|(?i:r(?:u|oo)pak)'),
    'Ektaal': ([2] * 6, r'iekqwl|(?i:ek ?taal|ektal)'),
    'Dadra': ([3, 3], r'dwdrw|(?i:dadra)'),
    'Deepchandi': ([3, 4, 3, 4], r'dIpcMdI|(?i:deepchandi|dipchandi)'),
    'Jhaptaal': ([2, 3, 2, 3], r'Jpqwl|(?i:jhap ?taal|jhaptal)'),
}
STHAYI = re.compile(r'(?i)^(sthayi|sthai|sithayi|asthai|asthayi)\b')
ANTARA = re.compile(r'(?i)^(antara|antra)\b')
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


class Skip(Exception):
    """The tab cannot be read with certainty; the message is shown on the site."""


# ---------- reading the workbook ----------

def column(ref):
    n = 0
    for ch in re.match('[A-Z]+', ref)[0]:
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_workbook(data):
    """-> [(tab name, {row number: {column: text}})], visible tabs only."""
    z = zipfile.ZipFile(io.BytesIO(data))
    rels = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
    shared = []
    if 'xl/sharedStrings.xml' in z.namelist():
        shared = [''.join(t.text or '' for t in si.iter(NS + 't'))
                  for si in ET.fromstring(z.read('xl/sharedStrings.xml'))]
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
                    cells[column(c.get('r'))] = text.strip()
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


# ---------- one tab ----------

def column_name(c):
    return (chr(64 + c // 26) if c >= 26 else '') + chr(65 + c % 26)


def find_id(cells, ids, by_line):
    found = set()
    for i, text in enumerate(cells):
        for link in re.findall(r'/shabad/([A-Za-z0-9]{3})\b', text):
            found.add(link.upper())
        m = re.match(r'(?i)shabad\s*id\b[\s:\-]*(.*)', text)
        if m:
            value = m[1] or (cells[i + 1] if i + 1 < len(cells) else '')
            if value and '/shabad/' not in value:
                value = value.upper()
                # Sheets turns an ID such as 056 into the number 56
                found.add(value.zfill(3) if value.isdigit() else value)
        if re.search('[\u0a00-\u0a7f]', text):
            hits = by_line.get(line_key(text), set())
            if len(hits) == 1:
                found |= hits
    if not found:
        raise Skip('No Shabad ID. Add a row above Sthayi with a link to the shabad\'s page on this site.')
    if len(found) > 1:
        raise Skip('It names more than one shabad: ' + ', '.join(sorted(found))[:80] + '.')
    sid = found.pop()
    if sid not in ids:
        raise Skip(f'Shabad ID "{sid[:12]}" does not exist. Paste the link to the shabad\'s page instead.')
    return sid


def line_key(text):
    return re.sub('[^\u0a05-\u0a65\u0a70-\u0a75]', '', unicodedata.normalize('NFC', text))


def parse_tab(rows, ids, by_line):
    """-> (shabad id, draft entry). Raises Skip."""
    order = sorted(rows)
    labels = [(r, kind) for r in order for t in rows[r].values()
              for kind, rx in (('sthayi', STHAYI), ('antara', ANTARA)) if rx.match(t)]
    starts = {k: [r for r, kind in labels if kind == k] for k in ('sthayi', 'antara')}
    first = min((r for r, _ in labels), default=order[-1] + 1 if order else 0)
    head = [rows[r][c] for r in order if r < first for c in sorted(rows[r])]
    sid = find_id(head, ids, by_line)
    if len(starts['sthayi']) != 1:
        raise Skip('It needs exactly one "Sthayi" label.')
    if len(starts['antara']) > 1:
        raise Skip('It has more than one "Antara" label.')
    if starts['antara'] and starts['antara'][0] <= starts['sthayi'][0]:
        raise Skip('"Antara" must come after "Sthayi".')

    taals = {name for name, (_, rx) in TAALS.items() if any(re.search(rx, t) for t in head)}
    if len(taals) != 1:
        raise Skip('It needs exactly one taal above Sthayi, from: ' + ', '.join(TAALS) + '.')
    taal = taals.pop()
    vibhags = TAALS[taal][0]
    beats = sum(vibhags)

    grid = None
    for r in order:
        if r < first:
            nums = [(c, t) for c, t in sorted(rows[r].items()) if re.fullmatch(r'\d+', t)]
            if len(nums) >= 5 and [int(t) for _, t in nums] == list(range(1, len(nums) + 1)):
                if len(nums) != beats:
                    raise Skip(f'The beat row has {len(nums)} beats, but {taal} has {beats}.')
                grid = [c for c, _ in nums]
    if not grid or grid != list(range(grid[0], grid[0] + beats)):
        raise Skip(f'No row of beat numbers 1 to {beats} above Sthayi.')

    entry, notes = {}, []
    for kind in ('sthayi', 'antara'):
        if not starts[kind]:
            notes.append('No antara in the workbook yet.')
            continue
        begin = starts[kind][0]
        end = starts['antara'][0] if kind == 'sthayi' and starts['antara'] else order[-1] + 1
        # Without an Antara label, a gap probably means an unlabelled antara.
        body = [r for r in order if begin < r < end]
        if not starts['antara'] and body and body[-1] - body[0] + 1 != len(body):
            raise Skip('There is a blank row after Sthayi but no "Antara" label.')
        lines = []
        for r in order:
            if not begin < r < end:
                continue
            cells = rows[r]
            for edge in (grid[0] - 1, grid[-1] + 1):
                if edge in cells:
                    raise Skip(f'Cell {column_name(edge)}{r} is next to, but outside, the beat columns.')
            groups, used, at = [], [], 0
            for size in vibhags:
                group = ''
                for c in grid[at:at + size]:
                    if c in cells:
                        try:
                            group += convert_cell(cells[c])
                        except ValueError:
                            raise Skip(f'Cell {column_name(c)}{r} is not a note from the Mapping tab: '
                                       f'"{cells[c][:20]}".')
                        used.append(c - grid[0] + 1)
                if group:
                    groups.append(group)
                at += size
            if not used:
                continue
            if used != list(range(used[0], used[-1] + 1)):
                raise Skip(f'Row {r} has an empty beat between notes.')
            if not lines and used[0] > 1:
                notes.append(f'The {kind} starts on beat {used[0]}.')
            lines.append(' '.join(groups))
        if not lines:
            raise Skip(f'There are no notes under "{kind.capitalize()}".')
        entry[kind] = '\n'.join(lines)

    entry['taal'] = taal
    for text in head:
        m = re.search(r'(?i)\b(\d{2,3})\s*bpm\b', text) or re.search(rf'(?:{TAALS[taal][1]})\s+(\d{{2,3}})$', text)
        if m:
            if not 40 <= int(m[1]) <= 200:
                raise Skip(f'Tempo {m[1]} is outside the tabla player\'s range, 40 to 200.')
            entry['tempo'] = m[1]
            break
    entry['notes'] = [AUTO_NOTE] + notes
    return sid, entry


# ---------- the whole workbook ----------

def sync(tabs, shabads, drafts, known, now):
    """-> (new drafts, status rows). Pure; does no I/O."""
    ids = {s['shabadId'] for s in shabads}
    published = {s['shabadId'] for s in shabads if s.get('sthayi') or s.get('antara')}
    by_line = {}
    for s in shabads:
        for line in s['textLines']:
            by_line.setdefault(line_key(line), set()).add(s['shabadId'])

    status, parsed, claims = [], [], {}
    for name, rows in tabs:
        if name in REFERENCE_TABS or not rows:
            continue
        seen = known.get(name)
        if seen and seen['hash'] == fingerprint(rows):
            for sid in seen['ids']:
                claims.setdefault(sid, []).append(name)
            on_site = [i for i in seen['ids'] if i in drafts or i in published]
            status.append({'tab': name, 'ids': on_site, 'reason': None if on_site else 'No shabad named.'})
            continue
        try:
            sid, entry = parse_tab(rows, ids, by_line)
        except Skip as e:
            status.append({'tab': name, 'ids': [], 'reason': str(e)})
            continue
        claims.setdefault(sid, []).append(name)
        row = {'tab': name, 'ids': [], 'reason': None}
        status.append(row)
        parsed.append((sid, entry, row))

    out = dict(drafts)
    for sid, entry, row in parsed:
        if len(claims[sid]) > 1:
            row['reason'] = f'More than one tab is for shabad {sid}. Keep one.'
        elif sid in published and sid not in drafts:
            row['reason'] = f'Shabad {sid} already has published notation, which is not replaced automatically.'
        else:
            row['ids'] = [sid]
            old = out.get(sid)
            if old and {k: v for k, v in old.items() if k != 'notatedAt'} == entry:
                continue
            out[sid] = {**{k: v for k, v in entry.items() if k != 'notes'}, 'notatedAt': now, 'notes': entry['notes']}
    return out, status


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
    data = Path(args.file).read_bytes() if args.file else download(os.environ.get('WORKBOOK_URL', ''))
    tabs = read_workbook(data)
    if not tabs:
        sys.exit('The workbook has no visible tabs; changing nothing.')
    load = lambda p: json.loads(p.read_text('utf-8'))
    drafts = load(DRAFTS)
    now = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.000Z')
    new, status = sync(tabs, load(SHABADS), drafts, load(KNOWN), now)

    for sid in new:
        if new[sid] != drafts.get(sid):
            print(('updated ' if sid in drafts else 'added ') + sid)
    print(f"{sum(not s['reason'] for s in status)} tabs on the site, {sum(bool(s['reason']) for s in status)} skipped")
    if not args.dry_run:
        dump = lambda p, v: p.write_text(json.dumps(v, ensure_ascii=False, indent=2) + '\n', 'utf-8')
        dump(DRAFTS, new)
        dump(STATUS, {'checkedAt': now, 'tabs': status})


if __name__ == '__main__':
    main()
