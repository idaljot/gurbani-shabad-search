"""python3 scripts/test_sync_workbook.py"""
import unittest
import sync_workbook as w

SHABADS = [
    {'shabadId': 'L5F', 'textLines': ['ਕਲ ਮਹਿ ਰਾਮ ਨਾਮੁ ਸਾਰੁ ॥']},
    {'shabadId': '056', 'textLines': ['ੴ ਸਤਿਗੁਰ ਪ੍ਰਸਾਦਿ ॥']},
    {'shabadId': 'QTR', 'textLines': ['ੴ ਸਤਿਗੁਰ ਪ੍ਰਸਾਦਿ ॥'], 'sthayi': 'SSSS'},
]


def tab(id_row=('Shabad ID', 'L5F'), taal='qwl - kihrvw', sthayi=None, antara=None, beats=8):
    grid = [list(id_row), [taal], [str(i + 1) for i in range(beats)], ['Sithayi'],
            *(sthayi or [['G̲', 'G̲', 'M', 'M', 'P', 'P', 'Ṡ͜N̲', 'S']]), ["Antara'"],
            *(antara or [['Ṡ'] * 8])]
    return {r + 1: {c: t for c, t in enumerate(row) if t} for r, row in enumerate(grid)}


def run(tabs, drafts=None, known=None):
    return w.sync(tabs, SHABADS, drafts or {}, known or {}, 'NOW')


class Sync(unittest.TestCase):
    def reason(self, rows):
        out, status = run([('t', rows)])
        self.assertEqual(out, {})
        return status[0]['reason']

    def test_notes(self):
        for src, want in {'S': 'S', 'R̲': 'r', 'Mͥ': 'm', '.D': '.D', 'Ḍ': '.D', '.Ṉ': '.n', 'Ṇ̲': '.n', '.N̲': '.n',
                          'Ġ̲': "g'", 'Ṁͥ': "m'", "S'": "S'", 'N̲N̲': '(nn)', 'M͜PD͜N': '(MPDN)', '*N': '*N', 'S*': 'S*',
                          '-': '-'}.items():
            self.assertEqual(w.convert_cell(src), want, src)
        for bad in ('n', 'X', 'S̲', 'P̲', 'Sa', '*', 'Gͥ', ".S'", 'Bo'):
            with self.assertRaises(ValueError, msg=bad):
                w.convert_cell(bad)

    def test_publishes_clean_tab(self):
        out, status = run([('t', tab(taal='qwl - kihrvw 115 bpm'))])
        self.assertEqual(out['L5F'], {'sthayi': "ggMM PP(S'n)S", 'antara': "S'S'S'S' S'S'S'S'", 'taal': 'Kaherva',
                                      'tempo': '115', 'notatedAt': 'NOW', 'notes': [w.AUTO_NOTE]})
        self.assertIsNone(status[0]['reason'])

    def test_ways_to_name_the_shabad(self):
        for row in (['Shabad ID: L5F'], ['https://shabadnotes.com/shabad/L5F/'], ['ਕਲ ਮਹਿ ਰਾਮ ਨਾਮੁ ਸਾਰੁ ॥']):
            self.assertIn('L5F', run([('t', tab(row))])[0])
        self.assertIn('056', run([('t', tab(['Shabad ID', '56']))])[0])

    def test_skips(self):
        self.assertIn('No Shabad ID', self.reason(tab(['Kal Meh Ram Naam'])))
        self.assertIn('No Shabad ID', self.reason(tab(['ੴ ਸਤਿਗੁਰ ਪ੍ਰਸਾਦਿ ॥'])))  # in two shabads
        self.assertIn('does not exist', self.reason(tab(['Shabad ID', '900000'])))
        self.assertIn('more than one shabad', self.reason(tab(['Shabad ID: L5F', '/shabad/QTR/'])))
        self.assertIn('one taal', self.reason(tab(taal='Ada Chautaal')))
        self.assertIn('outside the tabla', self.reason(tab(taal='qwl - kihrvw 300 bpm')))
        self.assertIn('beats', self.reason(tab(taal='qwl - rUpk')))
        self.assertIn('B5 is not a note', self.reason(tab(sthayi=[['S', 'Bo']])))
        self.assertIn('empty beat', self.reason(tab(sthayi=[['S', '', 'S']])))
        self.assertIn('outside', self.reason(tab(sthayi=[['S'] * 9])))
        self.assertIn('already has published', self.reason(tab(['Shabad ID', 'QTR'])))

    def test_unlabelled_antara_is_not_merged_into_sthayi(self):
        rows = tab()
        del rows[6]  # the Antara label
        self.assertIn('no "Antara" label', self.reason(rows))

    def test_pickup_is_noted(self):
        out, _ = run([('t', tab(sthayi=[[''] * 6 + ['S', 'S'], ['S'] * 8]))])
        self.assertIn('The sthayi starts on beat 7.', out['L5F']['notes'])

    def test_two_tabs_for_one_shabad_change_nothing(self):
        out, status = run([('a', tab()), ('b', tab(sthayi=[['S'] * 8]))], {'L5F': {'sthayi': 'old'}})
        self.assertEqual(out, {'L5F': {'sthayi': 'old'}})
        self.assertTrue(all('More than one tab' in s['reason'] for s in status))

    def test_rerun_is_stable_and_missing_tabs_are_kept(self):
        first, _ = run([('t', tab())])
        self.assertEqual(w.sync([('t', tab())], SHABADS, first, {}, 'LATER')[0], first)
        self.assertEqual(run([], first)[0], first)

    def test_hand_converted_tab_left_alone_until_edited(self):
        rows, drafts = tab(), {'L5F': {'sthayi': 'by hand'}}
        known = {'t': {'ids': ['L5F'], 'hash': w.fingerprint(rows)}}
        self.assertEqual(run([('t', rows)], drafts, known)[0], drafts)
        self.assertEqual(run([('t', tab(sthayi=[['P'] * 8]))], drafts, known)[0]['L5F']['sthayi'], 'PPPP PPPP')


if __name__ == '__main__':
    unittest.main()
