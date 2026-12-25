"""Finds the shabad a tab title refers to, however it is spelled.

A Roman title ("Sab Jag Sacha"), a GurbaniAkhar-font line and every Gurmukhi line
in shabads-base.json are reduced to the same rough sound spelling, then compared.
Vowels, h and doubled letters count for little, since that is where spellings vary.
Standard library only.
"""
import re, unicodedata
from collections import Counter, defaultdict

MIN_SCORE = 0.80      # below this, nothing is "reasonably close"
MIN_SHORT = 0.90      # the same, for a title with fewer than 8 consonants
MIN_GAP = 0.03        # closer together than this, two shabads cannot be told apart
RAAG_BONUS = 0.06
MAIN_BONUS = 0.015    # Guru Granth Sahib Ji, over the other three sources
START_BONUS = 0.04    # titles are nearly always the start of a line
MID_WORD = 0.5        # cost of starting or ending inside a word
MIN_SOUNDS = 5        # consonants a title needs before it is worth searching

UNI = dict(zip('ਕਖਗਘਙਚਛਜਝਞਟਠਡਢਣਤਥਦਧਨਪਫਬਭਮਯਰਲਵੜਸਹਸ਼ਖ਼ਗ਼ਜ਼ਫ਼ਲ਼'.replace('਼', ''), 'kkggnccjjnttddnttddnpfbbmyrlvrshskgjfl'))
VOWEL = {'ਅ': 'a', 'ਆ': 'a', 'ਇ': 'i', 'ਈ': 'i', 'ਉ': 'u', 'ਊ': 'u', 'ਏ': 'e', 'ਐ': 'e', 'ਓ': 'o', 'ਔ': 'o', 'ਾ': 'a',
         'ਿ': 'i', 'ੀ': 'i', 'ੁ': 'u', 'ੂ': 'u', 'ੇ': 'e', 'ੈ': 'e', 'ੋ': 'o', 'ੌ': 'o', 'ੰ': 'n', 'ਂ': 'n'}
# GurbaniAkhar key -> sound. Its "i" is typed before the consonant it follows.
ASC = dict(zip('kKgGcCjJtTfFxqQdDnpPbBmXrlvVsh|\\SzZ&L', 'kkggccjjttddnttddnpfbbmyrlvrshnnsjgfl'))
ASC.update({'w': 'a', 'W': 'a', 'I': 'i', 'u': 'u', 'U': 'u', 'y': 'e', 'Y': 'e', 'o': 'o', 'O': 'o', 'M': 'n', 'N': 'n',
            'R': 'r', 'H': 'h', 'A': 'a', 'a': 'u', 'e': 'i', 'E': 'o'})


def sounds_gurmukhi(line):
    words = []
    for word in re.findall('[\u0a01-\u0a4d\u0a59-\u0a5e\u0a70-\u0a75]+', unicodedata.normalize('NFD', line)):
        out = ''
        for i, ch in enumerate(word):
            if ch in 'ਿੁ' and i == len(word) - 1 and i:
                continue  # silent grammatical endings
            out += UNI.get(ch) or VOWEL.get(ch, '')
        words.append(out)
    return words


def sounds_ascii(line):
    words = []
    for word in re.sub(r'\d+|[\[\]]', ' ', line).split():
        word = re.sub(r'i(.)', r'\1i', word)
        out = ''.join(ASC.get(ch, '') for ch in word)
        words.append(re.sub('[iu]$', '', out) if len(out) > 1 and word[-1] in 'iu' else out)
    return [w for w in words if w]


def sounds_roman(text):
    text = re.sub(r'([a-z])([A-Z])', r'\1 \2', text).lower()
    words = []
    for w in re.findall('[a-z]+', text):
        for a, b in (('sh', 's'), ('ch', 'c'), ('ph', 'f'), ('kh', 'k'), ('gh', 'g'), ('jh', 'j'), ('th', 't'), ('dh', 'd'),
                     ('bh', 'b'), ('ee', 'i'), ('oo', 'u'), ('ai', 'e'), ('ay', 'e'), ('au', 'o'), ('w', 'v'), ('z', 'j'),
                     ('q', 'k'), ('x', 'k')):
            w = w.replace(a, b)
        words.append(re.sub(r'(.)\1+', r'\1', w))
    return words


VOWELS = set('aeiou')
CLOSE = {frozenset(p): c for p, c in (('vb', .4), ('td', .5), ('rd', .5), ('yi', .1), ('yj', .5), ('sc', .5), ('kg', .5),
                                      ('pf', .4), ('nm', .4), ('vu', .2), ('vo', .2), ('ye', .1))}


