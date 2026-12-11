"""Metadata-only identity check of the measurement models on the account VM (no inference).

Starts the account VM headlessly for at most 12 minutes, installs the current guest bridge, runs
`vm_clients.identity` for luna/haiku/hydrogen/opus (team plan, extra usage off, Codex quota and catalogs),
writes a summary without account identifiers and stops the VM again.

    .venv/Scripts/python.exe experiments/ui-browser-measurement-20261204/tools/identity_check.py OUT.json
"""
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from ai4swe import subscriptions, vm, vm_clients
from ai4swe.providers import ProviderError

KEEP = {'claude-subscription': ('loggedIn', 'authMethod', 'apiProvider', 'subscriptionType', 'hasExtraUsageEnabled',
                                'billingType', 'seatTier', 'profile'),
        'codex-subscription': ('auth_type', 'plan', 'quota'),
        'google-subscription': ('route', 'use_g1_credits_override', 'visual_input', 'fresh_home_auth_only')}


def main(out):
    home = vm.home()
    state = vm.active(home)
    if state and state.get('running'):
        raise SystemExit('The account VM is already running; not touching it')
    state = vm.start(home, 'login', minutes=12, visible=False)
    summary = {'checked_at': datetime.now(UTC).isoformat(), 'inference_calls': 0, 'models': {}}
    try:
        os.environ[vm_clients.VM_ENV] = Path(state['run']).name
        until = time.monotonic() + 120
        while True:
            try:
                if vm.ssh(home, 'true', timeout=10)['exit_code'] == 0:
                    break
            except (TimeoutError, OSError):
                pass
            if time.monotonic() > until:
                raise RuntimeError('account VM SSH not ready')
            time.sleep(1)
        summary['bridge_sha256'] = vm_clients.deploy()
        for model in subscriptions.reasoning_models(('luna', 'haiku', 'hydrogen', 'opus'), ('low',)):
            try:
                identity = vm_clients.identity(model)
                account = identity['account']
                entry = {'verified': True, 'requested_model': model.model, 'cli_version': identity['cli_version'],
                         'account': {k: account.get(k) for k in KEEP[model.provider]}}
                if 'available_models' in account:
                    wanted = model.model if model.provider == 'codex-subscription' else model.model + '-' + model.effort
                    entry['catalog_lists_model'] = wanted in account['available_models']
            except (ProviderError, ValueError, OSError) as exc:
                entry = {'verified': False, 'reason': f'{type(exc).__name__}: {exc}'}
            summary['models'][model.id] = entry
    finally:
        os.environ.pop(vm_clients.VM_ENV, None)
        vm.request(home, 'stop')
        end = time.monotonic() + 150
        while time.monotonic() < end and (vm.active(home) or {}).get('running'):
            time.sleep(2)
        summary['account_vm_running_after'] = bool((vm.active(home) or {}).get('running'))
        Path(out).write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
        print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main(sys.argv[1])
