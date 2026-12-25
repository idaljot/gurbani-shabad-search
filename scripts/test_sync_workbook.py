"""python3 scripts/test_sync_workbook.py   (made-up tabs only; needs no network)"""
import copy, hashlib, inspect, io, json, sys, unittest, zipfile
from pathlib import Path
import check_no_loss, match_shabad
import sync_workbook as w

# The code that decides how a tab is read, for each READER_VERSION. If the test
# below fails: raise READER_VERSION in sync_workbook.py and update this line.
READER_CODE = (1, 'eee1b74cb20af51e')

BASE = json.loads((Path(w.ROOT) / 'src/data/shabads-base.json').read_text('utf-8'))
LINES = {s['shabadId']: s for s in BASE}
FINDER = match_shabad.Finder(BASE)
K = 'qwl - kihrvw'
NUM = {n: [str(i + 1) for i in range(n)] for n in (7, 8, 12, 16)}
S8, P8, G8 = ['S'] * 8, ['P'] * 8, ['G̲'] * 8


def tab(*rows):
    """Rows as lists of cells; '' is an empty cell and [] a blank row."""
    return {r: {c: t for c, t in enumerate(row) if t} for r, row in enumerate(rows, 1) if any(row)}


def simple(sthayi=(S8,), antara=(P8,), title='https://shabadnotes.com/shabad/L5F/', taal=K, beats=8):
    rows = [[title], [taal], NUM[beats], ['Sithayi'], *sthayi]
    return tab(*rows, *([["Antara'"], *antara] if antara else []))


class Case(unittest.TestCase):
    """`self.week(...)` is one weekly run; state carries over from week to week."""

    def setUp(self):
        self.shabads = [dict(LINES[i]) for i in ('L5F', '9MV', 'QTR', 'PG7', 'K57', 'K14', '25S')]
        self.state, self.weeks = {}, 0

    def week(self, *tabs):
        self.weeks += 1
        before = copy.deepcopy(self.state)
        self.site = w.Site(self.shabads, now=f'2027-01-{self.weeks * 7:02}T13:17:00.000Z', finder=FINDER, **self.state).sync(list(tabs))
        self.state = json.loads(json.dumps({
            'drafts': self.site.drafts, 'history': self.site.history, 'first': self.site.first,
            'known': {'readerVersion': w.READER_VERSION, 'tabs': self.site.known}, 'status': {'tabs': self.site.status}}))
        # rule A6 holds after every single run in this file
        files = lambda s: {'shabads.json': self.shabads, 'draft-notation.json': s.get('drafts', {}),
                           'notation-history.json': s.get('history', {}), 'first-notated.json': s.get('first', {})}
        self.assertEqual(check_no_loss.problems(files(before), files(self.state)), [])
        return self.site

    def cycles(self, sid='L5F', kind='sthayi', version=0):
        return [s['cycles'] for s in self.site.drafts[sid]['versions'][version]['sections'] if s['kind'] == kind][0]

    def row(self, name='t'):
        return next(t for t in self.site.status if t['tab'] == name)