def weight(ch):
    return .3 if ch in VOWELS or ch in 'hy' else 1.0


def swap(a, b):
    if a == b:
        return 0
    if a in VOWELS and b in VOWELS:
        return .15
    return CLOSE.get(frozenset(a + b), max(weight(a), weight(b)))


SWAP = {a + b: swap(a, b) for a in 'abcdefghijklmnopqrstuvwxyz' for b in 'abcdefghijklmnopqrstuvwxyz'}


def closeness(title, line, edges=None):
    """1.0 = the title is somewhere in the line, sound for sound.

    `edges` are the positions where words of the line begin, and its length.
    """
    # an inherent "a" is written in Roman but not in Gurmukhi, so it is nearly free
    skip_line = [.05 if c == 'a' else weight(c) for c in line]
    enter = [0.0 if edges is None or j in edges else MID_WORD for j in range(len(line) + 1)]
    prev = enter[:]
    for a in title:
        skip = .05 if a == 'a' else weight(a)
        last = prev[0] + skip
        cur = [last]
        for j, b in enumerate(line):
            cost = prev[j] + (0 if a == b else SWAP[a + b])
            if prev[j + 1] + skip < cost:
                cost = prev[j + 1] + skip
            if last + skip_line[j] < cost:
                cost = last + skip_line[j]
            cur.append(cost)
            last = cost
        prev = cur
    return 1 - min(p + e for p, e in zip(prev, enter)) / sum(weight(c) for c in title)


def bones(s):
    return ''.join(c for c in s if c not in VOWELS and c not in 'hy')


def pairs(s):
    s = bones(s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


class Finder:
    def __init__(self, shabads):
        self.lines, self.index = [], defaultdict(list)
        self.raags = {s.get('raag') for s in shabads if (s.get('raag') or '').startswith(('Raag ', 'Siree '))}
        for s in shabads:
            for n, line in enumerate(s['textLines']):
                words = sounds_gurmukhi(line)
                sound = ''.join(words)
                if len(bones(sound)) < 3:
                    continue
                for p in pairs(sound):
                    self.index[p].append(len(self.lines))
                edges = {0}
                for w in words:
                    edges.add(max(edges) + len(w))
                self.lines.append((s['shabadId'], s.get('raag'), sound, line, edges, s.get('source') == 'Guru Granth Sahib Ji'))

    def raag_named(self, texts):
        """The site's name for a raag written in any of these texts, or None."""
        best = (0, None)
        for text in texts:
            for word in sounds_roman(text):
                exact = [r for r in self.raags if ''.join(sounds_roman(r.replace('Raag ', ''))) == word]
                if exact:
                    return exact[0]
                if len(bones(word)) < 2:
                    continue
                for raag in self.raags:
                    name = ''.join(sounds_roman(raag.replace('Raag ', '')))
                    if abs(len(bones(name)) - len(bones(word))) <= 1 and word[0] == name[0]:
                        best = max(best, (min(closeness(word, name), closeness(name, word)), raag))
        return best[1] if best[0] >= .8 else None

    def search(self, words, raag=None):
        """-> [(score, shabad id, line)], best first, one per shabad."""
        title = ''.join(words)
        if len(words) < 2 or len(bones(title)) < MIN_SOUNDS:
            return []
        hits = Counter(i for p in pairs(title) for i in self.index.get(p, ()))
        need = max(1, len(pairs(title)) // 3)
        best = {}
        for i, n in hits.most_common(600):
            if n < need:
                break
            sid, line_raag, sound, line, edges, main = self.lines[i]
            score = closeness(title, sound, edges)
            if score > 1 - START_BONUS * 3 and closeness(title, sound[:len(title) + 2]) >= score - .02:
                score += START_BONUS
            score += (MAIN_BONUS if main else 0) + (RAAG_BONUS if raag and line_raag == raag else 0)
            if score > best.get(sid, (0,))[0]:
                best[sid] = (score, sid, line)
        return sorted(best.values(), key=lambda b: (-b[0], b[1]))

    def match(self, words, raag=None):
        """-> (shabad id, line) or None when nothing is close enough, or two are equally close."""
        found = self.search(words, raag)
        if not found or found[0][0] < (MIN_SCORE if len(bones(''.join(words))) >= 8 else MIN_SHORT):
            return None
        if len(found) > 1 and found[0][0] - found[1][0] < MIN_GAP:
            return None
        return found[0][1:]
