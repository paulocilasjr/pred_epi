"""Report registry evidence; blocked predictors are never advertised as ready."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    registry = json.loads((ROOT / 'registry/tools.yaml').read_text(encoding='utf-8'))
    ready = 0
    for tool in registry['tools']:
        verified = tool['enabled'] and tool['status'] == 'ready' and bool(tool['last_smoke_test'])
        ready += int(verified)
        print(f"{tool['id']:24} {tool['status']:20} enabled={tool['enabled']}")
        for blocker in tool.get('blockers', []):
            print('  ' + blocker['detail'])
    print(f'Verified enabled tools: {ready}/{len(registry["tools"])}')
    print('Application health does not establish predictor readiness.')


if __name__ == '__main__':
    main()
