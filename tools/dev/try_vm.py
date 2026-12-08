#!/usr/bin/env python3
"""Guided persistent test-drive VMs for humans (`make try`).

Disks persist under ~/.local/share/arch-niri-dux/try/<name>/; opening a VM
whose disk is still blank attaches its stored install source (release or
checkout ISO) behind the disk in boot order."""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tools.workspace import state as workspace
from tools.workspace import resources
from tools.workspace.source import source_identity

ROOT = Path(__file__).resolve().parents[2]
# The installer's disk floor lives in one place: read it (and the ESP/swap
# reserve behind it) from installer/storage so the prompt cannot drift.
from installer import storage

HUMAN_ONLY = 'make try is for humans; agents use make verify-fast ARGS=--keep'

NAME_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
DEFAULT_NAME = 'default'
DEFAULT_RAM_GIB = 8
DEFAULT_DISK_GIB = 48
# An installed VM's qcow2 measured 5.6-6.0 GiB; the rest is room to use it.
VM_SPACE = 8 * 1024**3
# A fresh qcow2 allocates under 1 MiB and the live installer never writes to
# the target disk, so anything below this has never been installed to. An
# install writes several GiB.
BLANK_DISK_BYTES = 64 * 1024**2
RELEASE = 'release'
DEVELOPMENT = 'development'
# Release ISOs come from `make iso`; checkout ISOs from `make iso-development`
# and carry a -development suffix (see tools/build/guest.sh) so both coexist.
BUILD_TARGET = {RELEASE: 'iso', DEVELOPMENT: 'iso-development'}

NEW_LABEL = 'New VM'
DELETE_LABEL = 'Delete a VM'
SOURCE_LABELS = {DEVELOPMENT: 'This checkout (your unreleased changes)', RELEASE: 'Latest release (what users get)'}

GUM_MISSING = 'gum is missing; run inside the dev shell (make try enters it automatically).'


class GumMissingError(SystemExit):
    """gum cannot be spawned; unlike operational errors, retrying cannot help."""


def require_gum():
    """Exit unless gum can run interactively; without a TTY it would hang."""
    if shutil.which('gum') is None:
        raise SystemExit(GUM_MISSING)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('make try needs a terminal; it cannot read from a pipe.')


def _run_gum(args, **kwargs):
    try:
        return subprocess.run(['gum', *args], check=False, **kwargs)
    except OSError:
        raise GumMissingError(GUM_MISSING)


def gum_choose(header, options, labels=None):
    """Return the picked option, or None when the user backs out (Esc/Ctrl-C).
    labels maps an option to the text shown for it."""
    args = ['choose', '--header', header]
    if labels:
        # gum then needs label<TAB>value for every option; names and branches hold no tabs.
        args += ['--label-delimiter', '\t']
        options = [f'{labels.get(option, option)}\t{option}' for option in options]
    completed = _run_gum([*args, *options], stdout=subprocess.PIPE, text=True)
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def gum_input(header, placeholder, default):
    """Return the typed value, or None when the user backs out (Esc/Ctrl-C)."""
    completed = _run_gum(
        ['input', '--header', header, '--placeholder', placeholder, '--value', str(default)],
        stdout=subprocess.PIPE,
        text=True,
    )
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def gum_confirm(prompt, default_yes):
    args = ['confirm', prompt]
    if not default_yes:
        args.append('--default=false')
    return _run_gum(args).returncode == 0


def gum_style(text, warning=False):
    args = ['style', '--border', 'rounded', '--padding', '0 1']
    if warning:
        args += ['--border-foreground', '214']
    _run_gum([*args, text])


def refuse_if_agent(env=None):
    markers = resources.agent_markers(env)
    if markers:
        raise SystemExit(f'{HUMAN_ONLY} (agent environment: {", ".join(markers)})')


def try_base():
    return Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local' / 'share'))) / 'arch-niri-dux' / 'try'


def valid_name(name):
    return bool(name and NAME_RE.fullmatch(name))


def resolve_base(base):
    return try_base() if base is None else Path(base)


