"""Linux container smoke measurement entrypoint (not a predictor)."""
import json
from pathlib import Path
import subprocess
import sys
import time


def main() -> int:
    started = time.monotonic()
    command = [sys.executable, "-m", "workers.runner", "--request", "/input/request.json",
               "--output", "/attempt/result.json", "--qualification"]
    result = subprocess.run(command, check=False)
    peak_file = Path("/sys/fs/cgroup/memory.peak")
    if not peak_file.is_file():
        raise RuntimeError("cgroup v2 memory.peak unavailable; do not invent peak memory measurement")
    metrics = {"command": command, "elapsed_seconds": time.monotonic() - started,
               "peak_memory_bytes": int(peak_file.read_text()), "exit_code": result.returncode}
    (Path("/attempt") / "measurements.json").write_text(json.dumps(metrics), encoding="utf-8")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
