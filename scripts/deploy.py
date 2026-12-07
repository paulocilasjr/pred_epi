"""Cross-platform entrypoints used by Make; subprocess failures remain failures."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*argv):
    subprocess.run(argv, cwd=ROOT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['build', 'up', 'down', 'test'])
    args = parser.parse_args()
    if args.command in {'build', 'up'}:
        run(sys.executable, str(ROOT / 'scripts/doctor.py'))
        registry = json.loads((ROOT / 'registry/tools.yaml').read_text(encoding='utf-8'))
        if any(tool['enabled'] for tool in registry['tools']):
            raise RuntimeError('A predictor was enabled but no audited Compose consumer/attempt-isolation bridge is installed. Refusing to create unconsumable jobs.')
    if args.command == 'build':
        run('docker', 'compose', 'build')
    elif args.command == 'up':
        run('docker', 'compose', 'up', '-d', '--wait', '--wait-timeout', '120')
        print('Platform started at http://127.0.0.1:8080. Predictor readiness remains separate.')
    elif args.command == 'down':
        run('docker', 'compose', 'down')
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
