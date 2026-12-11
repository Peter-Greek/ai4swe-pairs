"""Write measurement/preregistration.json once, before any call of the Opus-planner coding tier.

Records the pre-registration document's SHA-256, the measurement and calibration plan hashes, the frozen
source hash and the condition list. Refuses to run if either campaign database shows any attempt.
"""
import hashlib
import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PROJECT = HERE.parents[1]
DOCUMENT = PROJECT / 'docs/opus-tier-preregistration.md'


def attempts(plan):
    db = sqlite3.connect(f"file:{plan['database']}?mode=ro", uri=True)
    try:
        return db.execute('SELECT COUNT(*) FROM attempts').fetchone()[0]
    finally:
        db.close()


def main():
    target = HERE / 'measurement/preregistration.json'
    if target.exists():
        sys.exit('preregistration.json already exists; it is written once')
    plan = json.loads((HERE / 'measurement/plan.json').read_text(encoding='utf-8'))
    calibration = json.loads((HERE / 'calibration/plan.json').read_text(encoding='utf-8'))
    calls = attempts(plan) + attempts(calibration)
    if calls:
        sys.exit(f'{calls} attempts already exist; registration must precede every call')
    value = {'document': '../../../docs/opus-tier-preregistration.md',
             'sha256': hashlib.sha256(DOCUMENT.read_bytes()).hexdigest(),
             'plan_hash': plan['plan_hash'], 'calibration_plan_hash': calibration['plan_hash'],
             'source_hash': plan['source_hash'], 'task_suite': plan['task_suite'],
             'conditions': [c['id'] for c in plan['conditions']], 'workflows': len(plan['rows']),
             'instances': sorted(plan['task_hashes']),
             'calibration_instances': sorted(calibration['task_hashes']),
             'campaign_requests_by_provider': plan['campaign_requests_by_provider'],
             'campaign_tokens_by_provider': plan['campaign_tokens_by_provider'],
             'model_calls_before_registration': calls, 'registered_at_utc': datetime.now(UTC).isoformat()}
    target.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({k: value[k] for k in ('sha256', 'plan_hash', 'calibration_plan_hash', 'source_hash',
                                            'registered_at_utc')}, indent=2))


if __name__ == '__main__':
    main()
