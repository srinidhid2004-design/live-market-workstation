"""Opt-in startup boundary for application tests, never ordinary startup."""
import os

if os.environ.get("LMWS_TEST_OFFLINE") == "1":
    try:
        import lmws_offline
        lmws_offline.install()
    except BaseException:
        # sitecustomize exceptions normally allow Python to continue unguarded.
        import sys
        sys.stderr.write("LMWS_OFFLINE_STARTUP_FAILED: test network boundary unavailable.\n")
        os._exit(86)