def vm_dir(name, base=None):
    return resolve_base(base) / name


def list_vms(base=None):
    root = resolve_base(base)
    if not root.is_dir():
        return []
    return sorted(
        path
        for path in root.iterdir()
        if path.is_dir() and valid_name(path.name) and ((path / 'disk.qcow2').exists() or (path / 'config').exists())
    )


def require_vm_dir(name, base=None):
    directory = vm_dir(name, base)
    if not directory.is_dir():
        raise SystemExit(f"VM '{name}' does not exist.")
    return directory


def read_choices(directory):
    """Per-VM choices stored at creation; a missing file or value means the default."""
    choices = {'ram_gib': DEFAULT_RAM_GIB, 'disk_gib': DEFAULT_DISK_GIB, 'source': DEVELOPMENT}
    try:
        text = (directory / 'config').read_text()
    except OSError:
        return choices
    for line in text.splitlines():
        key, separator, value = line.partition('=')
        key, value = key.strip(), value.strip()
        if not separator or key not in choices:
            continue
        if key == 'source':
            if value in (RELEASE, DEVELOPMENT):
                choices[key] = value
        elif value.isdigit() and int(value) > 0:
            choices[key] = int(value)
    return choices


def write_choices(directory, ram_gib, disk_gib, source):
    (directory / 'config').write_text(f'ram_gib={ram_gib}\ndisk_gib={disk_gib}\nsource={source}\n')


def parse_vm_name(text):
    name = text.strip() or DEFAULT_NAME
    if valid_name(name):
        return name
    raise ValueError('Use letters, digits, dot, dash or underscore.')


def parse_positive_int(text, default):
    stripped = text.strip()
    if not stripped:
        return default
    if stripped.isdigit() and int(stripped) > 0:
        return int(stripped)
    raise ValueError('Enter a positive whole number.')


def disk_size_floor(ram_gib):
    # The installer floor grows with RAM; Enter must never pick a refused size.
    auto_swap = ram_gib + storage.AUTO_SWAP_PAD_GIB
    minimum = storage.min_disk_gib(auto_swap)
    return minimum, max(DEFAULT_DISK_GIB, minimum), auto_swap


def parse_disk_size(text, ram_gib):
    minimum, default, auto_swap = disk_size_floor(ram_gib)
    stripped = text.strip()
    if not stripped:
        return default
    if stripped.isdigit() and int(stripped) > 0:
        size = int(stripped)
        if size >= minimum:
            return size
        raise ValueError(
            f'Disks below {minimum} GiB cannot finish the default install: the installer needs at least '
            f'{storage.MIN_DISK_BYTES // storage.GIB} GiB, and with {ram_gib} GiB RAM its automatic swap '
            f'({auto_swap} GiB) needs room beside the {storage.ESP_GIB} GiB ESP, '
            f'{storage.SYSTEM_RESERVE_GIB} GiB system reserve and {storage.DISK_SLACK_GIB} GiB slack.'
        )
    raise ValueError('Enter a positive whole number.')


def ask_name(base=None):
    while True:
        name = gum_input('VM name', 'Letters, digits, dot, dash or underscore', DEFAULT_NAME)
        if name is None:
            return None
        try:
            name = parse_vm_name(name)
        except ValueError as error:
            print(error)
            continue
        # Checked here, not only in create_vm, so a taken name does not cost the remaining prompts.
        if vm_dir(name, base).exists():
            print(f"VM '{name}' already exists; pick another name.")
            continue
        return name


def ask_positive_int(label, default):
    while True:
        answer = gum_input(f'{label} in GiB', 'Positive whole number', default)
        if answer is None:
            return None
        try:
            return parse_positive_int(answer, default)
        except ValueError as error:
            print(error)


