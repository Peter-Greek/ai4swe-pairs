"""Guest-only synthetic boot evidence. No secrets, models or external requests."""
import json
import os
import pathlib
import pwd
import subprocess

record = {
    "kind": "ai4swe-boot-check-v1",
    "guest_user_uid": pwd.getpwnam("research").pw_uid,
    "guest_user_groups": subprocess.run(["id", "-nG", "research"], capture_output=True, text=True).stdout.strip(),
    "interfaces": sorted(os.listdir("/sys/class/net")),
    "prior_attempt_marker": pathlib.Path("/home/research/task/previous-attempt-canary.txt").exists(),
    "host_shares": [line.split()[2] for line in open("/proc/mounts")
                    if line.split()[2] in ("9p", "virtiofs", "cifs", "vboxsf")],
}
with open("/dev/ttyS0", "w") as serial:
    serial.write("AI4SWE_BOOT_EVIDENCE " + json.dumps(record) + "\n")
