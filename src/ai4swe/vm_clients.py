"""Opt-in VM subscription transport. Keeps the existing inference permit/ledger."""
from __future__ import annotations

import base64
import hashlib
import inspect
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from . import subscriptions
from .providers import ProviderError, UsageLimitReached
from .schema import digest, write_json
from .vm import active, home, ssh

VM_ENV = 'AI4SWE_SUBSCRIPTION_VM'
QUOTA_ENV = 'AI4SWE_VM_CODEX_QUOTA_CEILING'
WORKER = '/opt/ai4swe/study-client.py'
# Since Dec 4, 2026 study Claude calls use the CSCI 680 team-plan profile (guest ~/.claude2).
CLAUDE_PROFILE = '.claude2'


def session():
    state = active(home())
    if (not state or not state.get('running') or state['mode'] != 'login'
            or Path(state['run']).name != os.environ.get(VM_ENV)):
        raise ProviderError('The explicitly bound account VM is unavailable; no host fallback')
    return state


def worker_source():
    return ((Path(__file__).parent / 'assets/vm-study-client.py').read_text()
            + '\n' + inspect.getsource(subscriptions.codex_account)
            + '\n' + inspect.getsource(subscriptions.check_google_customizations) + '\nmain()\n')


def deploy():
    session()
    source = worker_source()
    code = f"from pathlib import Path\np=Path({WORKER!r})\np.write_text({source!r})\np.chmod(0o755)\nprint('installed')\n"
    result = ssh(home(), 'sudo python3 -', data=code, timeout=20)
    if result['exit_code']:
        raise ProviderError('Could not install the trusted guest client bridge')
    return hashlib.sha256(source.encode()).hexdigest()


def remote(packet, timeout=40):
    session()
    result = ssh(home(), 'sudo -u research -H /usr/bin/python3 ' + WORKER,
                 data=json.dumps(packet), timeout=timeout, output_limit=8_000_000, input_limit=2_000_000)
    if result['exit_code']:
        raise ProviderError('Guest client bridge failed: ' + result['stderr'][-500:])
    return json.loads(result['stdout'])


def identity(model):
    if model.provider not in {'claude-subscription', 'codex-subscription', 'google-subscription'}:
        raise ProviderError('Only installed subscription CLI routes are admitted')
    data = remote({'op': 'metadata', 'provider': model.provider})
    account = data['account']
    if model.provider == 'codex-subscription':
        subscriptions.check_codex_account(account, int(os.environ.get(QUOTA_ENV, '80')))
        if model.model not in account['available_models']:
            raise ProviderError('Requested Codex model absent from native VM catalog; no fallback')
    elif model.provider == 'google-subscription':
        if model.model + '-' + model.effort not in account['available_models']:
            raise ProviderError('Requested Google model/effort absent from native catalog; no fallback')
    elif not (account.get('loggedIn') is True and account.get('authMethod') == 'claude.ai'
              and account.get('apiProvider') == 'firstParty' and account.get('hasExtraUsageEnabled') is False
              and account.get('billingType') == 'stripe_subscription'
              and account.get('profile') == CLAUDE_PROFILE and account.get('subscriptionType') == 'team'):
        raise ProviderError('VM Claude team-plan subscription/disabled extra usage could not be verified')
    return {'provider': model.provider, 'requested_model': model.model, 'effort': model.effort,
            'executable': data['executable'], 'executable_sha256': digest(data['runtime_hashes']),
            'cli_version': data['cli_version'], 'account': account, 'billing': 'subscription-only',
            'transport': 'vm', 'vm_session': Path(session()['run']).name,
            'worker_sha256': hashlib.sha256(worker_source().encode()).hexdigest(), 'tools': 'disabled/denied'}


def validate(model, permit):
    from .safety import SafetyError
    frozen = permit.get('cli_identities', {}).get(model.id) or {}
    if int(os.environ.get(QUOTA_ENV, '80')) != permit.get('codex_quota_ceiling', 80):
        raise SafetyError('The frozen quota ceiling changed')
    import shutil

    import psutil
    owner = permit.get('controller_owner')
    if owner:
        try:
            if abs(psutil.Process(owner['pid']).create_time() - owner['created']) > .01:
                raise ProviderError('Controller ownership changed; native delivery blocked')
        except (psutil.Error, KeyError, TypeError):
            raise ProviderError('Controller is unavailable; native delivery blocked') from None
    heartbeat = permit.get('controller_heartbeat')
    if heartbeat:
        try:
            beat = json.loads(Path(heartbeat).read_text())
            if beat.get('owner') != owner or not 0 <= time.time() - beat['epoch'] <= 90:
                raise ValueError('stale heartbeat')
        except (OSError, ValueError, KeyError, TypeError):
            raise ProviderError('Controller heartbeat is unavailable; native delivery blocked') from None
    if psutil.virtual_memory().available < 8 * 1024**3 or shutil.disk_usage(home()).free < 20 * 1024**3:
        raise SafetyError('Host resource reserve reached')
    ledger = json.loads(Path(permit['ledger']).read_text())
    used = ledger.get('current_usage_by_model', {}).get(model.id, {}).get('requests', 0)
    if used >= permit.get('max_requests_by_model', {}).get(model.id, permit['max_requests']):
        raise SafetyError('Per-model request cap reached')
    if (frozen.get('transport') != 'vm' or frozen.get('vm_session') != Path(session()['run']).name
            or frozen.get('worker_sha256') != hashlib.sha256(worker_source().encode()).hexdigest()):
        raise SafetyError('VM/client bridge changed after arming')


