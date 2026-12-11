"""Which Claude Code switches actually turn Haiku 5.5's thinking off? Three tiny host calls (claude4 account).

Same flags as the study's guest calls (no tools, no session, no setting sources), one short arithmetic prompt,
effort low. Variants: baseline; MAX_THINKING_TOKENS=0; MAX_THINKING_TOKENS=0 + CLAUDE_CODE_DISABLE_THINKING=1.
Prints thinking blocks, the CLI's thinking estimate and output tokens per variant. Host CLI version may differ
from the VM's (2.1.326); this only checks the switch logic. Writes thinking-switch-check.json beside itself.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROMPT = ('What is the sum of all positive divisors of 7560, and how many of those divisors are odd? '
          'Reply as two numbers separated by a comma.')
VARIANTS = {'baseline': {}, 'max_thinking_0': {'MAX_THINKING_TOKENS': '0'},
            'max_thinking_0_plus_disable': {'MAX_THINKING_TOKENS': '0', 'CLAUDE_CODE_DISABLE_THINKING': '1'}}


def run(extra):
    argv = ['claude4', '-p', PROMPT, '--model', 'claude-haiku-5-5', '--effort', 'low', '--tools', '',
            '--no-session-persistence', '--setting-sources', '', '--settings',
            json.dumps({'autoMemoryEnabled': False, **({'alwaysThinkingEnabled': False} if extra else {})}),
            '--output-format', 'stream-json', '--verbose', '--max-turns', '1']
    env = {k: v for k, v in os.environ.items() if k not in ('MAX_THINKING_TOKENS', 'CLAUDE_CODE_DISABLE_THINKING')}
    env.update(extra)
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(subprocess.list2cmdline(argv), capture_output=True, text=True, timeout=180, shell=True,
                              env=env, cwd=cwd)
    out = {'exit_code': proc.returncode, 'thinking_blocks': 0, 'thinking_estimate': 0, 'output_tokens': None,
           'answer': None, 'version': None}
    for line in proc.stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('subtype') == 'init':
            out['version'] = event.get('claude_code_version')
        elif event.get('type') == 'assistant':
            out['thinking_blocks'] += sum(c.get('type') == 'thinking' for c in event['message'].get('content', []))
        elif event.get('subtype') == 'thinking_tokens':
            out['thinking_estimate'] = max(out['thinking_estimate'], event.get('estimated_tokens') or 0)
        elif event.get('type') == 'result':
            out['output_tokens'] = (event.get('usage') or {}).get('output_tokens')
            out['answer'] = str(event.get('result'))[:40]
    if proc.returncode:
        out['stderr'] = proc.stderr[-300:]
    return out


def main():
    results = {name: run(extra) for name, extra in VARIANTS.items()}
    for name, value in results.items():
        print(name, json.dumps(value))
    (Path(__file__).parent / 'thinking-switch-check.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
