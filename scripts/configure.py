"""Create local credentials without printing them or overwriting an existing setup."""
import json
import os
from pathlib import Path
import secrets

ROOT = Path(__file__).resolve().parents[1]


def main():
    destination = ROOT / '.env'
    if destination.exists():
        print('Existing .env preserved. Review credentials locally; no changes made.')
        return
    database_password = secrets.token_hex(32)
    token = secrets.token_urlsafe(48)
    content = f'POSTGRES_PASSWORD={database_password}\nPRED_EPI_TOKENS=\'{json.dumps({"local": token})}\'\n'
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
        stream.write(content)
    print('Created ignored .env. Read the local account token there and enter it in the browser.')
    print('On Windows, restrict .env ACLs to your account; POSIX mode bits do not enforce Windows ACLs.')


if __name__ == '__main__':
    main()