def complete(model, messages, max_output, timeout):
    from .safety import PERMIT_ENV
    permit = json.loads(Path(os.environ[PERMIT_ENV]).read_text())
    try:
        fresh = identity(model)
    except ProviderError as exc:
        # Metadata-only admission failed before any native inference command was submitted.
        raise ProviderError(str(exc), native_usage=(0, 0), delivery='not-sent') from None
    frozen = permit['cli_identities'][model.id]
    if fresh['executable_sha256'] != frozen['executable_sha256']:
        raise ProviderError('Native VM client changed after arming', native_usage=(0, 0), delivery='not-sent')
    folder = Path(permit['cli_runs']) / (model.id + '-' + __import__('uuid').uuid4().hex)
    folder.mkdir(parents=True)
    images = []
    latest = next((m['images'][-1] for m in reversed(messages) if m.get('images')), None)
    if latest:
        image_path = Path(latest).resolve()
        if not any(image_path.is_relative_to(Path(p).resolve()) for p in permit.get('image_roots', [])):
            raise ProviderError('Image outside this study; native model not invoked')
        if image_path.is_symlink() or image_path.stat().st_nlink != 1 or image_path.stat().st_size > 700000:
            raise ProviderError('Invalid task image input')
        data = image_path.read_bytes()
        if data[:8] != b'\x89PNG\r\n\x1a\n':
            raise ProviderError('Image must be a task PNG')
        images = [base64.b64encode(data).decode()]
    schema = messages[0].get('response_schema')
    if schema is not None:
        from . import coding_protocol, compact_protocol
        if schema in compact_protocol.schemas():
            prompt = compact_protocol.render(messages, max_output)
        elif schema in coding_protocol.schemas():
            prompt = coding_protocol.render(messages, max_output)
        else:
            raise ProviderError('Only fixed coding schemas are admitted')
    else:
        prompt = ('Use no native tools. Return exactly the requested JSON, no Markdown. '
              f'Requested output ceiling: {max_output} tokens.\n'
                  + json.dumps({'conversation': [{k: m[k] for k in ('role', 'content')} for m in messages]}))
    argv, stdin = subscriptions.command(model, fresh['executable'], prompt, folder, max_output,
                                         messages[0]['content'], strict=True, response_schema=schema)
    write_json(folder / 'request.json', {'messages': messages, 'identity': fresh, 'requested_output_tokens': max_output})
    start = time.monotonic()
    call_limit = permit.get('native_call_seconds', 180)
    # 480 s for every coding tier; the exploratory Haiku probe (128K output) allows up to 45 minutes.
    if type(call_limit) is not int or not 1 <= call_limit <= 2700:
        raise ProviderError('Invalid bounded native call limit')
    if permit.get('not_after'):
        remaining = (datetime.fromisoformat(permit['not_after']) - datetime.now(UTC)).total_seconds() - 1
        if remaining <= 0:
            raise ProviderError('Inference window ended during metadata admission', native_usage=(0, 0), delivery='not-sent')
        timeout = min(timeout, remaining)
    data = remote({'op': 'turn', 'provider': model.provider, 'argv': argv, 'stdin': stdin,
                   'timeout': min(timeout, call_limit), 'max_output': max_output, 'images': images,
                   'response_schema': schema, 'unit': permit.get('native_unit'),
                   **({'thinking': 'off'} if permit.get('thinking') == 'off' else {})},
                  timeout=min(timeout, call_limit) + 20)
    write_json(folder / 'native.json', data)
    if data['exit_code']:
        limit = (subscriptions.claude_usage_limit(data['stdout'])
                 if model.provider == 'claude-subscription' and permit.get('provider_pause_file') else None)
        if limit is not None:
            raise UsageLimitReached(f'Claude usage limit reached with zero native usage: {limit}; provider paused',
                                    provider=model.provider, detail=limit)
        raise ProviderError(f"VM client exited {data['exit_code']}; bounded evidence saved; no retry",
            native_usage=subscriptions.terminal_usage(model.provider, data['stdout'], model.model, model.effort))
    # A tool-disabled Claude turn that still took 2 native turns is charged but not executed (opt-in per run).
    tools_disabled = (model.provider == 'claude-subscription' and '--tools' in argv
                      and argv[argv.index('--tools') + 1] == '')
    recoverable = permit.get('claude_two_turn_recoverable') is True and schema is None and tools_disabled
    try:
        reply = subscriptions.parse_reply(model.provider, data['stdout'], model.model, model.effort, strict=True,
                                         response_schema=schema, recoverable_extra_turn=recoverable)
    except (ProviderError, ValueError, TypeError, KeyError) as exc:
        raise ProviderError(str(exc), native_usage=subscriptions.terminal_usage(
            model.provider, data['stdout'], model.model, model.effort)) from None
    reply.seconds = time.monotonic() - start
    reply.transport = 'vm-' + model.provider
    return reply
