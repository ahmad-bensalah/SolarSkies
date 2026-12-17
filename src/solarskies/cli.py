"""Exit helper for command-line entry points.

Since a system update (December 2026), a process that has read a large Delta table sometimes hangs
during interpreter shutdown, after all of its work is done (a native thread of the Delta or Arrow
libraries never finishes). Entry points therefore flush their output and leave with os._exit once
main() has returned: every Delta commit and file write has completed by then.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable


def run(main: Callable[[], object]) -> None:
    code = 0
    try:
        main()
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if not isinstance(e.code, int) and e.code is not None:
            print(e.code, file=sys.stderr)
    except BaseException:
        import traceback
        traceback.print_exc()
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