class NeverDelete(Case):  # part A
    def unchanged_after(self, *tabs):
        self.week(('t', simple()))
        before = copy.deepcopy(self.site.drafts)
        self.week(*tabs)
        self.assertEqual(self.site.drafts, before)

    def test_deleted_or_hidden_tab(self):
        self.unchanged_after(('other', tab(['nothing'])))
        self.assertIn('no longer', self.row()['reason'])

    def test_whole_sheet_emptied_or_deleted(self):
        self.unchanged_after()
        self.unchanged_after(('Sheet1', {}))

    def test_emptied_tab(self):
        self.unchanged_after(('t', {}))
        self.assertIn('empty', self.row()['reason'])

    def test_renamed_tab_is_the_same_tab(self):
        self.week(('t', simple()))
        self.week(('new name', simple()))
        self.assertEqual(self.site.read, [])
        self.assertEqual([v['tab'] for v in self.site.drafts['L5F']['versions']], ['new name'])
        self.assertEqual(self.site.history, {})

    def test_renamed_and_edited_tab_is_not_a_second_version(self):
        self.week(('t', simple([S8, G8, P8])))
        self.week(('new name', simple([S8, G8, P8, G8])))
        self.assertEqual(len(self.site.drafts['L5F']['versions']), 1)
        self.assertEqual(len(self.cycles()), 4)

    def test_failed_download_stops_the_run(self):
        with self.assertRaises(SystemExit):
            w.download('')
        for broken in (b'', b'<html>', b'PK\x03\x04 cut short'):
            with self.assertRaises(zipfile.BadZipFile):
                w.read_workbook(broken)

    def test_edits_reach_the_site_even_when_shorter(self):
        self.week(('t', simple([S8, G8, P8, G8], [P8, S8, P8])))
        self.week(('t', simple([G8], [S8])))
        self.assertEqual(self.cycles(), [' '.join('g' * 8)])
        self.assertEqual(self.cycles(kind='antara'), [' '.join('S' * 8)])

    def test_hand_converted_tab_updates_when_edited(self):
        rows = simple([['.D', '.D', 'N', 'N', 'S', 'S', 'S', 'S']])
        guess = {'section': 'sthayi', 'cells': ['.D', '.D', 'N', 'N', 'S', 'S', 'S', 'S'], 'note': 'Guess: x',
                 'reads': ['.D', '.D', '.N', '.N', 'S', 'S', 'S', 'S']}
        self.state = {'drafts': {'L5F': {'notatedAt': 'x', 'sthayi': 'typed by hand'}}, 'first': {'L5F': '2026-12-24'},
                      'known': {'tabs': {'t': {'ids': ['L5F'], 'hash': w.fingerprint(rows), 'guesses': [guess]}}}}
        self.week(('t', rows))
        self.assertEqual(self.cycles(), ['.D .D .N .N S S S S'])
        self.assertIn('Guess: x', self.site.drafts['L5F']['versions'][0]['notes'])
        self.week(('t', simple([['.D', '.D', 'N', 'S', 'S', 'S', 'S', 'S']])))  # the guessed cells changed
        self.assertEqual(self.cycles(), ['.D .D N S S S S S'])
        self.assertNotIn('Guess: x', self.site.drafts['L5F']['versions'][0]['notes'])

    def test_left_out_section_keeps_last_copy(self):
        self.week(('t', simple([S8], [P8])))
        self.week(('t', simple([G8], None)))
        self.assertEqual(self.cycles(), [' '.join('g' * 8)])
        self.assertEqual(self.cycles(kind='antara'), [' '.join('P' * 8)])
        self.assertIn('antara', self.row()['problems'][0])
        self.week(('t', simple([S8], None)))  # still kept the week after
        self.assertEqual(self.cycles(kind='antara'), [' '.join('P' * 8)])
        self.week(('t', simple([S8], [S8])))  # and replaced once it is back
        self.assertEqual(self.cycles(kind='antara'), [' '.join('S' * 8)])
        self.assertNotIn('last saved copy', str(self.site.drafts))

    def test_left_out_version_keeps_last_copy(self):
        two = [['/shabad/L5F/'], [K], NUM[8], ['Sthayi 1,2'], S8, ['Antara'], P8, ['Sthayi 3,4'], G8, ['Antara'], P8]
        self.week(('t', tab(*two)))
        self.week(('t', tab(*two[:4], G8, *two[5:7])))
        self.assertEqual(self.cycles(version=0), [' '.join('g' * 8)])
        self.assertEqual([v['label'] for v in self.site.drafts['L5F']['versions']], ['1, 2', '3, 4'])

    def test_unreadable_edit_keeps_notation_and_says_why(self):
        self.unchanged_after(('t', simple([['S', 'Bo', 'S']])))
        self.assertIn('B5 is not a note', self.row()['reason'])
        self.assertEqual(self.row()['ids'], ['L5F'])
        self.unchanged_after(('t', simple(title='Shabad ID: ZZZ')))
        self.assertIn('does not exist', self.row()['reason'])

    def test_replaced_notation_is_saved_with_its_date(self):
        self.week(('t', simple([S8])))
        first = copy.deepcopy(self.site.drafts['L5F'])
        self.week(('t', simple([G8])))
        self.week(('t', simple([P8])))
        self.assertEqual(self.site.history['L5F'][0], {'savedAt': '2027-01-14T13:17:00.000Z', 'source': 'workbook', 'notation': first})
        self.assertEqual(len(self.site.history['L5F']), 2)

    def test_no_loss_check_catches_every_kind_of_loss(self):
        self.week(('t', tab(['/shabad/L5F/'], [K], NUM[8], ['Sthayi 1'], S8, ['Antara'], P8, ['Sthayi 2'], G8)))
        self.week(('t', simple()))
        files = {'shabads.json': [{'shabadId': 'QTR', 'sthayi': 'SSSS'}], 'draft-notation.json': self.state['drafts'],
                 'notation-history.json': self.state['history'], 'first-notated.json': self.state['first']}
        damage = [lambda f: f['draft-notation.json'].clear(), lambda f: f['shabads.json'].clear(),
                  lambda f: f['draft-notation.json']['L5F']['versions'].pop(),
                  lambda f: [v['sections'].pop() for v in f['draft-notation.json']['L5F']['versions'] if len(v['sections']) > 1],
                  lambda f: f['notation-history.json']['L5F'].pop(), lambda f: f['notation-history.json']['L5F'][0].update(savedAt='x'),
                  lambda f: f['first-notated.json'].update(L5F='2027-02-02')]
        self.assertEqual(check_no_loss.problems(files, copy.deepcopy(files)), [])
        for harm in damage:
            broken = copy.deepcopy(files)
            harm(broken)
            self.assertTrue(check_no_loss.problems(files, broken))


