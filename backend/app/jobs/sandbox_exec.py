"""Confine this process, then replace it with the fixed predictor command.

Invoked only by the trusted launcher (never from job data):
    python -m app.jobs.sandbox_exec --attempt-root DIR --request FILE [--max-file-bytes N] -- CMD...
Fails closed: if any confinement layer cannot be applied, nothing is executed.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from . import sandbox


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt-root", required=True, type=Path)
    parser.add_argument("--request", required=True, type=Path)
    parser.add_argument("--max-file-bytes", type=int, default=0)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    root = args.attempt_root
    if not command or not root.is_absolute() or not root.is_dir() or root.is_symlink():
        parser.error("an absolute, non-symlink attempt root and a command are required")
    scratch = root / "tmp"
    scratch.mkdir(mode=0o700, exist_ok=True)
    try:
        abi = sandbox.confine(str(root.resolve()), read_only=[str(args.request.resolve())],
                              max_file_bytes=args.max_file_bytes)
    except sandbox.SandboxUnavailable as error:
        print(f"sandbox unavailable, refusing to run predictor: {error}", file=sys.stderr)
        return 126
    os.environ.update({"PRED_EPI_ATTEMPT_ROOT": str(root.resolve()), "TMPDIR": str(scratch.resolve()),
                       "HOME": str(scratch.resolve()), "PRED_EPI_SANDBOX_LANDLOCK_ABI": str(abi)})
    os.execv(command[0], command)
    return 127  # unreachable


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
