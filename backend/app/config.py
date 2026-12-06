"""Load one local environment consistently for API, migrations, and both workers."""
import os
from pathlib import Path
from dotenv import load_dotenv


def load_environment():
    explicit = os.getenv('EPISTEME_ENV_FILE')
    root = Path(__file__).resolve().parents[2]
    path = Path(explicit).resolve() if explicit else next(
        (p for p in (root / '.env', root / 'backend' / '.env') if p.is_file()), None)
    if explicit and not path.is_file():
        raise RuntimeError('EPISTEME_ENV_FILE does not exist.')
    if path:
        # Explicit process/Compose/test variables always take precedence over a local file.
        load_dotenv(path, override=False)


load_environment()