class Matching(Case):  # part B
    def test_order_is_link_then_saved_match_then_search(self):
        self.week(('Sab jag sacha', tab([K], NUM[8], ['Sthayi'], S8)))
        self.assertEqual(list(self.site.drafts), ['9MV'])
        self.assertIn('ਸਭੁ ਜਗੁ ਸਾਚਾ', self.row('Sab jag sacha')['title'])
        self.week(('Sab jag sacha', tab(['Gurmukh Har Ras Chakhe Koi'], [K], NUM[8], ['Sthayi'], P8)))
        self.assertEqual(list(self.site.drafts), ['9MV'])  # the saved match does not change by itself
        self.week(('Sab jag sacha', simple([G8])))  # a link corrects it
        self.assertEqual(self.cycles('L5F'), [' '.join('g' * 8)])
        self.assertEqual(self.cycles('9MV'), [' '.join('P' * 8)])
        self.assertEqual(self.site.drafts['9MV']['versions'][0]['movedTo'], 'L5F')
        self.assertNotIn('title', self.row('Sab jag sacha'))

    def test_known_titles(self):
        for name, head, sid in (
                ('11 DN Gurmukh Har Ras Chakhe Ko', 'SHABAD - Gurmukh Har Ras Chakhe Koi  - 180 bpm', 'PG7'),
                ('Sheet4', 'Sab Avgan', 'K57'), ('Sab jag sacha', '', '9MV'), ('Koi Kar Saach Milo', 'Gauri Raag', 'ZVF'),
                ('MereShah', 'SHABAD - Mere Shaha Mein Har Darshan Sukh Hoye', 'K14'), ('5 Sun Maan Andhe', 'Raag Dhanasari', 'LX8'),
                ('Gaund - Sab Karta Sab Bhugta', 'Raag Gaund', 'QTR'), ('Tu Mere Lalan', 'Raag - Gauri GuaR̲eri', 'JGA'),
                ('GB - 3 - So Sukhdata', '', '68K'), ('x', 'ਸਾਹਿਬੁ ਮੇਰਾ ਨੀਤ ਨਵਾ', '25S'),
                ('x', w.Akhar('AMDy jIvnw vIcwir dyiK kyqy ky idnw ]1]'), '9KX')):
            self.assertEqual(w.find_by_title(name, tab([head or '-'], [K]), FINDER)[0], sid, name)

    def test_no_close_title_is_listed_not_attached(self):
        for name, head in (('Soohi- x - Prem Ras  Rasak', 'SHABAD - Prem ras rasak hue  - 170 bpm'), ('Dhanasari Shaan', 'iqMnqwl'),
                           ('Sheet1', 'Raag - Soohi'), ('Sheet2', ''), ('My New Shabad', ''), ('Practice for Sunday class', ''), ('Parbhram Parmeshar Dhayaye', ''),
                           ('Sahib Mera Neet Nava', 'SHABAD - Mere Shaha Mein Har Darshan Sukh Hoye')):
            self.week((name, tab([head], [K], NUM[8], ['Sthayi'], S8)))
            self.assertEqual(self.site.drafts, {}, name)
            self.assertIn('Paste the link', self.row(name)['reason'])

    def test_workbook_is_shown_over_the_form_which_goes_to_history(self):
        qtr = next(s for s in self.shabads if s['shabadId'] == 'QTR')
        qtr.update(sthayi="S'S' form", taal='Jhaptaal', notatedAt='2026-11-01T20:00:00.000Z')
        self.week(('t', simple(title='/shabad/QTR/')))
        self.week(('t', simple(title='/shabad/QTR/')))
        self.assertEqual(self.site.history['QTR'], [{'savedAt': '2027-01-07T13:17:00.000Z', 'source': 'form', 'notation': {
            'sthayi': "S'S' form", 'taal': 'Jhaptaal', 'notatedAt': '2026-11-01T20:00:00.000Z'}}])

    def test_two_tabs_are_two_versions_but_a_copy_is_not(self):
        self.week(('a', simple([S8])), ('b', simple([G8])), ('c', simple([S8])), ('Copy of a', simple([P8])))
        self.assertEqual([v['tab'] for v in self.site.drafts['L5F']['versions']], ['a', 'b'])
        self.assertIn('not shown twice', self.row('c')['reason'])
        self.assertIn('Copy of', self.row('Copy of a')['reason'])


