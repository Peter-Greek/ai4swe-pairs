# Browser and computer-use isolation plan

Status: the VM foundation and unified pilot adapters are implemented. At 1920×1080,
Hydrogen/Terra/Haiku low passed eight supported workflows; twenty earlier VM
isolation/reset probes and seven new auth-profile probes passed. See the
[current unified suite](unified-vm-suite.md) and
[three-provider results](../experiments/three-provider-vm-20261117/review.md).
The remaining document preserves the earlier design and admission rationale.
Google visual input, broader application coverage and the full model matrix
remain separate gates. The user's
follow-up authorized preparing a VM without restarting or making major changes
to the PC. The [portable VM guide](vm-setup.md) documents QEMU TCG, the Linux
desktop, native agent clients, screenshot command and restricted networking.
See [implementation evidence](../experiments/vm-implementation-20261116/review.md)
for observed results. Real host browser/desktop entry points remain blocked.
At the earlier design-review stage, the reasoning suite covered only coding; guest trial actions, visual-input
delivery, native usage accounting and independent UI grading were not yet admitted.

Three existing host-UI/domain-rejection tests passed again during this review.
They validate the current blocks, not the proposed VM controls. Read-only
[machine inventory](../experiments/ui-isolation-planning-20261116/inventory.json)
and [documentation/source verification](../experiments/ui-isolation-planning-20261116/documentation-verification.json)
are historical evidence of the earlier design review. The subsequent VM
implementation changes the source binding; preserve the old coding plans and
prepare new ones before any later execution.

## The boundary

Run the browser, desktop, test applications and synthetic data inside a
disposable VM. The controller remains outside and validates every action.
Screenshots and input target the VM's virtual display without moving the
host mouse, stealing focus or reading the user's real desktop.

```mermaid
flowchart LR
    M[Subscription clients<br/>restricted native tools] -->|JSON action| C[Trusted controller<br/>roles, limits, deadline]
    C -->|one owned VM only| V[Disposable VM<br/>browser and desktop]
    V -->|bounded observations and outputs| C
    C --> G[Private host verifier]
    C --> L[Evidence store<br/>never mounted in VM]
```

The existing benchmark model clients keep native subscription authentication
outside the disposable action VM, with memory/tool restrictions. The new manual
agent-login workstation instead keeps sign-in inside its separate persistent
guest overlay. Never derive a clean baseline or disposable clone from that
account workstation. Offline clones have no NIC or personal authentication.
No account tokens, browser sync,
OneDrive, personal files, SSH keys, project checkout, private tests, reference
solutions or other attempts enter that VM. Only the current public task and
fixture data are supplied. A pair shares one VM within a trial; each subsequent
condition gets new VM state and new role histories.

## Implemented platform and initial inventory

Read-only inventory found Windows 10 Home build 19045, 63.6 GiB visible RAM,
about 18.9 GiB currently free, 75.9 GiB free disk, and firmware virtualization
and second-level address translation enabled. VirtualBox, VMware Workstation
and QEMU were absent at the checked standard paths. This does not prove a
guest will boot. Host update/ESU enrollment and patch status remain unverified.

VirtualBox required an administrator driver installation and was not installed.
The implemented alternative is portable QEMU 11.1.0 using TCG software emulation:
no Windows features, drivers, firewall rules, startup tasks or PC restart.
The Ubuntu/Xfce guest has two emulated CPUs and 4 GiB RAM, with a Windows Job
capping QEMU at 6 GiB commit and 10% machine CPU. It lives outside OneDrive.
The supervisor preserves 8 GiB available host RAM and 20 GiB free disk and
bounds session duration, logs, screenshots and disposable disk growth.
Windows-only tasks need a separate Windows guest and platform cohort.

## Implemented VM controls and remaining trial controls

| Surface | Control |
| --- | --- |
| Files | No host shares, mapped drives, raw disks, home/project mounts or writable evidence share |
| Clipboard | Host/guest clipboard and drag-and-drop disabled; clipboard between apps inside the guest may work |
| Devices | No USB, physical disks, cameras, microphones, printers, credential passthrough or 3D acceleration |
| Network | Guest NICs disabled for the initial suite; test sites/backends run on guest loopback |
| Browser | Fresh unsynced profile without real accounts/extensions; task-only downloads/uploads |
| Privileges | Standard guest user, with no administrator/sudo credentials supplied to the model |
| Reset | Fresh disposable clone/overlay from a clean powered-off baseline for every trial; no previous saved RAM |
| Control | VM manager exposes authenticated status/capture/stop commands with controller-selected paths; benchmark action validation remains pending |
| Output | Bounded JSON/images/task artifacts; no host execution, archive extraction or host mounting of guest disks |
| Stop | Supervisor stops only its owned Job/VM; benchmark action/inference revocation still needs guest-adapter integration |

NAT is insufficient as a host boundary: Oracle documents NAT guest access to
host loopback services. Initial trials therefore disable guest networking.
The existing host benchmark clients can still reach their providers. The manual
login workstation has a restricted provider/authentication proxy and loopback-only
provisioning SSH; its direct host/LAN/Internet routes remain blocked. If fixtures later
require another server VM, use an internal VM-only network and verify that
host/LAN/Internet access fails. Public Internet browsing needs a separate policy.