def ask_disk_size(ram_gib):
    """Refuse disks the installer cannot finish on, naming the ESP/swap arithmetic.

    The default install takes automatic swap (RAM + 2 GiB) beside the ESP and
    system reserve, so the floor grows with RAM; 48 GiB stays the default.
    The installer rechecks against actual RAM at its swap screen, so a stale
    answer here still fails safe later.
    """
    minimum, default, _ = disk_size_floor(ram_gib)
    while True:
        answer = gum_input(f'Disk (at least {minimum} GiB)', 'Positive whole number', default)
        if answer is None:
            return None
        try:
            return parse_disk_size(answer, ram_gib)
        except ValueError as error:
            print(error)


def ask_source():
    choice = gum_choose('Install from:', [SOURCE_LABELS[DEVELOPMENT], SOURCE_LABELS[RELEASE]])
    for kind, label in SOURCE_LABELS.items():
        if choice == label:
            return kind
    return None


def iso_for_kind(kind):
    out = Path(os.environ.get('TRY_OUT_DIR', str(ROOT / 'out')))
    if kind == DEVELOPMENT:
        candidates = sorted(out.glob('*-development.iso'))
        # An ISO built from this exact checkout, such as one copied in from
        # another machine, beats a newer-dated one built from other code.
        candidates = [iso for iso in candidates if not checkout_changed_since(iso)] or candidates
    else:
        candidates = sorted(path for path in out.glob('*.iso') if not path.name.endswith('-development.iso'))
    return candidates[-1] if candidates else None


def checkout_changed_since(iso):
    try:
        return iso.with_suffix('.iso.source').read_text().strip() != source_identity(ROOT)
    except (subprocess.CalledProcessError, OSError):
        return True


# host.sh hashes an empty `git diff HEAD` for a clean tree.
CLEAN_DIFF = hashlib.sha256(b'').hexdigest()


def git_output(*args):
    completed = subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, check=False)
    return completed.stdout.strip() if completed.returncode == 0 else ''


def branch_of(commit):
    """A local branch name for commit, like `main~2`, or '' when none holds it.

    The current branch comes first: a commit often sits on several branches,
    and the one checked out is the one the human means."""
    current = git_output('symbolic-ref', '--quiet', '--short', 'HEAD')
    patterns = [f'refs/heads/{current}'] if current else []
    for pattern in [*patterns, 'refs/heads/*']:
        name = git_output('name-rev', '--name-only', '--no-undefined', f'--refs={pattern}', commit)
        if name:
            return name
    return ''


def describe_source(identity):
    """Short commit, its branch and an uncommitted-changes note from an .iso.source identity."""
    commit, _, diff = identity.strip().partition('\n')
    if not commit:
        return 'an unknown commit'
    branch = branch_of(commit)
    text = commit[:7] + (f' ({branch})' if branch else '')
    if diff.strip() != CLEAN_DIFF:
        # The diff hash tells apart builds of one commit with different edits.
        text += f' with uncommitted changes (diff {diff.strip()[:7]})'
    return text


def iso_origin(iso):
    """The source commit of a checkout ISO, or '' for a release ISO (it has no .iso.source)."""
    try:
        return describe_source(iso.with_suffix('.iso.source').read_text())
    except OSError:
        return ''


def describe_iso(iso):
    origin = iso_origin(iso)
    return f'{iso.name}, built from {origin}' if origin else iso.name


def installed_from(directory):
    """What the VM was installed from, or '' for one installed before make try recorded it."""
    try:
        return (directory / 'installed-from').read_text().strip()
    except OSError:
        return ''


def vm_label(directory):
    origin = installed_from(directory)
    return f'{directory.name}  · {origin}' if origin else directory.name


def gib(size):
    return f'{size / 1024**3:.1f} GiB'


def space_report(needs):
    """Plain-words explanation when a filesystem lacks room for needs, else None."""
    shortfalls = resources.space_shortfalls(needs)
    if not shortfalls:
        return None
    lines = ['Not enough free disk space.']
    for path, need, free, purposes in shortfalls:
        lines += ['', f'{path} has {gib(free)} free but needs {gib(need)} for:']
        lines += [f'  • {purpose}' for purpose in purposes]
    lines += ['', 'Free some space and try again.', 'make gc removes builds left by deleted checkouts.']
    return '\n'.join(lines)


