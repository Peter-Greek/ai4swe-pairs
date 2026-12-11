"""Guest-side setup (run as root inside the account VM): a second Claude Code profile `claude2`.

Mirrors the host's BlaineDeck `claude2` wrapper: CLAUDE_CONFIG_DIR=~/.claude2. It reads and copies no
credentials. Sign-in stays a manual step by the user inside the VM. The default `claude` profile
(~/.claude) and the AI4SWE study bridge are untouched.
"""
import os
import pwd
import subprocess
from pathlib import Path

user = pwd.getpwnam('research')
wrapper = '''#!/bin/sh
# Second Claude Code account in this VM (CSCI 680 team plan), like claude2 on the host PC.
# Uses its own config folder; the default `claude` sign-in and the AI4SWE study bridge are untouched.
CLAUDE_CONFIG_DIR="$HOME/.claude2"
export CLAUDE_CONFIG_DIR
exec /usr/local/bin/claude "$@"
'''
login = Path('/usr/local/bin/ai4swe-claude-login').read_text()
login = login.replace('claude auth login --claudeai', 'claude2 auth login --claudeai')
login = login.replace("printf 'Claude subscription sign-in inside the AI4SWE VM.\\n'",
                      "printf 'Claude account 2 (team plan) sign-in inside the AI4SWE VM.\\n"
                      "This uses ~/.claude2; the default claude sign-in is unchanged.\\n'")
login = login.replace('Run ai4swe-claude-login to try again', 'Run ai4swe-claude2-login to try again')
login = login.replace('Run claude when you want to start a session', 'Run claude2 when you want to start a team-plan session')
assert 'claude2 auth login --claudeai' in login and 'account 2' in login

Path('/usr/local/bin/claude2').write_text(wrapper)
os.chmod('/usr/local/bin/claude2', 0o755)
Path('/usr/local/bin/ai4swe-claude2-login').write_text(login)
os.chmod('/usr/local/bin/ai4swe-claude2-login', 0o755)

home = Path('/home/research')
profile = home / '.claude2'
profile.mkdir(mode=0o700, exist_ok=True)
(profile / 'settings.json').write_text('{"autoMemoryEnabled":false}\n')
shortcut = home / 'Desktop/Claude2-Team-Sign-In.desktop'
shortcut.write_text('[Desktop Entry]\nType=Application\nName=Claude 2 sign-in (team plan)\n'
                    'Exec=xfce4-terminal --hold --working-directory=/home/research/task '
                    '--command=/usr/local/bin/ai4swe-claude2-login\nIcon=utilities-terminal\nTerminal=false\n')
os.chmod(shortcut, 0o755)
for path in (profile, profile / 'settings.json', shortcut):
    os.chown(path, user.pw_uid, user.pw_gid)
trusted = subprocess.run(['sudo', '-u', 'research', 'env', 'DISPLAY=:0',
                          'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus',
                          'gio', 'set', str(shortcut), 'metadata::trusted', 'true'],
                         capture_output=True, text=True, timeout=15)
print('shortcut trusted:', trusted.returncode == 0, trusted.stderr[-200:])
check = subprocess.run(['sudo', '-u', 'research', 'bash', '-lc',
                        'claude2 --version; ls -la ~/.claude2; ls ~/Desktop'],
                       capture_output=True, text=True, timeout=30)
print(check.stdout, check.stderr[-300:])
