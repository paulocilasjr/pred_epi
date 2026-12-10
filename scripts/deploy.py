"""Cross-platform entrypoints used by Make; subprocess failures remain failures."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.registry import load_registry  # noqa: E402  (stdlib-only validator of readiness evidence)


def run(*argv):
    subprocess.run(argv, cwd=ROOT, check=True)


def enabled_workers():
    """Worker services for registry-enabled tools. Refuse unless readiness evidence validates
    and every enabled tool has a declared sandboxed worker service; never create unconsumable jobs."""
    registry = load_registry(ROOT / 'registry/tools.yaml')   # raises on enabled tools lacking evidence/licensing
    enabled = [tool['id'] for tool in registry['tools'] if tool['enabled']]
    overlay = ROOT / 'compose.predictors.yaml'
    declared = set(re.findall(r'^  worker-([a-z0-9_]+):', overlay.read_text(encoding='utf-8'), re.M)) if overlay.exists() else set()
    missing = sorted(set(enabled) - declared)
    if missing:
        raise RuntimeError('Enabled predictors have no sandboxed worker service in compose.predictors.yaml: ' + ', '.join(missing))
    env = {}
    dotenv = ROOT / '.env'
    if dotenv.exists():
        env = dict(line.split('=', 1) for line in dotenv.read_text(encoding='utf-8').splitlines() if '=' in line and not line.startswith('#'))
    needed = {'bepipred3': ['PRED_EPI_BEPIPRED3_IMAGE']}
    absent = [name for tool in enabled for name in needed.get(tool, []) if not (os.environ.get(name) or env.get(name))]
    if absent:
        raise RuntimeError('Set in .env or the environment before deploying enabled predictors: ' + ', '.join(sorted(set(absent))))
    return [f'worker-{tool}' for tool in enabled]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['build', 'up', 'down', 'test'])
    args = parser.parse_args()
    workers = []
    files = ['-f', 'compose.yaml']
    if args.command in {'build', 'up'}:
        run(sys.executable, str(ROOT / 'scripts/doctor.py'))
        workers = enabled_workers()
        if workers:
            files += ['-f', 'compose.predictors.yaml', '--profile', 'predictors']
    if args.command == 'build':
        run('docker', 'compose', *files, 'build')
        if workers:
            run('docker', 'compose', *files, 'build', *workers)
    elif args.command == 'up':
        run('docker', 'compose', *files, 'up', '-d', '--wait', '--wait-timeout', '120')
        if workers:
            run('docker', 'compose', *files, 'up', '-d', '--wait', '--wait-timeout', '600', *workers)
        print('Platform started at http://127.0.0.1:8080. Enabled predictor workers: ' + (', '.join(workers) or 'none'))
    elif args.command == 'down':
        run('docker', 'compose', '-f', 'compose.yaml', '-f', 'compose.predictors.yaml', '--profile', 'predictors', 'down')
        print('Stopped; named database, broker and job volumes retained.')
    else:
        run('docker', 'build', '-f', str(ROOT / 'scripts/Dockerfile.test'), '-t', 'pred-epi-platform-test', str(ROOT))
        run('docker', 'run', '--rm', '--network', 'none', '--cpus', '2', '--memory', '1g', 'pred-epi-platform-test')
        run('docker', 'build', '-f', str(ROOT / 'frontend/Dockerfile.verify'), '-t', 'pred-epi-frontend-verify', str(ROOT / 'frontend'))
        run('docker', 'run', '--rm', '--network', 'none', '--cpus', '2', '--memory', '1g', 'pred-epi-frontend-verify')
        print('Inspect skipped integration tests: skipped real-service/inference gates are NOT passes.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)
