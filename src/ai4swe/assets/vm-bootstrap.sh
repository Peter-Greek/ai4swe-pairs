#!/bin/bash
# Trusted guest provisioning only. No model request or account sign-in.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export http_proxy=http://127.0.0.1:3128
export https_proxy=$http_proxy HTTP_PROXY=$http_proxy HTTPS_PROXY=$http_proxy
export no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1
mkdir -p /var/lib/ai4swe /opt/ai4swe /opt/ai4swe/fixtures /etc/lightdm/lightdm.conf.d
stage() { printf '{"stage":"%s","ready":false}\n' "$1" > /var/lib/ai4swe/setup-status.json; }
trap 'printf "{\"stage\":\"failed\",\"ready\":false,\"line\":%s}\n" "$LINENO" > /var/lib/ai4swe/setup-status.json' ERR
stage apt
printf 'Acquire::http::Proxy "http://127.0.0.1:3128";\nAcquire::https::Proxy "http://127.0.0.1:3128";\n' > /etc/apt/apt.conf.d/90ai4swe-proxy
apt-get update -q
apt-get upgrade -y --with-new-pkgs
apt-get install -y --no-install-recommends xfce4 xfce4-terminal lightdm xserver-xorg dbus-x11 \
  x11-utils x11-xserver-utils xdotool scrot python3-venv python3-pip qemu-guest-agent \
  curl ca-certificates fonts-dejavu-core fonts-liberation locales xz-utils gnome-keyring libsecret-1-0 dbus-user-session libatomic1 gvfs xdg-utils
locale-gen en_US.UTF-8
stage desktop
cat > /etc/lightdm/lightdm.conf.d/50-ai4swe.conf <<'EOF'
[Seat:*]
autologin-user=research
autologin-user-timeout=0
user-session=xfce
autologin-session=xfce
EOF
cat > /etc/profile.d/ai4swe.sh <<'EOF'
export http_proxy=http://127.0.0.1:3128
export https_proxy=$http_proxy HTTP_PROXY=$http_proxy HTTPS_PROXY=$http_proxy
export no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1
export DISPLAY=:0
export CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
export NODE_USE_ENV_PROXY=1
export BROWSER=/usr/local/bin/ai4swe-browser
EOF
printf '\nhttp_proxy=http://127.0.0.1:3128\nhttps_proxy=http://127.0.0.1:3128\nHTTPS_PROXY=http://127.0.0.1:3128\nHTTP_PROXY=http://127.0.0.1:3128\nno_proxy=localhost,127.0.0.1,::1\nCLAUDE_CODE_DISABLE_AUTO_MEMORY=1\n' >> /etc/environment
printf 'BROWSER=/usr/local/bin/ai4swe-browser\n' >> /etc/environment
printf 'NODE_USE_ENV_PROXY=1\nNO_PROXY=localhost,127.0.0.1,::1\nCLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1\n' >> /etc/environment
install -d -o research -g research /home/research/Desktop /home/research/bin /home/research/task/artifacts \
  /home/research/.config/autostart /home/research/.config/xfce4/xfconf/xfce-perchannel-xml
