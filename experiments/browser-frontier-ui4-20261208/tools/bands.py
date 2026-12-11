"""Write bands.json once from the valid screen results, by the registered band rule. No model or VM is contacted.

Per family over its three screen instances: s = passes of the six fast solos (Hydrogen, Haiku), o = passes of
the three Opus solos. Excluded if fewer than 5 of 6 fast or fewer than 2 of 3 Opus solos are valid; excluded as
too easy if s >= 3; excluded as unsolvable if o = 0; medium if s is 1 or 2; hard if s = 0.
"""
import hashlib
import json
import sys
from datetime import UTC, datetime

import tier as T


def assign(results, rows):
    families = {}
    for family in T.FAMILIES:
        fast = [r for r in results.values() if rows[r['run_id']]['task_id'].startswith(f'b4-{family}-')
                and r['condition'] in T.FAST_SOLOS]
        opus = [r for r in results.values() if rows[r['run_id']]['task_id'].startswith(f'b4-{family}-')
                and r['condition'] == 'solo-opus-low']
        s, o = sum(r['success'] for r in fast), sum(r['success'] for r in opus)
        if len(fast) < 5 or len(opus) < 2:
            band, why = 'excluded', f'incomplete: {len(fast)}/6 fast and {len(opus)}/3 Opus solos valid'
        elif s >= 3:
            band, why = 'excluded', 'too easy (s >= 3)'
        elif o == 0:
            band, why = 'excluded', 'not solved by Opus (o = 0)'
        else:
            band, why = ('hard', 's = 0, o >= 1') if s == 0 else ('medium', '1 <= s <= 2, o >= 1')
        families[family] = {'band': band, 'reason': why, 's': s, 'fast_valid': len(fast), 'o': o,
                            'opus_valid': len(opus),
                            'by_condition': {c: [int(r['success']) for r in sorted(fast + opus, key=lambda x: x['task_id'])
                                                 if r['condition'] == c] for c in T.SCREEN_CONDITIONS}}
    return families


def main():
    if T.BANDS.exists():
        sys.exit('bands.json already exists; it is written once')
    stage = T.Stage('screen')
    todo, exhausted = stage.pending()
    if todo and '--final' not in sys.argv:
        sys.exit(f'{len(todo)} screen rows still pending; pass --final only when collection has ended')
    families = assign(stage.valid_results(), stage.rows_by_id())
    value = {'rule': 'docs/browser-frontier-ui4-preregistration.md, Stage 1 band rule',
             'document_sha256': hashlib.sha256(T.DOCUMENT.read_bytes()).hexdigest(),
             'screen_plan_hash': stage.prereg()['plan_hash'],
             'screen_preregistration_sha256': hashlib.sha256((stage.root / 'preregistration.json').read_bytes()).hexdigest(),
             'pending_rows': todo, 'exhausted_rows': exhausted, 'families': families,
             'medium': [f for f in T.FAMILIES if families[f]['band'] == 'medium'],
             'hard': [f for f in T.FAMILIES if families[f]['band'] == 'hard'],
             'written_at_utc': datetime.now(UTC).isoformat()}
    T.BANDS.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({f: (v['band'], v['s'], v['o']) for f, v in families.items()}, indent=2))


if __name__ == '__main__':
    main()
