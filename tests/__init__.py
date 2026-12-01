"""Suite-wide guards, run before any test module loads (`make test` discovers with `-t .`).

The fake disk tools are safe because an unprivileged user cannot write
raw disks. Root removes that backstop, so the suite exits instead.

`git rebase --exec` exports GIT_DIR, and an inherited GIT_DIR sends every
git call, from a test or from the code under test, to the real repo instead
of the test's temporary one. Tests once set core.bare and a fake [user],
created branches and moved origin/main there. Dropping the redirects here
covers every subprocess the suite starts.
"""

import os
import sys
from pathlib import Path

if os.geteuid() == 0:
    sys.exit('tests refuse to run as root: raw-disk writes must stay unwritable')

for name in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_INDEX_FILE', 'GIT_OBJECT_DIRECTORY', 'GIT_COMMON_DIR'):
    os.environ.pop(name, None)

# test_alongside imports test_installer as a top-level module; keep tests/ importable that way.
sys.path.append(str(Path(__file__).resolve().parent))