def check_new_vm_space(base=None):
    """Warn before the New VM prompts; return False when the human backs out."""
    needs = [(resolve_base(base), VM_SPACE, "the VM's disk once installed")]
    if iso_for_kind(DEVELOPMENT) is None:
        # The default source has no ISO yet, so the first boot likely builds one.
        needs += resources.build_needs(workspace.build_state(ROOT))
    report = space_report(needs)
    if report is None:
        return True
    gum_style(report, warning=True)
    return gum_confirm('Continue anyway?', False)


# A plain build log goes to out/try-build.log; the screen shows these stages.
# Guest stages are detected from the commands the builder VM traces (set -x)
# into its log. The bootstrap download happens on the host before the VM
# boots, so its stage ends when the host prints 'Starting the builder VM'
# into out/try-build.log, and its bar follows the .part file's bytes over the
# known ISO size (falling back to elapsed time when the size is unknown). The
# seconds are typical durations measured on a 16-core build machine, used only to
# weight the progress bar; elapsed times on screen are real. The bootstrap
# 80 s was a fresh-cache download on 2026-11-13 (1.64 GB at ~20 MB/s).
# archlinux-2026.10.01-x86_64.iso Content-Length; update with bootstrap_version in tools/build/host.sh.
BOOTSTRAP_ISO_BYTES = 1640497152
BUILD_STAGES = {
    DEVELOPMENT: [
        ('Download the Arch bootstrap image', None, 80),
        ('Start the builder VM', 'Starting the builder VM', 30),
        ('Download Arch packages', 'tools.packages.inputs fetch', 70),
        ('Build Dux packages from this checkout', 'tools.packages.integration', 195),
        ('Stage the offline package repository', 'tools.build.payload', 15),
        ('Assemble the ISO', 'mkarchiso', 80),
    ],
    RELEASE: [
        ('Download the Arch bootstrap image', None, 80),
        ('Start the builder VM', 'Starting the builder VM', 30),
        ('Download Arch packages', 'tools.packages.inputs fetch', 70),
        ('Download the released Dux packages', 'tools.packages.artifacts fetch', 20),
        ('Stage the offline package repository', 'tools.build.payload', 15),
        ('Assemble the ISO', 'mkarchiso', 80),
    ],
}

SPINNER = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
GREEN, CYAN, RED, DIM, BOLD, RESET = (f'\x1b[{code}m' for code in (32, 36, 31, 2, 1, 0))


def build_stage(stages, log_text, host_text='', current=0):
    """Index of the latest stage whose marker appears in the builder logs.

    Guest markers match traced commands (lines starting with '+') in the
    builder VM's log; host markers match any line the host printed into
    out/try-build.log (the bootstrap download runs before the VM boots).
    Untraced guest output never advances a stage."""
    for line in log_text.splitlines():
        if not line.startswith('+'):
            continue
        for index, (_, marker, _) in enumerate(stages):
            if marker and index > current and marker in line:
                current = index
    for line in host_text.splitlines():
        for index, (_, marker, _) in enumerate(stages):
            if marker and index > current and marker in line:
                current = index
    return current


def bootstrap_byte_fraction(state=None):
    """Share (0..1) of the bootstrap ISO downloaded, or None when unknown.

    The .part file lives in the build's own state (see
    tools/build/fetch_bootstrap.sh); a cached ISO has no part file, so the
    caller falls back to elapsed time and the host's 'Starting' marker skips
    the stage quickly."""
    try:
        directory = Path(state) if state is not None else workspace.build_state(ROOT)
        parts = sorted(directory.glob('archlinux-*.iso.part'), key=lambda path: path.stat().st_mtime)
        size = parts[-1].stat().st_size
    except (OSError, IndexError):
        return None
    if size <= 0:
        return 0.0
    return min(size / BOOTSTRAP_ISO_BYTES, 1.0)


