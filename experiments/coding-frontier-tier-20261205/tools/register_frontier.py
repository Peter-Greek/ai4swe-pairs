"""Two-stage registration for the frontier coding tier (written once per stage, before any call it covers).

    register_frontier.py screen          # stage 1: before any screen call
    register_frontier.py bands           # stage 2: band assignment from the finished screen (rule below)
    register_frontier.py correct-bands   # once: corrected assignment if bands.json misapplied the rule
    register_frontier.py measurement-X   # stage 2: before any call of measurement-X (X = medium or hard)

The band rule is the one in docs/frontier-tier-preregistration.md; this script only applies it.
"""
import csv
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PROJECT = HERE.parents[1]
DOCUMENT = PROJECT / 'docs/frontier-tier-preregistration.md'
SMALL = ('luna-low', 'hydrogen-low', 'haiku-low')
# Workflows lost to infrastructure count as missing (pre-registration, band rule). The harness records an
# interrupted call as status/failure 'interrupted_native_call' and an uncertain one as 'unknown'.
LOST = {'unknown', 'interrupted_native_call'}


def completed(row):
    return row['state'] == 'done' and row['status'] not in LOST and row.get('failure_kind', '') not in LOST


def bands_file():
    corrected = HERE / 'bands-corrected.json'
    return corrected if corrected.exists() else HERE / 'bands.json'


def attempts(plan):
    db = sqlite3.connect(f"file:{plan['database']}?mode=ro", uri=True)
    try:
        return db.execute('SELECT COUNT(*) FROM attempts').fetchone()[0]
    finally:
        db.close()


def doc_hash():
    return hashlib.sha256(DOCUMENT.read_bytes()).hexdigest()


def write_once(path, value):
    if path.exists():
        sys.exit(f'{path.name} already exists; it is written once')
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(value, indent=2))


def register_campaign(name):
    folder = HERE / name
    plan = json.loads((folder / 'plan.json').read_text(encoding='utf-8'))
    calls = attempts(plan)
    if calls:
        sys.exit(f'{calls} attempts already exist in {name}; registration must precede every call')
    value = {'stage': 1 if name == 'screen' else 2, 'campaign': name, 'document_sha256': doc_hash(),
             'plan_hash': plan['plan_hash'], 'source_hash': plan['source_hash'], 'task_suite': plan['task_suite'],
             'protocol': plan['protocol'], 'plan_chars': plan['plan_chars'], 'band': plan['band'],
             'families': plan['families'], 'conditions': [c['id'] for c in plan['conditions']],
             'workflows': len(plan['rows']), 'instances': sorted(plan['task_hashes']),
             'campaign_requests_by_provider': plan['campaign_requests_by_provider'],
             'campaign_tokens_by_provider': plan['campaign_tokens_by_provider'],
             'model_calls_before_registration': calls, 'registered_at_utc': datetime.now(UTC).isoformat()}
    if name != 'screen':
        bands = json.loads(bands_file().read_text(encoding='utf-8'))
        band = name.split('-', 1)[1]
        if sorted(plan['families']) != sorted(bands['bands'][band]) or bands['document_sha256'] != doc_hash():
            sys.exit('measurement families differ from the registered band assignment, or the document changed')
        value['bands_file'] = bands_file().name
        value['bands_sha256'] = hashlib.sha256(bands_file().read_bytes()).hexdigest()
    write_once(folder / 'preregistration.json', value)


def assign_bands(target='bands.json', note=None):
    screen = json.loads((HERE / 'screen/preregistration.json').read_text(encoding='utf-8'))
    if screen['document_sha256'] != doc_hash():
        sys.exit('the pre-registration document changed after stage 1')
    with open(HERE / 'screen/trials.csv', newline='', encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    table, bands = {}, {'medium': [], 'hard': []}
    for family in screen['families']:
        mine = [r for r in rows if r['task'].startswith(f'frontier-{family}-')]
        small = [r for r in mine if r['condition'] in {'solo-' + c for c in SMALL}]
        opus = [r for r in mine if r['condition'] == 'solo-opus-low']
        done = lambda group: [r for r in group if completed(r)]  # noqa: E731
        s = sum(r['success'] == 'True' for r in done(small))
        o = sum(r['success'] == 'True' for r in done(opus))
        if len(done(small)) < 7 or len(done(opus)) < 2:
            verdict = 'excluded: too few completed screen workflows'
        elif s >= 5:
            verdict = 'excluded: too easy (small solos pass more than half)'
        elif o == 0:
            verdict = 'excluded: Opus solo never passes'
        elif s >= 2:
            verdict = 'medium'
        else:
            verdict = 'hard'
        if verdict in bands:
            bands[verdict].append(family)
        table[family] = {'small_solo_passes': s, 'small_solo_completed': len(done(small)), 'opus_solo_passes': o,
                         'opus_solo_completed': len(done(opus)), 'verdict': verdict}
    value = {'document_sha256': doc_hash(), 'screen_plan_hash': screen['plan_hash'], 'families': table,
             'bands': bands, 'assigned_at_utc': datetime.now(UTC).isoformat()}
    if note:
        value.update(note)
    write_once(HERE / target, value)


if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else ''
    if target == 'bands':
        assign_bands()
    elif target == 'correct-bands':
        original = HERE / 'bands.json'
        assign_bands('bands-corrected.json', {
            'supersedes': {'file': original.name, 'sha256': hashlib.sha256(original.read_bytes()).hexdigest()},
            'correction': 'bands.json counted interrupted workflows (interrupted_native_call) as completed '
                          'failures; the pre-registered rule counts workflows lost to infrastructure as missing. '
                          'Same rule, same data; only the missing-workflow test was fixed.'})
    elif target == 'screen' or target in {'measurement-medium', 'measurement-hard'}:
        register_campaign(target)
    else:
        sys.exit(__doc__)
