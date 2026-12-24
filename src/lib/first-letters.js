// First-letter search: turns what someone types, and each line's stored first
// letters, into the same plain form so they can be compared.

// GurbaniAkhar keyboard. '<' is that font's key for ੴ.
const KEYMAP = {
  a: 'ੳ', A: 'ਅ', e: 'ੲ', E: 'ਓ', s: 'ਸ', S: 'ਸ਼', h: 'ਹ',
  k: 'ਕ', K: 'ਖ', g: 'ਗ', G: 'ਘ',
  c: 'ਚ', C: 'ਛ', j: 'ਜ', J: 'ਝ', z: 'ਜ਼',
  t: 'ਟ', T: 'ਠ', f: 'ਡ', F: 'ਢ', x: 'ਣ',
  q: 'ਤ', Q: 'ਥ', d: 'ਦ', D: 'ਧ', n: 'ਨ',
  p: 'ਪ', P: 'ਫ', b: 'ਬ', B: 'ਭ', m: 'ਮ',
  X: 'ਯ', r: 'ਰ', l: 'ਲ', L: 'ਲ਼', v: 'ਵ', V: 'ੜ',
  Z: 'ਗ਼', '<': 'ੴ', '|': 'ਙ', '\\': 'ਞ',
  0: '੦', 1: '੧', 2: '੨', 3: '੩', 4: '੪', 5: '੫', 6: '੬', 7: '੭', 8: '੮', 9: '੯',
};

// The index stores a word starting with a vowel under its carrier letter.
const CARRIER = { ਆ: 'ਅ', ਐ: 'ਅ', ਔ: 'ਅ', ਇ: 'ੲ', ਈ: 'ੲ', ਏ: 'ੲ', ਉ: 'ੳ', ਊ: 'ੳ' };

// Drops spaces, dandas and the nukta (dot below), so ਸ and ਸ਼ find each other.
// Search is more forgiving this way, and the texts are not consistent about it.
export function foldLetters(text) {
  return (text || '').normalize('NFD').replace(/[\s।॥\u0a3c]/g, '').replace(/[ਆਐਔਇਈਏਉਊ]/g, (c) => CARRIER[c]);
}

// Roman keys ("kmrns"), Gurmukhi letters ("ਕਮਰਨਸ") or a pasted Gurmukhi line
// ("ਕਲ ਮਹਿ ਰਾਮ"), as folded first letters. '' when nothing is usable.
export function toFirstLetters(input) {
  const text = input.normalize('NFD');
  if (/[\u0a05-\u0a39\u0a59-\u0a5e\u0a72-\u0a74]/.test(text)) {
    const words = text.replace(/[^\u0a00-\u0a7f\s]/g, '').split(/\s+/).filter(Boolean);
    const isLine = words.length > 1 || /[\u0a01-\u0a03\u0a3e-\u0a4d\u0a70\u0a71]/.test(text);
    return foldLetters(isLine ? words.map((w) => w[0]).join('') : words.join(''));
  }
  return foldLetters([...input].map((ch) => KEYMAP[ch] || '').join(''));
}
