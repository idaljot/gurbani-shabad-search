#!/usr/bin/env python3
"""Fails if the working copy lost anything that the last commit had.

The weekly job runs this after the sync and before publishing:
  - every shabad with notation still has some, and every version and section of it;
  - notation-history.json and first-notated.json only grew.
"""
import json, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ('shabads.json', 'draft-notation.json', 'notation-history.json', 'first-notated.json')
FIELDS = ('sthayi', 'antara', 'alaap', 'taal', 'key')


def parts(shabads, drafts):
    """{shabad id: the kinds of thing its page shows}"""
    out = {}
    for s in shabads:
        kinds = {f for f in FIELDS if s.get(f)}
        if kinds:
            out[s['shabadId']] = kinds
    for sid, d in drafts.items():
        kinds = out.setdefault(sid, set())
        kinds |= {f for f in FIELDS if d.get(f)}  # drafts from before the beat grid
        for v in d.get('versions', []):
            kinds |= {s['kind'] for s in v['sections'] if s['cycles']} | {'taal'}
    return {sid: kinds for sid, kinds in out.items() if kinds}


def problems(old, new):
    out = []
    before, after = (parts(x['shabads.json'], x['draft-notation.json']) for x in (old, new))
    for sid in sorted(before):
        if sid not in after:
            out.append(f'{sid} lost its notation')
        elif before[sid] - after[sid]:
            out.append(f'{sid} lost its {", ".join(sorted(before[sid] - after[sid]))}')
    for sid, d in old['draft-notation.json'].items():
        count = len(new['draft-notation.json'].get(sid, {}).get('versions', []))
        if count < len(d.get('versions', [])):
            out.append(f'{sid} lost a version')
    for sid, entries in old['notation-history.json'].items():
        if new['notation-history.json'].get(sid, [])[:len(entries)] != entries:
            out.append(f'the history of {sid} was changed')
    for sid, day in old['first-notated.json'].items():
        if new['first-notated.json'].get(sid) != day:
            out.append(f'the first date of {sid} was changed')
    return out


def main():
    ref = sys.argv[1] if len(sys.argv) > 1 else 'HEAD'
    old, new = {}, {}
    for f in FILES:
        path = f'src/data/{f}'
        new[f] = json.loads((ROOT / path).read_text('utf-8'))
        got = subprocess.run(['git', 'show', f'{ref}:{path}'], cwd=ROOT, capture_output=True)
        listed = subprocess.run(['git', 'ls-tree', '--name-only', ref, path], cwd=ROOT, capture_output=True, check=True)
        if got.returncode and listed.stdout.strip():
            sys.exit(f'Cannot read {path} from {ref}.')
        old[f] = json.loads(got.stdout) if not got.returncode else ({} if f != 'shabads.json' else [])
    bad = problems(old, new)
    if bad:
        sys.exit('Nothing may be removed:\n  ' + '\n  '.join(bad))
    print(f"Nothing lost: {len(parts(new['shabads.json'], new['draft-notation.json']))} shabads have notation.")


if __name__ == '__main__':
    main()