cat > /home/research/.config/autostart/ai4swe-display.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=AI4SWE display setup
Exec=sh -c "xset s off; xset -dpms; xrandr --output Virtual-1 --mode 1920x1080 || true; gio set /home/research/Desktop/Browser.desktop metadata::trusted true; gio set /home/research/Desktop/Agent-Terminal.desktop metadata::trusted true; gio set /home/research/Desktop/Claude-Sign-In.desktop metadata::trusted true"
EOF
cat > /home/research/.config/xfce4/xfconf/xfce-perchannel-xml/xfwm4.xml <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<channel name="xfwm4" version="1.0"><property name="general" type="empty"><property name="use_compositing" type="bool" value="false"/></property></channel>
EOF
stage browser
python3 -m venv /opt/ai4swe/browser
/opt/ai4swe/browser/bin/pip install --disable-pip-version-check playwright==1.65.2
PLAYWRIGHT_BROWSERS_PATH=/opt/ai4swe/browsers /opt/ai4swe/browser/bin/playwright install --with-deps chromium
chmod -R a+rX /opt/ai4swe/browser /opt/ai4swe/browsers
cat > /etc/apparmor.d/ai4swe-chromium <<'EOF'
abi <abi/4.0>,
include <tunables/global>
profile ai4swe-chromium /opt/ai4swe/browsers/chromium-*/chrome-linux*/chrome flags=(unconfined) {
  userns,
}
EOF
apparmor_parser -r /etc/apparmor.d/ai4swe-chromium
cat > /usr/local/bin/ai4swe-browser <<'EOF'
#!/bin/bash
set -eu
binary=$(find /opt/ai4swe/browsers -type f -path '*/chrome-linux*/chrome' -print -quit)
test -n "$binary"
exec "$binary" --proxy-server=http://127.0.0.1:3128 --proxy-bypass-list='localhost;127.0.0.1' --disable-quic --no-first-run --no-default-browser-check --user-data-dir="$HOME/.config/ai4swe-browser" "$@"
EOF
chmod 755 /usr/local/bin/ai4swe-browser
ln -sf /usr/local/bin/ai4swe-browser /usr/local/bin/x-www-browser
cat > /usr/share/applications/ai4swe-browser.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=AI4SWE Browser
Exec=/usr/local/bin/ai4swe-browser %U
Icon=web-browser
Terminal=false
Categories=Network;WebBrowser;
MimeType=text/html;x-scheme-handler/http;x-scheme-handler/https;
EOF
cat > /home/research/.config/mimeapps.list <<'EOF'
[Default Applications]
x-scheme-handler/http=ai4swe-browser.desktop
x-scheme-handler/https=ai4swe-browser.desktop
text/html=ai4swe-browser.desktop
EOF
cat > /home/research/Desktop/Browser.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=AI4SWE Browser
Exec=/usr/local/bin/ai4swe-browser http://127.0.0.1:8765
Icon=web-browser
Terminal=false
EOF
cat > /usr/local/bin/ai4swe-screen <<'EOF'
#!/bin/bash
set -eu
export DISPLAY=:0
export XAUTHORITY="$HOME/.Xauthority"
mkdir -p "$HOME/task/artifacts"
target="$HOME/task/artifacts/screen-$(date -u +%Y%m%dT%H%M%S)-$$.png"
scrot "$target"
printf '%s\n' "$target"
EOF
chmod 755 /usr/local/bin/ai4swe-screen
cat > /opt/ai4swe/fixtures/index.html <<'EOF'
<!doctype html><html lang="en"><meta charset="utf-8"><title>AI4SWE isolated desktop</title>
<style>body{font:20px system-ui;background:#10251f;color:#e5f5ed;max-width:850px;margin:70px auto}h1{font-size:42px;color:#8ff0bc}article{padding:24px;background:#183a2c;border-radius:18px}button{font:inherit;padding:12px;background:#8ff0bc;border:0;border-radius:8px}small{color:#b8d8c6}</style>
<h1>AI4SWE guest desktop is ready</h1><article><p>This page and browser run inside the VM.</p>
<p>No host folders, shared clipboard, USB devices or personal accounts are attached.</p>
<button onclick="document.getElementById('result').textContent='Guest interaction works.'">Test guest interaction</button>
<p id="result">Waiting for an interaction.</p></article><p>Screenshot command: <code>ai4swe-screen</code></p>
<small>Setup/login networking uses a restricted vendor proxy. Offline trials have no network adapter.</small></html>
EOF
cat > /etc/systemd/system/ai4swe-fixture.service <<'EOF'
[Unit]
Description=AI4SWE guest-only fixture site
After=network.target
[Service]
User=research
ExecStart=/usr/bin/python3 -m http.server 8765 --bind 127.0.0.1 --directory /opt/ai4swe/fixtures
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
[Install]
WantedBy=multi-user.target
EOF
systemctl enable --now ai4swe-fixture
stage agents
# Pinned Node release is populated by the host from the official Node catalog.
NODE_VERSION=__NODE_VERSION__
curl -fL --retry 2 "https://nodejs.org/dist/${NODE_VERSION}/node-${NODE_VERSION}-linux-x64.tar.xz" -o /opt/ai4swe/node.tar.xz
printf '__NODE_SHA256__  /opt/ai4swe/node.tar.xz\n' | sha256sum -c -
tar -xJf /opt/ai4swe/node.tar.xz -C /opt/ai4swe
ln -sf "/opt/ai4swe/node-${NODE_VERSION}-linux-x64/bin/node" /usr/local/bin/node
ln -sf "/opt/ai4swe/node-${NODE_VERSION}-linux-x64/bin/npm" /usr/local/bin/npm
ln -sf "/opt/ai4swe/node-${NODE_VERSION}-linux-x64/bin/npx" /usr/local/bin/npx
rm /opt/ai4swe/node.tar.xz
npm install -g --prefix /usr/local @openai/codex@0.169.0 @anthropic-ai/claude-code@2.1.326
mkdir -p /opt/ai4swe/agy
curl -fL --retry 2 '__AGY_URL__' -o /opt/ai4swe/agy/agy.tar.gz
printf '__AGY_SHA512__  /opt/ai4swe/agy/agy.tar.gz\n' | sha512sum -c -
python3 - <<'PY'
import tarfile
with tarfile.open('/opt/ai4swe/agy/agy.tar.gz') as archive:
    archive.extractall('/opt/ai4swe/agy',filter='data')
PY
chmod 755 /opt/ai4swe/agy/antigravity
ln -sf /opt/ai4swe/agy/antigravity /usr/local/bin/agy
rm /opt/ai4swe/agy/agy.tar.gz
install -d -o research -g research /home/research/.codex /home/research/.claude
install -d -o research -g research /home/research/.gemini/antigravity-cli
printf '{"useG1Credits":false,"allowNonWorkspaceAccess":false,"enableTelemetry":false,"historySize":0}\n' > /home/research/.gemini/antigravity-cli/settings.json
cat > /home/research/.codex/config.toml <<'EOF'
model = "gpt-6.1-terra"
model_reasoning_effort = "low"
approval_policy = "on-request"
sandbox_mode = "workspace-write"
[features]
memories = false
external_agent_memory_import = false
[memories]
generate_memories = false
use_memories = false
[history]
persistence = "none"
EOF
printf '{"autoMemoryEnabled":false}\n' > /home/research/.claude/settings.json
cat > /home/research/Desktop/Claude-Sign-In.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Claude sign-in
Exec=xfce4-terminal --hold --working-directory=/home/research/task --command=/usr/local/bin/ai4swe-claude-login
Icon=utilities-terminal
Terminal=false
EOF
cat > /home/research/Desktop/Agent-Terminal.desktop <<'EOF'
[Desktop Entry]
Type=Application
Name=Agent terminal
Exec=xfce4-terminal --working-directory=/home/research/task
Icon=utilities-terminal
Terminal=false
EOF
cat > /home/research/Desktop/START-HERE.txt <<'EOF'
AI4SWE isolated guest

This is a standard guest account. Your real PC's folders and clipboard are not shared.

Installed: Chromium, Python/Playwright, scrot, xdotool, Node, Codex, Claude and Google Antigravity CLIs.

Open Agent terminal to sign in later using the native subscription login flows.
No account credentials have been copied from the host. No model requests run at startup.
Do not enter API keys or enable paid extra usage. Sign-in is a manual step.

ai4swe-screen captures only this VM desktop into ~/task/artifacts.
ai4swe-browser opens the guest browser; the local fixture is http://127.0.0.1:8765.

Keep account login state in the separate login workstation clone.
Never seal a disposable benchmark baseline after signing into personal accounts.
Host control commands are documented in the project's docs/vm-setup.md.
EOF
chmod +x /home/research/Desktop/*.desktop
chown -R research:research /home/research
cat > /usr/local/bin/ai4swe-readiness <<'EOF'
#!/usr/bin/python3
import json,os,subprocess
def version(argv):
 try:return subprocess.run(argv,capture_output=True,text=True,timeout=90).stdout.strip()[:200]
 except Exception:return None
print(json.dumps({'user':'research','uid':os.getuid(),'hostname':os.uname().nodename,
 'codex':version(['codex','--version']),'claude':version(['claude','--version']),'agy':version(['agy','--version']),
 'node':version(['node','--version']),'screenshot_command':os.path.isfile('/usr/local/bin/ai4swe-screen'),
 'fixture':os.path.isfile('/opt/ai4swe/fixtures/index.html'),
 'host_shares':[line.split()[2] for line in open('/proc/mounts') if line.split()[2] in ('9p','virtiofs','cifs','vboxsf')]}))
EOF
chmod 755 /usr/local/bin/ai4swe-readiness
systemctl enable qemu-guest-agent || true
systemctl set-default graphical.target
systemctl enable --now lightdm
systemctl enable ai4swe-boot-check
systemctl disable --now apt-daily.timer apt-daily-upgrade.timer
touch /etc/cloud/cloud-init.disabled
printf '{"stage":"ready","ready":true,"model_requests":0}\n' > /var/lib/ai4swe/setup-status.json
