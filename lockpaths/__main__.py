"""Run with python -m lockpaths or the single-file zipapp."""

import os
import sys

if sys.version_info < (3, 11):
    sys.exit("lockpaths requires Python 3.11 or newer")

from .cli import main


def entrypoint() -> int:
    # Preserve characters that a narrow terminal encoding cannot represent.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        try:
            return main()
        finally:
            # argparse can raise SystemExit for help and version output.
            sys.stdout.flush()
    except BrokenPipeError:
        # A downstream command such as head may have finished. Avoid another
        # failed flush of the same buffered bytes during interpreter shutdown.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    raise SystemExit(entrypoint())