class Reading(Case):  # part C
    def read(self, *rows):
        return w.parse_tab(tab(*rows))

    def test_notes(self):
        for src, want in {'S': 'S', 'R̲': 'r', 'Mͥ': 'm', '.D': '.D', 'Ḍ': '.D', '.Ṉ': '.n', 'Ṇ̲': '.n', '.N̲': '.n',
                          'Ġ̲': "g'", 'Ṁͥ': "m'", "S'": "S'", 'N̲N̲': '(nn)', 'Ṡ͜N̲': "(S'n)", 'M͜PD͜N': '(MPDN)', '*N': '*N',
                          'S*': 'S*', '-': '-'}.items():
            self.assertEqual(w.convert_cell(src), want, src)
        for bad in ('n', 'X', 'S̲', 'P̲', 'Sa', '*', 'Gͥ', ".S'", 'Bo'):
            with self.assertRaises(ValueError, msg=bad):
                w.convert_cell(bad)

    def test_rows_keep_their_beat_and_join_when_they_carry_on(self):
        blank = [''] * 4
        v = self.read([K], NUM[8], ['Sthayi'], [''] * 6 + ['S', 'S'], S8, ['G'] * 4, blank + ['P'] * 4, ['M'] * 4, ['Antara'],
                      blank + ['*N', 'N', 'N', 'N'])[0][0]
        self.assertEqual(v['sections'][0]['cycles'],
                         ['· · · · · · S S', 'S S S S S S S S', 'G G G G P P P P', 'M M M M · · · ·'])
        self.assertEqual(v['sections'][1]['cycles'], ['· · · · *N N N N'])

    def test_half_cycles_join_in_teentaal(self):
        v = self.read(['iqMnqwl'], NUM[16], [''] * 8 + ['P'] * 8, ['G'] * 8, [''] * 8 + ['M'] * 8, [], [''] * 8 + S8)[0][0]
        self.assertEqual([s['cycles'] for s in v['sections']],
                         [['· ' * 8 + ' '.join('P' * 8), ' '.join('G' * 8 + 'M' * 8)], ['· ' * 8 + ' '.join('S' * 8)]])
        self.assertIn('Guess', v['notes'][0])

    def test_versions_with_their_own_taals(self):
        rows = [[K], NUM[8], ['Sithayi', '1,2'], S8, ['Antara'], P8, ['Sithayi 3,4', 'Teentaal'], S8, G8, ['Antara'], P8, S8]
        a, b = self.read(*rows)[0]
        self.assertEqual([(v['label'], [s['taal'] for s in v['sections']]) for v in (a, b)],
                         [('1, 2', ['Kaherva'] * 2), ('3, 4', ['Teentaal'] * 2)])
        self.assertEqual(b['sections'][0]['cycles'], [' '.join('S' * 8 + 'g' * 8)])
        with self.assertRaisesRegex(w.Skip, 'whole cycles'):
            self.read(*rows[:-1])

    def test_antara_with_its_own_taal_and_beat_numbers(self):
        v = self.read([K], NUM[8], ['Sthayi'], S8, ['qwl - rUpk'], NUM[7], ['Antara'], ['P'] * 7)[0]
        self.assertEqual([[(s['kind'], s['taal']) for s in x['sections']] for x in v], [[('sthayi', 'Kaherva'), ('antara', 'Rupak')]])

    def test_words_under_a_row(self):
        words = ['Vi', 'n', 'Bo', 'Le', 'Ja', 'ne', 'Sa', 'b']
        s = self.read([K], NUM[8], ['Sthayi'], S8, words, G8)[0][0]['sections'][0]
        self.assertEqual((s['cycles'], s['words']), ([' '.join('S' * 8), ' '.join('g' * 8)], ['Vi|n|Bo|Le|Ja|ne|Sa|b', '']))

    def test_side_notes_are_ignored(self):
        v, problems = self.read(['Aroh', 'S G', 'Mͥ', 'D', 'N', "S'"], ['Avroh', "S'", 'N', 'D'], [K], NUM[8] + [''] * 6 + ['N̲'],
                                ['Sthayi'], S8 + ['1'], G8 + [''] * 4 + ['nn'], ['Antara'], P8, [], [], ['Akhaar'], ['SgMPN̲Ṡ'])
        self.assertEqual([len(s['cycles']) for s in v[0]['sections']], [2, 1])
        self.assertEqual(problems, [])

    def test_a_note_outside_the_beats_is_not_dropped_quietly(self):
        with self.assertRaisesRegex(w.Skip, 'I4 is a note outside'):
            self.read([K], NUM[8], ['Sthayi'], S8 + ['S'])

    def test_no_beat_numbers_is_held_back(self):
        pauri = [['Pauri Taal'], ['NṠ', 'NṠ', 'ND̲', 'MP'], ['MM', 'PP', 'GR̲', 'SS']]
        with self.assertRaisesRegex(w.Skip, 'needs beat numbers'):
            self.read(*pauri)
        v, problems = self.read(*pauri, [K], NUM[8], ['Sthayi'], S8, ['Antara'], P8)
        self.assertEqual(problems, ['Rows 2 to 3: needs beat numbers.'])
        self.assertEqual(v[0]['sections'][0]['cycles'], [' '.join('S' * 8)])

    def test_thekas_come_from_the_tab(self):
        bols = [[w.Akhar(x) for x in 'Dw iDM iDM nw Dw iqM iqM nw'.split()], [w.Akhar(x) for x in 'Dw gy nw iq nw ik iDM nw'.split()]]
        v = self.read([K], NUM[8], ['X', '', '', '', '0'], *bols, bols[0], ['Sthayi'], S8)[0][0]
        self.assertEqual(v['thekas'], {'Kaherva': ['Dw iDM iDM nw Dw iqM iqM nw', 'Dw gy nw iq nw ik iDM nw']})

    def test_unreadable(self):
        for rows, reason in (([['?'], NUM[8], S8], 'No taal'), ([['qwl - rUpk'], NUM[8], S8], 'Rupak has 7 beats'),
                             ([[K], NUM[8], S8, [], P8, [], S8], 'several groups'), ([[K], NUM[8]], 'no notes')):
            with self.assertRaisesRegex(w.Skip, reason):
                self.read(*rows)


