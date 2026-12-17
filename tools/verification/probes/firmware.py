"""Firmware update flow: checking must leave the boot path alone."""

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
from . import dispatch
from .guest import output, record


def boot_state():
    """Hash what a firmware update would stage: every ESP path and every EFI variable."""
    state = {}
    for root in (Path('/boot'), Path('/sys/firmware/efi/efivars')):
        for path in sorted(root.rglob('*')):
            state[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'directory'
    return state


def check():
    # Checking must not stage anything: fwupd writes the ESP and EFI variables
    # only after the user accepts an update in fwupdmgr's prompt. The VM has no
    # ESRT, so fwupd's UEFI capsule plugin stays idle; this guards our flow and
    # the device scan, not fwupd's capsule code on real hardware.
    before = boot_state()
    devices = json.loads(output('runuser', '-u', 'tester', '--', 'fwupdmgr', 'get-devices', '--json'))['Devices']
    # The flow refuses to run without a terminal, so script(1) gives it one. Its
    # network namespace has no route out (fwupdmgr downloads metadata itself);
    # 'n' closes the flow, and would decline any update prompt fwupdmgr showed.
    command = ['unshare', '--net', 'runuser', '-u', 'tester', '--']
    command += ['script', '--quiet', '--return', '--command', 'arch-niri-dux-update-firmware', '/dev/null']
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    ) as flow:
        try:
            transcript, _ = flow.communicate('n\n', timeout=120)
        finally:
            # script(1) and runuser hold the pipe; kill the whole group on a stall.
            if flow.poll() is None:
                os.killpg(flow.pid, signal.SIGKILL)
    print(transcript, flush=True)
    assert flow.returncode not in (0, None), flow.returncode
    after = boot_state()
    changed = sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))
    assert not changed, changed
    record(
        'firmware-check',
        {
            'devices': sorted(device.get('Name', device['DeviceId']) for device in devices),
            'offline_exit': flow.returncode,
            'boot_paths_unchanged': len(after),
        },
    )


if __name__ == '__main__':
    dispatch('firmware', {'check': check})
