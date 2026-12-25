"""Executable entry point for the bundled local worker."""

import os
import signal
import sys


def main():
    if sys.platform == "linux":
        # The one-file loader supervises the Python process. Don't leave the
        # latter running if the desktop has to kill an unresponsive loader.
        import ctypes
        loader = os.getppid()
        libc = ctypes.CDLL(None, use_errno=True)
        if libc.prctl(1, signal.SIGTERM, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG
            raise OSError(ctypes.get_errno(), "Cannot watch worker parent")
        if os.getppid() != loader:
            return

    from pathlib import Path
    from ots import OTS_SANITIZE
    if not Path(OTS_SANITIZE).is_file() or not os.access(OTS_SANITIZE, os.X_OK):
        raise RuntimeError("Bundled OpenType Sanitizer missing or not executable")
    os.environ["FONTCEL_OTS_SANITIZE"] = OTS_SANITIZE
    os.environ["PUNCHCUTTER_TELEMETRY"] = "0"

    from typecraft.worker import main as run
    run()


if __name__ == "__main__":
    main()
