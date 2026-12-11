"""Synthetic guest auth-profile probes; never opens real credentials or invokes models."""
import argparse
import ast
import json
from pathlib import Path

from ai4swe import vm
from ai4swe.schema import write_json


def run(output):
    state = vm.active(vm.home())
    if not state or not state.get('running') or state['mode'] != 'login':
        raise RuntimeError('Open the account VM first; no host fallback')
    source = (Path(__file__).resolve().parents[1] / 'src/ai4swe/assets/vm-study-client.py').read_text()
    function = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'link_google_auth')
    code = 'from pathlib import Path\nimport os,json,tempfile\nfrom unittest.mock import patch\n'
    code += ast.get_source_segment(source, function) + '\n'
    code += '''
checks={}
with tempfile.TemporaryDirectory(prefix='ai4swe-synthetic-auth-probes-') as temporary:
 root=Path(temporary); native=root/'native'; store=native/'.gemini/antigravity-cli'
 store.mkdir(parents=True)
 token=store/'antigravity-oauth-token'; token.write_text('SYNTHETIC TOKEN, NOT A CREDENTIAL')
 (store/'installation_id').write_text('SYNTHETIC ID')
 (store/'history.jsonl').write_text('SYNTHETIC PREVIOUS ATTEMPT')
 (store/'brain').mkdir()
 (store/'settings.json').write_text('SYNTHETIC OLD SETTINGS')
 with patch.object(Path,'home',return_value=native):
  home=root/'fresh'; link_google_auth(home); target=home/'.gemini/antigravity-cli'
  checks['only-two-native-auth-paths']=set(p.name for p in target.iterdir())=={'antigravity-oauth-token','installation_id'}
  checks['native-auth-used-in-place']=all((target/name).is_symlink() and (target/name).samefile(store/name) for name in ['antigravity-oauth-token','installation_id'])
  checks['history-brain-and-settings-excluded']=all(not (target/name).exists() for name in ['history.jsonl','brain','settings.json'])
  def rejected(name):
   try:link_google_auth(root/name);return False
   except ValueError:return True
  token.unlink(); checks['missing-auth-rejected']=rejected('missing')
  outside=root/'synthetic-outside';outside.write_text('SYNTHETIC')
  token.symlink_to(outside);checks['symlink-source-rejected']=rejected('symlink');token.unlink()
  token.write_text('SYNTHETIC'); alias=root/'synthetic-alias';os.link(token,alias)
  checks['hardlink-source-rejected']=rejected('hardlink');alias.unlink()
  token.write_bytes(b'x'*1_000_001);checks['oversized-source-rejected']=rejected('oversize')
print(json.dumps({'kind':'synthetic-guest-client-isolation','model_calls':0,'real_credentials_read':False,'passed':all(checks.values()),'checks':checks}))
'''
    result = vm.ssh(vm.home(), 'sudo -u research /usr/bin/python3 -', data=code, timeout=20)
    if result['exit_code']:
        raise RuntimeError('Synthetic guest probe failed: ' + result['stderr'][-500:])
    value = json.loads(result['stdout'])
    write_json(Path(output), value)
    return value


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    result = run(parser.parse_args().output)
    print(json.dumps(result, indent=2))
    raise SystemExit(int(not result['passed']))
