"""Root-owned guest bridge. Only two installed subscription clients, no task grader."""
import base64
import hashlib
import json
import os
import queue  # noqa: F401 - used by the controller-linked metadata function
import shutil
import subprocess
import tempfile
import threading  # noqa: F401 - used by the controller-linked metadata function
import time
import uuid
from pathlib import Path

NO_WINDOW = 0


class ProviderError(RuntimeError):
    pass


def link_google_auth(home):
    """Use native login files in place; never expose saved conversations/config."""
    source = Path.home() / '.gemini/antigravity-cli'
    names = ('antigravity-oauth-token', 'installation_id')
    for name in names:
        path = source / name
        if (path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid()
                or path.stat().st_nlink != 1 or path.stat().st_size > 1_000_000):
            raise ValueError('Google native login store is missing or unsafe; no credential copies/fallback')
    target = home / '.gemini/antigravity-cli'
    target.mkdir(parents=True, mode=0o700)
    for name in names:
        (target / name).symlink_to(source / name)


# Claude sign-in profile used for study calls. Since Dec 4, 2026: the CSCI 680 team plan in ~/.claude2
# (the `claude2` guest command). Earlier cohorts used the default ~/.claude profile (frozen in their sources).
CLAUDE_PROFILE = '.claude2'


def safe_env():
    user = Path.home()
    return {'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': str(user), 'LANG': 'C.UTF-8',
            'HTTPS_PROXY': 'http://127.0.0.1:3128', 'HTTP_PROXY': 'http://127.0.0.1:3128',
            'https_proxy': 'http://127.0.0.1:3128', 'http_proxy': 'http://127.0.0.1:3128',
            'NO_PROXY': 'localhost,127.0.0.1,::1', 'no_proxy': 'localhost,127.0.0.1,::1',
            'NODE_USE_ENV_PROXY': '1', 'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1',
            # Go's HTTP/1 client avoids intermittent EOFs through the restricted CONNECT proxy.
            # Certificate verification and the network allowlist remain enabled.
            'GODEBUG': 'http2client=0',
            'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC': '1', 'CLAUDE_CODE_MAX_RETRIES': '0',
            'CLAUDE_CODE_NONSTREAMING_TIMEOUT_RETRIES': '0',
            'XDG_RUNTIME_DIR': f'/run/user/{os.getuid()}',
            'DBUS_SESSION_BUS_ADDRESS': f'unix:path=/run/user/{os.getuid()}/bus', 'NO_COLOR': '1', 'CI': '1'}