Build and patch the guest using trusted installers and a public fixture bundle,
then detach provisioning media/network and seal it. Keep host, hypervisor,
guest OS and any required Guest Additions patched and version-bound. Never
clone the user's personal OS installation or copy personal browser profiles.

## New guest action bridge

Add a guest-only backend while retaining all current host UI blocks. Admission
checks the actual hypervisor configuration, image/worker hashes, owned VM ID
and per-trial nonce. A guest's claim that it is isolated is not sufficient.
Use hypervisor control/guest-execution interfaces with a fixed worker protocol
so initial trials need neither a host-facing network listener nor shared files.
Any worker credentials are throwaway guest credentials held by the controller.
Models supply structured action data, never host command lines or passwords.

Two tracks must be labelled separately:

- **Browser semantic:** Playwright inside the guest supplies DOM/accessibility
  observations and browser actions. Exact fixture-origin restrictions cover
  redirects, popups and subresources; deny external/file URLs and host services.
- **Visual browser/desktop:** screenshots and bounded click, drag, key, type
  and scroll actions target only the VM display. Fix resolution/scale, validate
  coordinates/text/output bounds, and reject stale/replayed actions. There is
  no fallback to host mouse, keyboard, UIA or an existing Chrome session.

The current subscription harness serializes text. True visual testing needs
verified image-input delivery and complete usage accounting for each selected
CLI/model. Mark unsupported transports unavailable for that track; do not label
text accessibility output as equivalent to screenshot-based computer use. Any
new native observation integration gets a separately frozen transport profile
with narrowly scoped permissions.

The existing controller retains fixed roles, active-actor permissions and shared
budgets. Models cannot restore snapshots, inspect other trials/private checks,
change VM settings or grant themselves additional tools.

## Harder tasks and evidence

Create four tasks per UI domain after the isolation backend works. Browser
examples include reconciling duplicate records across pages, constrained fake
store selections, resolving a case from linked history, and scheduling work
under dependency/conflict rules. Desktop examples include reconciling a CSV in
a spreadsheet, organizing versioned files while preserving originals, revising
a document using another file, and producing consistent exports across apps.
All accounts and destinations are synthetic: no real mail, invites, purchases,
production changes or account operations. Contracts specify whether terminal
or developer-tools use inside the VM is permitted.

Private expected answers remain outside the VM. A fixed export path retrieves
final fixture state/artifacts as untrusted data for host-side comparison. A
guest-reported success flag is insufficient. Protect the fixture/worker from
ordinary guest-user edits; detected worker compromise invalidates grading.
Preserve action traces, before/after screenshots, saved outputs and independent
state evidence, never mounting the guest disk on the host for inspection.

Record image/OS/browser/app/worker versions, geometry, modality, task seed,
model and both role efforts. Separate reset/boot/setup, active task time,
model latency, action/observation overhead and verification. Collect correctness,
native context/cache usage and host/guest resource peaks. Freeze equal budgets
within each domain; keep domains, modalities and platforms distinguishable.

## Gates before live trials

1. Verify clean image/reset, resource limits, standard guest account, patched
   host/guest and disabled integration surfaces through the hypervisor CLI.
2. Run guest-side escape probes against disposable host file canaries and
   host/LAN/Internet endpoints. Canaries remain unreadable and unchanged;
   inspect disabled clipboard/shares/devices without using personal data.
3. Seed trial A with unique file/browser/storage markers, reset to trial B
   and prove they are absent. References, private tests and evidence stay hidden.
4. Prove wrong VM IDs/nonces, replay, invalid actions/paths/origins, excessive
   output, crashes and timeouts fail closed. Verify the independent watchdog
   stops only its owned VM and cannot fall back to host UI.
5. Complete scripted fixture smokes with correct/incorrect grading checks;
   label this synthetic testing and issue no inference.
6. Validate each selected transport's observations, native usage and fresh-session
   memory nonce probes. Preserve subscription-only billing and no-fallback rules.
7. Start one bounded browser and one bounded desktop pilot with one model and
   serial trials. Calibrate difficulty/time first, then expand to six models,
   independent role efforts and fresh per-trial resets.

Live UI trials require the remaining admission gates and a bounded run window.
The follow-up authorized VM preparation, not control of the real desktop.
VM/runtime vulnerabilities
remain residual risks; this is an OS boundary with limited integration surfaces,
not a zero-risk guarantee. No model run or startup schedule was registered.

## Primary references

- [Oracle supported hosts and installation](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/installation.html)
- [Oracle security model and NAT/loopback access](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/Security.html)
- [Oracle network attachment modes](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/networkingdetails.html)
- [Guest Additions and guest-control channels](https://docs.oracle.com/en/virtualization/virtualbox/7.2/user/guestadditions.html)
- [Windows Sandbox supported editions](https://learn.microsoft.com/en-us/windows/security/application-security/application-isolation/windows-sandbox/)
- [Windows support and ESU](https://www.microsoft.com/en-us/windows/end-of-support)