class RecentlyAdded(Case):  # part E
    def test_first_date_is_recorded_once(self):
        self.week(('t', simple([S8])))
        self.week(('t', simple([G8])), ('Sab jag sacha', tab([K], NUM[8], ['Sthayi'], S8)))
        self.week(('renamed', simple([G8])), ('second tab', simple([P8], title='/shabad/9MV/')))
        self.assertEqual(self.site.first, {'L5F': '2027-01-07', '9MV': '2027-01-14'})


class OnlyWhatChanged(Case):  # part F
    TABS = [('a', simple()), ('b', simple(title='/shabad/9MV/')), ('c', simple(title='/shabad/PG7/')), ('no match', tab(['?']))]

    def test_second_run_changes_nothing_and_rereads_only_held_back_tabs(self):
        self.week(*self.TABS)
        before = copy.deepcopy(self.state)
        self.week(*reversed(self.TABS))
        self.assertEqual(self.site.read, ['no match'])
        for part in ('drafts', 'history', 'first'):
            self.assertEqual(json.dumps(self.state[part]), json.dumps(before[part]))
        self.assertTrue(all('hash' in t for t in self.site.known.values()))

    def test_editing_one_tab_changes_only_its_shabad(self):
        self.week(*self.TABS)
        before = copy.deepcopy(self.state['drafts'])
        self.week(self.TABS[0], ('b', simple([G8], title='/shabad/9MV/')), *self.TABS[2:])
        self.assertEqual(self.site.read, ['b', 'no match'])
        self.assertEqual([i for i in before if self.state['drafts'][i] != before[i]], ['9MV'])

    def test_unreadable_tab_is_retried(self):
        self.week(('t', simple([['S', 'Bo']])))
        self.week(('t', simple([['S', 'Bo']])))
        self.assertEqual(self.site.read, ['t'])

    def test_new_reader_version_rereads_every_tab(self):
        self.week(*self.TABS)
        self.state['known']['readerVersion'] = 0
        before = copy.deepcopy(self.state['drafts'])
        self.week(*self.TABS)
        self.assertEqual(len(self.site.read), 4)
        self.assertEqual(self.state['drafts'], before)

    def test_reader_version_is_raised_when_the_reading_code_changes(self):
        source = inspect.getsource(w)
        reading = source[source.index('TAALS = {'):source.index('# ---------- keeping what')] + inspect.getsource(match_shabad)
        self.assertEqual((w.READER_VERSION, hashlib.sha256(reading.encode()).hexdigest()[:16]), READER_CODE,
                         'Raise READER_VERSION, then put this pair in READER_CODE.')


if __name__ == '__main__':
    unittest.main()
