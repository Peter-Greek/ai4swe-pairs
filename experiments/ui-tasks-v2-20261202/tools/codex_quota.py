"""Read-only Codex quota metadata from the running account VM (no inference). Appends one JSON line."""
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from ai4swe import vm, vm_clients

state = vm.active(vm.home())
os.environ[vm_clients.VM_ENV] = Path(state['run']).name
account = vm_clients.remote({'op': 'metadata', 'provider': 'codex-subscription'})['account']
quota = account.get('quota') or {}
line = {'checked_at': datetime.now(UTC).isoformat(), 'label': sys.argv[2] if len(sys.argv) > 2 else '',
        'plan': account.get('plan'), 'primary_used': (quota.get('primary') or {}).get('usedPercent'),
        'secondary_used': (quota.get('secondary') or {}).get('usedPercent'), 'credits': quota.get('credits'),
        'spend_control_reached': quota.get('spendControlReached')}
with open(sys.argv[1], 'a', encoding='utf-8') as handle:
    handle.write(json.dumps(line) + '\n')
print(json.dumps(line))
