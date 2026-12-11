"""Checks that a WMI-launched driver cannot be killed by the Claude chat ending. Run right after launching.

A chat's processes are created inside its kill-on-close job, and a new process inherits its creator's job.
A driver launched through WMI is created by WmiPrvSE.exe, which is not in the chat's job, so the positive
check is: the launched cmd.exe's direct parent is WmiPrvSE.exe and no ancestor is claude.exe or
BlaineDeck.exe. (Ancestry alone proves nothing once a parent has exited, which is why the direct parent is
required while it still exists.) Descendants are listed for the record.
Usage: check_job.py CMD_PID
"""
import sys

import psutil

CHAT = {'claude.exe', 'blainedeck.exe'}


def main():
    root = psutil.Process(int(sys.argv[1]))
    parent = root.parent()
    chain = [a.name() for a in root.parents()]
    ok = parent is not None and parent.name().lower() == 'wmiprvse.exe' and not any(n.lower() in CHAT for n in chain)
    print(root.pid, root.name(), 'ancestors:', ' < '.join(chain) or '(none)')
    for child in root.children(recursive=True):
        print('  descendant', child.pid, child.name(), ' '.join(child.cmdline())[:110])
    print('OK: created by WmiPrvSE.exe, outside the chat job' if ok else 'CHECK FAILED')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
