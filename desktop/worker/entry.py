"""Executable entry point for the bundled local worker."""

import os
import signal
import sys
from pathlib import Path


def sanitizer_path():
    from ots import OTS_SANITIZE

    # The Windows wheel ships ots-sanitize.exe but exposes a suffixless
    # OTS_SANITIZE constant. Resolve it both at freeze time and at runtime.
    binary = Path(OTS_SANITIZE)
    if sys.platform == "win32":
        binary = binary.with_suffix(".exe")
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise RuntimeError("Bundled OpenType Sanitizer missing or not executable")
    return binary


def main():
    if sys.argv[1:] == ["--check-cloud-tls"]:
        import ssl
        from typecraft.provider import cloud_context

        context = cloud_context()
        if (context is None or not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED
                or not context.cert_store_stats()["x509_ca"]):
            raise RuntimeError("Missing or invalid bundled cloud trust store")
        print("Verified packaged cloud trust store")
        return

    if os.environ.get("TYPECRAFT_WORKER_DIAGNOSTICS") == "1":
        import faulthandler
        faulthandler.dump_traceback_later(90, repeat=True)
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

    # Keep the stdio protocol identical even with a legacy Windows code page.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    os.environ["FONTCEL_OTS_SANITIZE"] = str(sanitizer_path())
    os.environ["PUNCHCUTTER_TELEMETRY"] = "0"

    if sys.platform == "win32":
        # Initialize NumPy's native runtime on the main thread. Loading it
        # from a build thread while the Windows CRT is blocked reading the
        # next pipe frame can deadlock on the very first preview.
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        import numpy  # noqa: F401

    from typecraft.worker import main as run
    run()


if __name__ == "__main__":
    main()
