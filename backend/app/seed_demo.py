"""Create the documented local demo account if it does not already exist."""
import os
from sqlalchemy import select
from .db import SessionLocal
from .main import password_hasher
from .models import User

EMAIL = 'demo@example.org'
LEGACY_EMAIL = 'demo@episteme.local'
PASSWORD = os.getenv('DEMO_PASSWORD', '').strip()

def main():
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == EMAIL))
        if user:
            print(f'{EMAIL} already exists; no password was changed.')
            return
        legacy_user = db.scalar(select(User).where(User.email == LEGACY_EMAIL))
        if legacy_user:
            legacy_user.email = EMAIL
            db.commit()
            print(f'Updated the legacy demo email to {EMAIL}; the password was unchanged.')
            return
        if len(PASSWORD) < 12:
            raise RuntimeError('Set DEMO_PASSWORD to a unique password of at least 12 characters before creating the local demo account.')
        db.add(User(name='Demo Researcher', email=EMAIL, password_hash=password_hasher.hash(PASSWORD)))
        db.commit()
        print(f'Created {EMAIL}. Use the configured local demo password to sign in.')
    finally:
        db.close()

if __name__ == '__main__':
    main()