def main():
    packet = json.load(__import__('sys').stdin)
    provider = packet['provider']
    name = {'codex-subscription': 'codex', 'claude-subscription': 'claude', 'google-subscription': 'agy'}[provider]
    exe = shutil.which(name)
    if packet['op'] == 'metadata':
        version = subprocess.check_output([exe, '--version'], env=safe_env(), text=True, timeout=15).strip()
        hashes = {str(Path(exe).resolve()): hashlib.sha256(Path(exe).read_bytes()).hexdigest()}
        if name == 'codex':
            for binary in Path('/usr/local/lib/node_modules/@openai/codex').glob('node_modules/*/*/vendor/*/codex/codex'):
                hashes[str(binary)] = hashlib.sha256(binary.read_bytes()).hexdigest()
            account = globals()['codex_account'](exe)
        elif name == 'claude':
            profile = Path.home() / CLAUDE_PROFILE
            result = subprocess.run([exe, 'auth', 'status'], env={**safe_env(), 'CLAUDE_CONFIG_DIR': str(profile)},
                                    capture_output=True, text=True, timeout=15)
            auth = json.loads(result.stdout)
            config = json.loads((profile / '.claude.json').read_text())
            native = config.get('oauthAccount') or {}
            account = {k: auth.get(k) for k in ['loggedIn', 'authMethod', 'apiProvider', 'subscriptionType']}
            account.update({k: native.get(k) for k in ['hasExtraUsageEnabled', 'billingType', 'profileFetchedAt', 'seatTier']})
            account['profile'] = CLAUDE_PROFILE
        else:
            globals()['check_google_customizations']()
            settings = Path.home() / '.gemini/antigravity-cli/settings.json'
            config = json.loads(settings.read_text()) if settings.exists() else {}
            if config.get('modelProvider') or config.get('customModelsConfig') or config.get('gcp'):
                raise ValueError('Google custom/API/Cloud routing configured')
            # Prove the same auth-only empty-home profile before any inference permit.
            with tempfile.TemporaryDirectory(prefix='ai4swe-google-catalog-') as temporary:
                profile = Path(temporary)
                link_google_auth(profile)
                env = safe_env()
                env.update(HOME=str(profile), XDG_CONFIG_HOME=str(profile / '.config'),
                           XDG_CACHE_HOME=str(profile / '.cache'))
                catalog = subprocess.check_output([exe, 'models'], env=env, text=True, timeout=20)
            account = {'route': 'native signed-in account', 'use_g1_credits_override': False,
                       'available_models': [line.split()[0] for line in catalog.splitlines() if line.strip()],
                       'visual_input': False, 'fresh_home_auth_only': True}
        print(json.dumps({'executable': exe, 'cli_version': version, 'runtime_hashes': hashes, 'account': account}))
        return
    if packet['op'] != 'turn':
        raise ValueError('Unknown bridge operation')
    argv = packet['argv']
    if argv[0] != exe or '--dangerously-skip-permissions' in argv:
        raise ValueError('Invalid installed client')
    required = (['--tools', '--restricted', '--safe-mode', '--no-session-persistence'] if name == 'claude'
                else ['--sandbox', '--ephemeral', '--ignore-user-config', '--ignore-rules'] if name == 'codex'
                else ['--settings', '--disable-slash-commands', '--input-format', '--output-format'])
    if any(flag not in argv for flag in required):
        raise ValueError('Client isolation flags missing')
    if name == 'claude' and argv[argv.index('--tools') + 1] != '':
        raise ValueError('Native tools must be empty')
    if name == 'codex' and ('features.shell_tool=false' not in argv or 'features.code_mode_host=false' not in argv):
        raise ValueError('Native execution must be disabled')
    if name == 'agy':
        settings = json.loads(argv[argv.index('--settings') + 1])
        denied = {action + '(*)' for action in ['command', 'read_file', 'write_file', 'read_url', 'execute_url', 'mcp', 'unsandboxed']}
        if (settings.get('permissions') != {'allow': [], 'ask': [], 'deny': list(settings.get('permissions', {}).get('deny', []))}
                or set(settings['permissions']['deny']) != denied or settings.get('useG1Credits') is not False):
            raise ValueError('Google tools/paid credit routes must be denied')
        if packet.get('images'):
            raise ValueError('Google headless image input is unsupported; no OCR/text fallback')
    timeout = min(2700, max(1, int(packet['timeout'])))
    unit = packet.get('unit') or 'ai4swe-call-' + uuid.uuid4().hex
    if not __import__('re').fullmatch(r'ai4swe-call-[0-9a-f]{32}', unit):
        raise ValueError('Invalid owned native unit')
    with tempfile.TemporaryDirectory(prefix='ai4swe-model-') as temporary:
        root = Path(temporary)
        for child in ['home', 'work', 'temp']:
            (root / child).mkdir()
        if name == 'agy':
            link_google_auth(root / 'home')
        schema = packet.get('response_schema')
        if schema is not None:
            compact = any(schema == {'type': 'object', 'properties': {key: {'type': 'string'}},
                'required': [key], 'additionalProperties': False} for key in ('plan', 'source'))
            if not compact and (set(schema) != {'type', 'properties', 'required', 'additionalProperties'}
                    or schema['type'] != 'object' or schema['additionalProperties'] is not False
                    or schema['required'] != ['action', 'path', 'text']
                    or set(schema['properties']) != {'action', 'path', 'text'}
                    or schema['properties']['path'] != {'type': 'string'}
                    or schema['properties']['text'] != {'type': 'string'}
                    or schema['properties']['action'] not in [
                        {'type': 'string', 'enum': ['delegate', 'done']},
                        {'type': 'string', 'enum': ['files.list', 'files.read', 'files.write', 'code.test', 'report']},
                        {'type': 'string', 'enum': ['files.list', 'files.read', 'files.write', 'code.test', 'done']},
                        {'type': 'string', 'enum': ['delegate']},
                        {'type': 'string', 'enum': ['files.list', 'files.read', 'files.write', 'code.test']}]):
                raise ValueError('Only the fixed coding action schema is allowed')
            if name == 'codex':
                path = root / 'response-schema.json'
                path.write_text(json.dumps(schema))
                argv = list(argv)
                argv[argv.index('--output-schema') + 1] = str(path)
        images = packet.get('images') or []
        if len(images) > 1:
            raise ValueError('Only the latest task screenshot may be supplied')
        stdin = packet['stdin']
        if images:
            image = base64.b64decode(images[0], validate=True)
            if len(image) > 700000 or image[:8] != b'\x89PNG\r\n\x1a\n':
                raise ValueError('Invalid bounded PNG input')
            if name == 'codex':
                path = root / 'work/observation.png'
                path.write_bytes(image)
                argv = argv[:-1] + ['--image', str(path), argv[-1]]
            else:
                argv = list(argv)
                argv[argv.index('--output-format') + 1] = 'stream-json'
                argv = argv + ['--input-format', 'stream-json', '--verbose']
                stdin = json.dumps({'type': 'user', 'message': {'role': 'user', 'content': [
                    {'type': 'text', 'text': stdin},
                    {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/png', 'data': images[0]}}]}}) + '\n'
        env = safe_env()
        env.update(HOME=str(root / 'home'), TMPDIR=str(root / 'temp'),
                   XDG_CONFIG_HOME=str(root / 'home/.config'), XDG_CACHE_HOME=str(root / 'home/.cache'))
        if name in {'codex', 'claude'}:
            env['CODEX_HOME' if name == 'codex' else 'CLAUDE_CONFIG_DIR'] = str(Path.home() / ('.codex' if name == 'codex' else CLAUDE_PROFILE))
        output_tokens = packet['max_output']
        if type(output_tokens) is not int or not 1 <= output_tokens <= 128000:
            raise ValueError('Requested output bound must be 1..128000')
        if name == 'claude':
            env['CLAUDE_CODE_MAX_OUTPUT_TOKENS'] = str(output_tokens)
            if packet.get('thinking') == 'off':
                # Exploratory Haiku probe: Claude Code without thinking (allowed at effort high or below).
                env['MAX_THINKING_TOKENS'] = '0'
                env['CLAUDE_CODE_DISABLE_THINKING'] = '1'
                position = argv.index('--settings') + 1
                argv = list(argv)
                argv[position] = json.dumps({**json.loads(argv[position]), 'alwaysThinkingEnabled': False})
        args = ['systemd-run', '--user', '--quiet', '--wait', '--pipe', '--collect', '--unit=' + unit,
                '--working-directory=' + str(root / 'work'), '-p', f'RuntimeMaxSec={timeout}',
                '-p', 'KillMode=control-group', '-p', 'MemoryMax=2147483648', '-p', 'CPUQuota=200%',
                '-p', 'TasksMax=64', '/usr/bin/env', '-i'] + [k + '=' + v for k, v in env.items()] + argv
        process = None
        try:
            with (root / 'out').open('wb') as out, (root / 'err').open('wb') as err:
                process = subprocess.Popen(args, env=safe_env(), stdin=subprocess.PIPE, stdout=out, stderr=err)
                process.stdin.write(stdin.encode())
                process.stdin.close()
                deadline = time.monotonic() + timeout + 5
                while process.poll() is None:
                    if time.monotonic() > deadline or sum((root / p).stat().st_size for p in ['out', 'err']) > 6_000_000:
                        raise TimeoutError('Guest client deadline/output bound; no retry')
                    time.sleep(.1)
            print(json.dumps({'exit_code': process.returncode, 'stdout': (root / 'out').read_text(errors='replace'),
                              'stderr': (root / 'err').read_text(errors='replace')[-3000:], 'unit': unit,
                              'fresh_home': True, 'fresh_cwd': True, 'credentials_copied': False}))
        finally:
            subprocess.run(['systemctl', '--user', 'stop', unit], env=safe_env(), capture_output=True, timeout=10)
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=5)


# The controller appends its existing metadata-only codex_account function.
