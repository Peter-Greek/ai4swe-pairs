# Portable AI4SWE VM

The VM uses portable QEMU on this Windows 10 Home PC. Initial preparation used
TCG software emulation without changing Windows features. On November 17 the
user authorized enabling Windows Hypervisor Platform. After the user's restart,
the native API and accelerated guest boot were verified on November 17.
VM launches themselves never install features/drivers or change firewall rules.
Native programs are extracted under
`%LOCALAPPDATA%\AI4SWE\vm`, outside OneDrive. The project `.venv` adds the
`vm` optional dependencies. Models never start automatically.

The initial guest is Ubuntu 24.04 with Xfce, Chromium, Python/Playwright,
`scrot`, `xdotool`, Node and the Codex, Claude and Google Antigravity CLIs.
The desktop account is `research`, a standard user without sudo. The separate
SSH provisioning account uses a newly generated guest-only key; no personal
host credentials or SSH keys are copied. Autologin opens the guest desktop.
Initial preparation ended with the VM shut down. It does not start with Windows
or on a schedule. The visible desktop, native client versions, guest screenshot,
synthetic browser interaction and clean offline reset were verified. Account
sign-in is manual; exact model availability needs separate verification.

## Open and operate

The account workstation's Xfce startup setting and the private benchmark Xvfb
display now use **1920×1080**. The current workstation was changed live using
guest `xrandr`; no host display setting or PC restart was needed. Each action
VM records its actual geometry in its run metadata and observations.

Run from the project directory:

```powershell
# Explicitly open the separate agent sign-in workstation window:
.venv\Scripts\python.exe -m ai4swe vm start --mode login --visible --minutes 120

.venv\Scripts\python.exe -m ai4swe vm status
.venv\Scripts\python.exe -m ai4swe vm doctor
.venv\Scripts\python.exe -m ai4swe vm input-status
.venv\Scripts\python.exe -m ai4swe vm screenshot
.venv\Scripts\python.exe -m ai4swe vm stop

# Fresh disposable, offline clone; no guest network adapter:
.venv\Scripts\python.exe -m ai4swe vm start --mode offline --visible --minutes 60
```

[open-vm.ps1](../scripts/open-vm.ps1) opens the login workstation by default;
use `-Mode offline` for a disposable clone or `-Headless` for no window.
Login mode checks the native WHP capability. When ready it chooses `whpx` and
`power`; otherwise it uses the working TCG `interactive` profile. It never
switches a running VM. Provision/offline default to explicit TCG and `baseline`.

| Profile | Virtual CPUs | Guest RAM | Windows Job CPU ceiling | Job commit ceiling |
| --- | ---: | ---: | ---: | ---: |
| baseline | 2 | 4 GiB | 10% | 6 GiB |
| interactive | 4 | 4 GiB | 20% | 6 GiB |
| power, requires WHPX | 16 | 8 GiB | 50% | 11 GiB |

The two TCG profiles use 128/512 MiB translation caches respectively. Select
CLI `--profile baseline|interactive|power --accelerator tcg|whpx|auto`, or launcher
`-PerformanceProfile` and `-Accelerator`. Explicit WHPX/power requests fail when
hardware acceleration is unavailable; there is no silent fallback for them.
All profiles keep the same isolation controls. Freeze explicit accelerator and
profile choices for benchmark cohorts; never mix resource configurations in
paired comparisons. Automatic selection is for the manual login workstation.
[stop-vm.ps1](../scripts/stop-vm.ps1) requests shutdown of only the owned VM.
Closing/stopping the guest does not restart Windows. Guest shutdown gets a
45-second grace period; the owned Windows Job is the hard cleanup boundary.
After an unclean shutdown, preserve logs and investigate rather than claiming
the image is clean or silently retrying a possibly delivered model request.
After a Windows restart, an old running record is recognized as a previous
host boot. It cannot block opening the VM or cause an unrelated reused PID to
be killed. The previous guest shutdown remains marked unverified.

The VM has an emulated absolute-coordinate tablet. Before guest execution the
supervisor selects it and checks that QEMU reports `current: true` and
`absolute: true`; a missing/inactive tablet fails startup. GTK hover grabbing
and host clipboard sharing are explicitly off. This avoids relying on the
relative PS/2 mouse's host-pointer capture/warping path. If input is ever grabbed,
press **left Ctrl + left Alt + G** to release it, or use the host stop command.
`input-status` is read-only and exposes no arbitrary monitor commands. See the
[November 17 pointer fix](../experiments/vm-pointer-fix-20261117/review.md).