def build_fraction(stages, current, stage_elapsed):
    """Share of typical build time done; the current stage counts up to 95% of its typical length."""
    total = sum(seconds for _, _, seconds in stages)
    done = sum(seconds for _, _, seconds in stages[:current])
    typical = stages[current][2]
    return (done + min(stage_elapsed / typical, 0.95) * typical) / total


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    if minutes < 60:
        return f'{minutes}:{seconds:02d}'
    return f'{minutes // 60}:{minutes % 60:02d}:{seconds:02d}'


WORD_RE = re.compile(r'[A-Za-z]{3}')
# Tabs and control characters would make a line wider than fit() counts and
# wrap, which breaks the in-place redraw.
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]')


class LogTail:
    """Follows a log file written by another process; truncation (a fresh run) restarts it."""

    def __init__(self, path, since=0.0):
        self.path = path
        self.since = since
        self.offset = 0
        self.lines = []

    def read(self):
        """Return the text appended since the last read; ignores a file older than since."""
        try:
            stat = self.path.stat()
            if stat.st_mtime < self.since:
                return ''
            if stat.st_size < self.offset:
                self.offset, self.lines = 0, []
            with self.path.open('rb') as handle:
                handle.seek(self.offset)
                data = handle.read()
        except OSError:
            return ''
        # Keep a partial last line for the next read.
        cut = data.rfind(b'\n') + 1
        self.offset += cut
        text = data[:cut].decode(errors='replace')
        # Keep lines with words for the on-screen tail; progress meters (curl's
        # columns of numbers, \r redraws) would only flicker there.
        readable = [CONTROL_RE.sub('', line.split('\r')[-1].expandtabs(8)) for line in text.split('\n')]
        self.lines = (self.lines + [line for line in readable if WORD_RE.search(line)])[-200:]
        return text

    @property
    def active(self):
        return self.offset > 0


class LiveBlock:
    """Redraws a block of lines in place below the cursor."""

    def __init__(self):
        self.height = 0

    def draw(self, lines):
        width = max(20, shutil.get_terminal_size().columns)
        parts = [f'\x1b[{self.height}F' if self.height else '', '\x1b[J']
        parts += [fit(line, width) + '\n' for line in lines]
        sys.stdout.write(''.join(parts))
        sys.stdout.flush()
        self.height = len(lines)


ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')


def fit(line, width):
    """Clip a line to the terminal width so redraws never wrap; drops color when clipping."""
    plain = ANSI_RE.sub('', line)
    if len(plain) < width:
        return line
    return plain[: width - 2] + '…'


def watch(process, frame, interval=0.2):
    """Redraw frame(tick) until process exits, then clear it; Ctrl-C stops the process too.
    Returns the process status."""
    block = LiveBlock()
    sys.stdout.write('\x1b[?25l')
    tick = 0
    try:
        while process.poll() is None:
            block.draw(frame(tick))
            tick += 1
            time.sleep(interval)
    except KeyboardInterrupt:
        # The terminal's SIGINT reached the child too; give it a moment to clean up.
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.terminate()
            process.wait()
        raise
    finally:
        block.draw([])
        sys.stdout.write('\x1b[?25h')
        sys.stdout.flush()
    return process.returncode


