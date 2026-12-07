r"""Align this Compose database role with backend/.env without resetting any data.

Only for the local Compose cluster. psql's \password sends a SCRAM verifier,
not the plaintext password, to PostgreSQL. No secrets are printed or put in argv.
"""
import subprocess
from pathlib import Path
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
values = dotenv_values(root / 'backend/.env')
role = values.get('POSTGRES_USER', 'episteme')
database = values.get('POSTGRES_DB', 'episteme')
password = values.get('POSTGRES_PASSWORD')
if not password or '\n' in password or '\r' in password:
    raise SystemExit('Set a nonempty, single-line POSTGRES_PASSWORD in backend/.env.')
if not role.replace('_', '').isalnum():
    raise SystemExit('This local repair supports simple PostgreSQL role names only.')
command = ['docker', 'compose', '--env-file', 'backend/.env', 'exec', '-T', 'db',
           'psql', '-U', role, '-d', database, '-v', 'ON_ERROR_STOP=1',
           '-c', '\\password ' + role]
result = subprocess.run(command, cwd=root, input=password + '\n' + password + '\n',
                        text=True, capture_output=True)
if result.returncode:
    raise SystemExit('Local role password synchronization failed; no data reset was attempted.')
print('Local Compose role password synchronized with backend/.env. Database and upload volumes retained.')