The `login` workstation persists its own changes in `agent-workstation.qcow2`.
`offline` creates a new disposable overlay from the sealed clean baseline each
time. The two never share writable disks. Signing in to the workstation does
not add account data to that baseline or to later offline clones. Never seal
the account workstation as the public/clean benchmark image.

Inside the VM, open **Agent terminal**. Native sign-in can be completed there:

```text
codex login
claude auth login
agy
```

For Claude, **Claude sign-in** on the desktop runs `ai4swe-claude-login`, which
selects `claude auth login --claudeai` explicitly. Its browser and callback stay
inside the VM; enter account credentials/consent there. A code, if requested,
belongs only in that guest terminal. Afterwards the terminal provides a shell
for your own commands; it does not automatically start a model session.
The helper clears API-key/alternate-provider overrides and keeps memory disabled.
The guest's HTTPS default browser is configured through `xdg-utils`.
WHPX uses `-cpu host`, providing SSE4.2 required by Claude's native runtime.
See [accelerated guest and Claude readiness checks](../experiments/vm-claude-login-20261117/review.md).

Complete provider sign-in/terms manually using subscriptions. Do not add API
keys, paid credit overflow or copy host authentication files. Native account
availability, quota and the exact selected model still need verification.
The login proxy allows provider/authentication destinations, not general web
browsing; additional required hosts must be reviewed, not bypassed with NAT.
On its first launch, the guest browser may ask you to create a keyring. Choose
a nonempty password for that guest keyring; autologin may require unlocking it
again on a later boot. The sign-in browser uses its normal keyring integration.
The synthetic Playwright smoke used a separate temporary profile without accounts.

To capture from inside the guest:

```text
ai4swe-screen
```

It writes a PNG under `~/task/artifacts/` and prints its guest path. Native
agents can use that file as their screenshot input when their image tools are
verified. `ai4swe-browser` opens the guest browser; its local practice page is
`http://127.0.0.1:8765`. These actions never read or control the real desktop.

## Safety and resource controls

- No host shares, raw disks, clipboard/drag-and-drop, USB passthrough,
  camera/microphone/audio devices, GPU passthrough or 3D acceleration.
- CPU/RAM limits are profile-bound as above, with kill-on-close. Launch requires
  the entire Job commit allowance plus eight GiB host reserve: 14 GiB available
  RAM for baseline/interactive or 19 GiB for power, and 20 GiB free disk; operation
  stops below eight GiB available RAM or 20 GiB free disk.
- Explicit session duration, 1–240 minutes. Logs/screenshots are bounded;
  disposable disk growth is bounded separately. No startup task or scheduled
  model/VM run is registered.
- QMP control is on anonymous stdin/stdout pipes, with no QMP TCP listener.
  Host commands use private per-session authenticated JSON files, fresh nonces,
  timestamp and replay checks; no pickle or model-selected host filenames.
- Offline mode has no NIC, SSH mapping or vendor proxy. Provision/login mode
  uses QEMU `restrict=on`, a loopback-only SSH mapping and one authenticated
  framed channel to a vendor proxy. Private/reserved/multicast destinations,
  unexpected ports and lookalike domains are denied. Validated DNS addresses
  are used directly to avoid resolving again at connection time.
- The local TCP tunnel disables Nagle buffering on both ends and its proxy
  connections. Login mode additionally permits the exact `www.google.com` and
  `accounts.youtube.com` hostnames needed by observed Google page/authentication
  traffic. General Google subdomains/YouTube browsing remain outside the list.
- Proxy logs contain destination host and outcome only, without URL paths,
  query parameters, headers, payloads or OAuth codes. No certificate verification
  is disabled. Chromium's namespace/seccomp sandbox stays enabled; a guest-only
  AppArmor rule permits user namespaces for the root-owned browser binary.
- Memory controls are configured in the guest clients. A fresh VM reset removes
  task files/browser state across disposable attempts. Live model memory/image
  probes remain a separate admission requirement after native sign-in.