def run_build(kind):
    """Run the build's make target with its output in out/try-build.log and live stages on screen.
    The triggered build keeps its heavy-guard; agents never reach it (refuse_if_agent exits first)."""
    report = space_report(resources.build_needs(workspace.build_state(ROOT)))
    if report is not None:
        gum_style(report, warning=True)
        return False
    _, memory_warning = resources.builder_memory()
    if memory_warning:
        gum_style(memory_warning, warning=True)
    stages = BUILD_STAGES[kind]
    label_width = max(len(label) for label, _, _ in stages)
    log_path = ROOT / 'out' / 'try-build.log'
    log_path.parent.mkdir(parents=True, exist_ok=True)
    make_log = LogTail(log_path)
    # The builder rewrites its log on every build; ignore the previous build's.
    guest_log = LogTail(workspace.build_state(ROOT) / 'guest-build.log', since=time.time())
    stage_starts = [time.monotonic()]
    current = 0

    def advance():
        nonlocal current
        host_text = make_log.read()
        current = build_stage(stages, guest_log.read(), host_text, current)
        while len(stage_starts) <= current:
            stage_starts.append(time.monotonic())

    def frame(tick):
        advance()
        now = time.monotonic()
        spinner = f'{CYAN}{SPINNER[tick % len(SPINNER)]}{RESET}'
        byte_fraction = bootstrap_byte_fraction() if current == 0 else None
        if byte_fraction is not None:
            total = sum(seconds for _, _, seconds in stages)
            fraction = min(byte_fraction, 0.99) * stages[0][2] / total
        else:
            fraction = build_fraction(stages, current, now - stage_starts[current])
        filled = int(fraction * 40)
        lines = [
            f'{BOLD}Building the {kind} ISO{RESET}  {clock(now - stage_starts[0])}',
            f'{CYAN}{"━" * filled}{RESET}{DIM}{"─" * (40 - filled)}{RESET} {int(fraction * 100):3d}%',
            '',
        ]
        for index, (label, _, _) in enumerate(stages):
            if index < current:
                took = clock(stage_starts[index + 1] - stage_starts[index])
                lines.append(f'{GREEN}✓{RESET} {label.ljust(label_width)}  {DIM}{took}{RESET}')
            elif index == current:
                lines.append(f'{spinner} {label.ljust(label_width)}  {clock(now - stage_starts[index])}')
            else:
                lines.append(f'{DIM}· {label}{RESET}')
        tail = (guest_log if guest_log.active else make_log).lines[-3:]
        lines += ['', *[f'{DIM}  {line.strip()}{RESET}' for line in tail]]
        lines.append(f'{DIM}Full log: out/try-build.log · Ctrl-C cancels{RESET}')
        return lines

    with log_path.open('w') as log:
        process = subprocess.Popen(
            ['make', '-C', str(ROOT), BUILD_TARGET[kind]],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            status = watch(process, frame)
        except KeyboardInterrupt:
            print(f'Build cancelled after {clock(time.monotonic() - stage_starts[0])}.')
            return False
    advance()
    elapsed = clock(time.monotonic() - stage_starts[0])
    if status == 0:
        print(f'{GREEN}✓{RESET} Built the {kind} ISO in {elapsed}.')
        return True
    print(f'{RED}✗{RESET} The build failed at "{stages[current][0]}" after {elapsed}. Last lines:')
    source = guest_log if guest_log.active else make_log
    for line in source.lines[-15:]:
        print(f'  {line}')
    print(f'Full logs: {log_path}')
    if guest_log.active:
        print(f'           {guest_log.path}')
    return False


def disk_is_blank(disk):
    return disk.stat().st_blocks * 512 < BLANK_DISK_BYTES


def ensure_iso(kind, blank):
    """The ISO to attach, or None; builds a missing or stale one only for a blank disk.

    A blank disk installs from the ISO, so building defaults to yes: installing
    old code would defeat the test. An installed disk boots alone, without
    asking: attached, the ISO would be the firmware's fallback for a disk an
    unfinished install left unbootable, so it could install code nobody chose.
    Only blank disks install, so what a VM was installed from stays knowable."""
    if not blank:
        return None
    iso = iso_for_kind(kind)
    stale = iso is not None and kind == DEVELOPMENT and checkout_changed_since(iso)
    if iso is None:
        reason = f'No {kind} installer ISO in out/ yet.'
    elif stale:
        try:
            here = describe_source(source_identity(ROOT))
        except (subprocess.CalledProcessError, OSError):
            here = 'a commit git cannot read'
        reason = f'The checkout ISO is out of date.\nISO:      {describe_iso(iso)}\nCheckout: {here}'
    else:
        return iso.resolve()
    gum_style(reason, warning=True)
    minutes = round(sum(seconds for _, _, seconds in BUILD_STAGES[kind]) / 60)
    if gum_confirm(f'Build the {kind} ISO now? That takes about {minutes} minutes.', True):
        if not run_build(kind):
            raise SystemExit(f'The {kind} ISO was not built, so the VM did not start.')
        iso = iso_for_kind(kind) or iso
    if iso is None:
        raise SystemExit(f'No {kind} installer ISO in out/; build one with: make {BUILD_TARGET[kind]}')
    return iso.resolve()


def firmware():
    base = Path(os.environ.get('OVMF_DIR', '/usr/share/edk2/x64'))
    for code_name, vars_name in (
        ('OVMF_CODE.4m.fd', 'OVMF_VARS.4m.fd'),
        ('OVMF_CODE.fd', 'OVMF_VARS.fd'),
    ):
        code, template = base / code_name, base / vars_name
        if code.is_file() and template.is_file():
            return code, template
    raise SystemExit(f'OVMF firmware missing under {base}; install edk2-ovmf.')


def build_qemu_command(*, code, variables, disk, iso, ram_gib, gl):
    command = ['qemu-system-x86_64', '-machine', 'q35,accel=kvm', '-cpu', 'host', '-m', str(ram_gib * 1024)]
    command += ['-smp', '4']
    command += [
        '-display',
        f'gtk{",gl=on" if gl else ""},show-cursor=on',
        '-device',
        'virtio-vga-gl' if gl else 'virtio-vga',
    ]
    command += ['-drive', f'if=pflash,format=raw,readonly=on,file={code}']
    command += ['-drive', f'if=pflash,format=raw,file={variables}']
    command += ['-drive', f'if=none,id=target-disk,format=qcow2,file={disk}']
    command += ['-device', 'virtio-blk-pci,drive=target-disk,bootindex=1']
    command += ['-nic', 'user,model=virtio-net-pci']
    if iso is not None:
        command += ['-drive', f'if=none,id=install-media,format=raw,readonly=on,file={iso}']
        command += ['-device', 'qemu-xhci', '-device', 'usb-storage,drive=install-media,bootindex=2']
    return command


def create_vm(name, base=None, ram_gib=DEFAULT_RAM_GIB, disk_gib=DEFAULT_DISK_GIB, source=DEVELOPMENT):
    if not valid_name(name):
        raise SystemExit(f'Invalid VM name {name!r}; use letters, digits, dot, dash or underscore.')
    directory = vm_dir(name, base)
    if directory.exists():
        raise SystemExit(f"VM '{name}' already exists; open or delete it.")
    for tool in ('qemu-img', 'qemu-system-x86_64'):
        if shutil.which(tool) is None:
            raise SystemExit(f'Missing required tool: {tool}')
    _, template = firmware()
    if not os.access('/dev/kvm', os.R_OK | os.W_OK):
        raise SystemExit('KVM is required')
    directory.mkdir(parents=True)
    try:
        write_choices(directory, ram_gib, disk_gib, source)
        subprocess.run(
            ['qemu-img', 'create', '-q', '-f', 'qcow2', str(directory / 'disk.qcow2'), f'{disk_gib}G'],
            check=True,
        )
        shutil.copyfile(template, directory / 'OVMF_VARS.fd')
    except KeyboardInterrupt:
        shutil.rmtree(directory, ignore_errors=True)
        print()
        raise SystemExit('Aborted.')
    except (subprocess.CalledProcessError, OSError) as error:
        shutil.rmtree(directory, ignore_errors=True)
        raise SystemExit(f'Could not create VM {name!r}: {error}')


def open_vm(name, base=None):
    directory = require_vm_dir(name, base)
    disk = directory / 'disk.qcow2'
    if not disk.exists():
        raise SystemExit(f"Disk missing for VM '{name}': {disk}")
    code, template = firmware()
    variables = directory / 'OVMF_VARS.fd'
    if not variables.exists():
        shutil.copyfile(template, variables)
    choices = read_choices(directory)
    blank = disk_is_blank(disk)
    iso = ensure_iso(choices['source'], blank)
    render = Path(os.environ.get('QEMU_RENDER_NODE', '/dev/dri/renderD128'))
    gl = os.access(render, os.R_OK | os.W_OK)
    command = build_qemu_command(code=code, variables=variables, disk=disk, iso=iso, ram_gib=choices['ram_gib'], gl=gl)
    if blank:
        print(f"Booting '{name}' to install from {describe_iso(iso)}.")
    else:
        origin = installed_from(directory)
        print(f"Booting '{name}' from its installed disk" + (f', installed from {origin}.' if origin else '.'))
        print('If it does not boot (for example, an unfinished install), delete it and create it again.')
    log_path = directory / 'qemu.log'
    start = time.monotonic()

    def frame(tick):
        return [
            f'{CYAN}{SPINNER[tick % len(SPINNER)]}{RESET} {BOLD}{name}{RESET} is running  {clock(time.monotonic() - start)}'
            f'  {DIM}disk {gib(disk.stat().st_blocks * 512)}{RESET}',
            f'{DIM}Install in the VM window, then quit it to come back here. Reopen boots the installed system.{RESET}'
            if blank
            else f'{DIM}Quit the VM window to come back here.{RESET}',
        ]

    # QEMU's own messages go to a log so they cannot scramble the status lines.
    with log_path.open('w') as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            status = watch(process, frame, interval=0.5)
        except KeyboardInterrupt:
            status = 0
    print(f'{name} ran for {clock(time.monotonic() - start)}; its disk now holds {gib(disk.stat().st_blocks * 512)}.')
    # Only a boot that turned a blank disk into an installed one knows which
    # ISO the system came from; later boots never read the ISO.
    if blank and iso is not None and not disk_is_blank(disk):
        (directory / 'installed-from').write_text((iso_origin(iso) or iso.name) + '\n')
    if status != 0:
        tail = log_path.read_text(errors='replace').splitlines()[-10:]
        raise SystemExit('\n'.join([f'QEMU exited with status {status}:', *tail, f'Full log: {log_path}']))


def delete_vm(name, base=None):
    directory = require_vm_dir(name, base)
    if not gum_confirm(f"Delete VM '{name}' and its disk?", False):
        print('Kept.')
        return
    shutil.rmtree(directory)
    print(f"Deleted VM '{name}'.")


def create_flow(base=None):
    """Run the New VM prompts and boot the VM; return its name, or None when cancelled."""
    if not check_new_vm_space(base):
        return None
    name = ask_name(base)
    if name is None:
        return None
    source = ask_source()
    if source is None:
        return None
    ram_gib = ask_positive_int('RAM', DEFAULT_RAM_GIB)
    if ram_gib is None:
        return None
    disk_gib = ask_disk_size(ram_gib)
    if disk_gib is None:
        return None
    create_vm(name, base, ram_gib=ram_gib, disk_gib=disk_gib, source=source)
    disk = str(vm_dir(name, base) / 'disk.qcow2').replace(str(Path.home()), '~', 1)
    gum_style(f"VM '{name}' is ready.\nReopen it any time with make try.\nDisk: {disk}")
    open_vm(name, base)
    return name


def interactive(base=None):
    require_gum()
    try:
        gum_style('Test-drive VMs')
    except KeyboardInterrupt:
        print()
        return
    while True:
        vms = list_vms(base)
        names = [path.name for path in vms]
        labels = {path.name: vm_label(path) for path in vms}
        options = [*names, NEW_LABEL]
        if names:
            options.append(DELETE_LABEL)
        header = 'Your test-drive VMs (Esc quits):' if names else 'No try VMs yet (Esc quits):'
        try:
            choice = gum_choose(header, options, labels)
            if choice is None:
                return
            if choice == NEW_LABEL:
                create_flow(base)
            elif choice == DELETE_LABEL and names:
                target = gum_choose('Delete which VM? (Esc keeps all)', names, labels)
                if target is not None:
                    delete_vm(target, base)
            elif choice in names:
                open_vm(choice, base)
        except (EOFError, KeyboardInterrupt):
            print()
            return
        except GumMissingError as error:
            print(error)
            return
        except SystemExit as error:
            print(error)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    refuse_if_agent()
    interactive()
