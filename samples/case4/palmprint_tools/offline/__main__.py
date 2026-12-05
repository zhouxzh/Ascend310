"""Run the offline benchmark CLI as ``python -m palmprint_tools.offline``.

The benchmark imports optional image/CPU dependencies.  Keep ``--help`` and
``-h`` usable on a source-only controller where those dependencies are not
installed; import the heavy module only when a real command is requested.
"""

from __future__ import annotations

import sys


def _help() -> int:
    print(
        "Offline benchmark commands require the export/offline dependency set.\n"
        "Use: python -m palmprint_tools.offline compare --help (or performance/evaluate/audit)\n"
        "For candidate campaign inventory/reporting use: "
        "python -m palmprint_tools.offline.candidate_campaign inventory --all\n"
        "For manifest-only validation use: "
        "python -m palmprint_tools.offline.candidates validate --strict\n"
        "For extended architecture smoke use (on board only): "
        "python -m palmprint_tools.offline.extended_model_campaign board-smoke"
    )
    return 0


def main() -> int:
    if len(sys.argv) == 1 or sys.argv[1] in {"-h", "--help"}:
        return _help()
    from .benchmark import main as benchmark_main

    return int(benchmark_main())


if __name__ == "__main__":
    raise SystemExit(main())