TCG software emulation remains slower than native acceleration. Record its
overhead separately and keep the same machine/image/runtime across matched trials.
Hypervisor/runtime vulnerabilities remain a residual risk; no zero-risk claim
is made. Host security-update/ESU status still requires review before broad
unattended use.
Windows Hypervisor Platform was enabled with `-NoRestart`; the user later
restarted Windows. Native WHPX boot, sixteen CPUs/eight GiB RAM, the standard
guest account, browser interaction/image capture, pointer and restricted network
were verified. Claude, Codex and Antigravity version checks passed. The guest
CPU uses the host model so modern client runtimes receive SSE4.2. The small
synthetic compute probe was about 11× faster than the four-CPU TCG run; this is
not a model benchmark. Nothing automatically starts on Windows logon.
See [acceleration setup and evidence](../experiments/vm-acceleration-20261117/review.md).
See [before/after measurements](../experiments/vm-performance-20261117/review.md).
The public, account-free calibration command is
`.venv\Scripts\python.exe scripts/measure-vm.py --output <report.json>`.
It measures synthetic compute and tiny HTTPS-request latency, not model quality
or download bandwidth. Never infer model speed from those microbenchmarks.
Guest automatic apt timers are disabled after patching to keep trial images
stable. Maintain a new trusted image before later cohorts; never enable general
network access or patch a scored disposable attempt in place.

## Rebuild and provenance

`ai4swe vm prepare` stages pinned public artifacts, verifies their digests,
extracts rather than executes the QEMU/7-Zip installers, generates a private
NoCloud ISO and creates the provisioning overlay. It does not boot a VM or
invoke a model. `start --mode provision` is for trusted image construction
before sealing and is blocked once a baseline exists. Package installation and
security updates occur only inside the guest. Guest reboots used for testing
do not reboot the host.

Runtime binaries/firmware and the flat baseline have integrity hashes checked
before launch. A clean provisioning shutdown and verified clean readiness are
required for `seal`. Existing baselines and incomplete outputs are preserved.
Frozen harness source includes the guest shell recipe as well as Python.
The VM additions invalidate the source binding of the previously prepared,
unarmed reasoning plans. Those historical plans are preserved; prepare new
plans from the final source before any execution.

See [implementation evidence](../experiments/vm-implementation-20261116/review.md)
for actual versions, screenshots, safety probes and test totals. Private runtime
directories contain control keys, guest OS credentials and future sign-in
state; never copy those directories wholesale into Git, context or reports.

## Benchmark status

The current [unified suite](unified-vm-suite.md) adds disposable `ui`-slot action
VMs with control-only SSH and no outbound proxy, fixed browser/desktop actions,
native image delivery, independent host grading and a common CLI/result protocol.
Hydrogen low now passes coding/browser, and Terra/Haiku low pass all three domains
at 1920×1080: eight supported workflows passed. Google uses an auth-only fresh
profile with seven new isolation probes. See [the afternoon comparison](../experiments/three-provider-vm-20261117/review.md).
The earlier unified pilot also passed twelve scripted VM tasks and twenty
safety/reset probes; see [its verification](../experiments/unified-vm-suite-20261117/review.md).
The account VM is separate and never captured for benchmark observations. Google
visual input and a fully eligible six-model matrix remain blocked pending a
verified transport/account configuration. The following paragraph records the
earlier coding-only milestone.

The November 17 [subscription coding diagnostic](../experiments/vm-budgeted-reasoning-20261117/review.md)
verified Claude and Codex sign-in, exact requested model routes, native token
accounting and fresh-session memory probes. A fixed JSON bridge now runs their
tool-disabled CLIs inside this VM under per-call cgroup limits; candidate source
is graded only in the existing WASI runtime. Five harder workflows passed 218
final cases. The token budget stopped the remaining pair before delivery. All
permits are revoked and the VM shut down cleanly, preserving the account disk.
This is a text coding cohort; it does not validate screenshot/image-input agents.
Fresh Google metadata worked but did not resolve the reported eligibility EOF,
and its VM catalog lacked the selected Gemini 4 models. No substitute was used.

This supplies the VM and the unified guest benchmark adapters. The standalone
manager does not meter manual agent sessions; the unified runner meters its
own managed calls. Existing host UI paths stay blocked. A six-model UI study
still needs every selected account/model/modality to pass its admission probes
and the explicit deadline/shared-budget permit. Google visual transport remains
unavailable and Codex reserve limits are enforced. Manual workstation exploration
is not a scored trial or evidence that these gates pass.

The current clean image is Linux. Windows-specific application fixtures require
a separate Windows guest cohort. Keep results separated by OS and modality.

Primary sources: [QEMU Windows download guidance](https://www.qemu.org/download/#windows),
[Windows binaries and published checksums](https://qemu.weilnetz.de/w64/),
[QEMU network and control options](https://www.qemu.org/docs/master/system/invocation.html),
[Ubuntu NoCloud](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html),
[Ubuntu application-specific user namespace policy](https://ubuntu.com/blog/ubuntu-23-10-restricted-unprivileged-user-namespaces).
