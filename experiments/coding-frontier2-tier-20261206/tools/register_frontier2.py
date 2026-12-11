"""Two-stage registration for the second frontier coding tier (written once per stage, before any call it covers).

    register_frontier2.py screen          # stage 1: before any screen call
    register_frontier2.py bands           # stage 2: band assignment from the finished screen (rule below)
    register_frontier2.py measurement-X   # stage 2: before any call of measurement-X (X = medium or hard)

Amendment 1 (docs/frontier2-amendment-1.md, Dec 7) adds, for tier frontier2b:
    register_frontier2.py rescreen        # stage 1b: before any re-screen call (Haiku solos, 128K allowance)
    register_frontier2.py bands-amended   # band rule again, Haiku's solos taken from the finished re-screen
and measurement campaigns on tier frontier2b are registered against bands-amended.json.

The band rule is the one in docs/frontier2-preregistration.md; this script only applies it. Adapted by the
claude4 session from the first tier's register_frontier.py, including its corrected missing-workflow test.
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
DOCUMENT = PROJECT / 'docs/frontier2-preregistration.md'
AMENDMENT = PROJECT / 'docs/frontier2-amendment-1.md'
HAIKU_SOLO = 'solo-haiku-low'
SMALL = ('luna-low', 'hydrogen-low', 'haiku-low')
# Workflows lost to infrastructure count as missing (pre-registration, band rule). The harness records an
# interrupted call as status/failure 'interrupted_native_call' and an uncertain one as 'unknown'.
LOST = {'unknown', 'interrupted_native_call'}


def completed(row):
    return row['state'] == 'done' and row['status'] not in LOST and row.get('failure_kind', '') not in LOST


def bands_file(amended=False):
    return HERE / ('bands-amended.json' if amended else 'bands.json')


def amendment_hash():
    return hashlib.sha256(AMENDMENT.read_bytes()).hexdigest()


def trials(name):
    with open(HERE / name / 'trials.csv', newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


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
    value = {'stage': {'screen': 1, 'rescreen': '1b'}.get(name, 2), 'campaign': name, 'document_sha256': doc_hash(),
             'plan_hash': plan['plan_hash'], 'source_hash': plan['source_hash'], 'task_suite': plan['task_suite'],
             'protocol': plan['protocol'], 'plan_chars': plan['plan_chars'], 'band': plan['band'],
             'families': plan['families'], 'conditions': [c['id'] for c in plan['conditions']],
             'workflows': len(plan['rows']), 'instances': sorted(plan['task_hashes']),
             'campaign_requests_by_provider': plan['campaign_requests_by_provider'],
             'campaign_tokens_by_provider': plan['campaign_tokens_by_provider'],
             'model_calls_before_registration': calls, 'registered_at_utc': datetime.now(UTC).isoformat()}
    amended = plan.get('tier') == 'frontier2b'
    if amended:
        value.update(tier='frontier2b', amendment=AMENDMENT.name, amendment_sha256=amendment_hash(),
                     code_output_by_model=plan['code_output_by_model'], native_seconds=plan['native_seconds'],
                     call_lead_seconds=plan['call_lead_seconds'])
    if name == 'rescreen':
        screen = json.loads((HERE / 'screen/plan.json').read_text(encoding='utf-8'))
        if (not amended or [c['id'] for c in plan['conditions']] != [HAIKU_SOLO]
                or plan['task_hashes'] != screen['task_hashes']):
            sys.exit('the re-screen must be tier frontier2b, Haiku solos only, on the screen instances exactly')
    elif name != 'screen':
        bands = json.loads(bands_file(amended).read_text(encoding='utf-8'))
        band = name.split('-', 1)[1]
        if sorted(plan['families']) != sorted(bands['bands'][band]) or bands['document_sha256'] != doc_hash():
            sys.exit('measurement families differ from the registered band assignment, or the document changed')
        if amended and bands.get('amendment_sha256') != amendment_hash():
            sys.exit('the amendment changed after the amended band assignment')
        value['bands_file'] = bands_file(amended).name
        value['bands_sha256'] = hashlib.sha256(bands_file(amended).read_bytes()).hexdigest()
    write_once(folder / 'preregistration.json', value)


def assign_bands(target='bands.json', note=None, rows=None):
    screen = json.loads((HERE / 'screen/preregistration.json').read_text(encoding='utf-8'))
    if screen['document_sha256'] != doc_hash():
        sys.exit('the pre-registration document changed after stage 1')
    rows = trials('screen') if rows is None else rows
    table, bands = {}, {'medium': [], 'hard': []}
    for family in screen['families']:
        mine = [r for r in rows if r['task'].startswith(f'frontier2-{family}-')]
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


def assign_amended_bands():
    """Amendment 1: the registered rule, with each family's Haiku solos taken from the finished re-screen."""
    registration = json.loads((HERE / 'rescreen/preregistration.json').read_text(encoding='utf-8'))
    plan = json.loads((HERE / 'rescreen/plan.json').read_text(encoding='utf-8'))
    if registration['amendment_sha256'] != amendment_hash() or registration['plan_hash'] != plan['plan_hash']:
        sys.exit('the amendment or the re-screen plan changed after the re-screen was registered')
    rescreen = trials('rescreen')
    if len(rescreen) != len(plan['rows']) or any(r['state'] != 'done' for r in rescreen):
        sys.exit('the re-screen is not finished')
    if {r['condition'] for r in rescreen} != {HAIKU_SOLO}:
        sys.exit('the re-screen holds conditions other than Haiku solos')
    rows = [r for r in trials('screen') if r['condition'] != HAIKU_SOLO] + rescreen
    assign_bands('bands-amended.json', {'amendment': AMENDMENT.name, 'amendment_sha256': amendment_hash(),
                                        'rescreen_plan_hash': plan['plan_hash'],
                                        'haiku_solo_rows_from': 'rescreen'}, rows)


if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else ''
    if target == 'bands':
        assign_bands()
    elif target == 'bands-amended':
        assign_amended_bands()
    elif target in {'screen', 'rescreen', 'measurement-medium', 'measurement-hard'}:
        register_campaign(target)
    else:
        sys.exit(__doc__)
