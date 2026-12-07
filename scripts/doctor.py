"""Non-mutating capacity and readiness preflight; heavy ML readiness is separate."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    try:
        subprocess.run(['docker', 'compose', 'version'], check=True)
        result = subprocess.run(['docker', 'info', '--format', '{{json .}}'], check=True, capture_output=True, text=True)
        info = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        print(f'Docker/Compose unavailable: {type(error).__name__}')
        return 1
    ram = info['MemTotal'] / 1024**3
    print(f'Docker: {info["OSType"]}/{info["Architecture"]}, {info["NCPU"]} CPUs, {ram:.2f} GiB RAM')
    print(f'Project disk free: {shutil.disk_usage(ROOT).free / 1024**3:.2f} GiB (Docker VM storage may differ)')
    print('GPU: unverified. GPU overlay is disabled; no CPU support is inferred for GPU-only tools.')
    print('Heavy-predictor planning estimate: 32-64 GiB RAM, 100-200 GiB SSD; not measured requirements.')
    if ram < 32:
        print('CAPACITY BLOCKER: heavyweight inference/builds need individual measurement and approval; host settings unchanged.')
    registry = json.loads((ROOT / 'registry/tools.yaml').read_text(encoding='utf-8'))
    print(f'Registry methods: {len(registry["tools"])}; verified enabled: {sum(t["enabled"] and t["status"] == "ready" for t in registry["tools"])}')
    print('Run python scripts/status.py for per-tool licenses/artifact blockers.')
    if info['OSType'] != 'linux' or ram < 3:
        print('Platform requires Linux containers and at least 3 GiB RAM for platform-only services.')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
