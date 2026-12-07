"""Run the native Windows development stack against this project's Compose PostgreSQL.

No databases/volumes are deleted. No credentials are passed as command arguments or printed.
"""
import argparse
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen
import json

ROOT = Path(__file__).resolve().parents[1]


def available(port):
    with socket.socket() as probe:
        return probe.connect_ex(('127.0.0.1', port)) != 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path)
    parser.add_argument('--api-port', type=int, default=8001)
    parser.add_argument('--web-port', type=int, default=5173)
    parser.add_argument('--db-port', type=int, default=55432)
    parser.add_argument('--external-db', action='store_true', help='Use DATABASE_URL/POSTGRES settings without starting Compose db.')
    parser.add_argument('--demo', action='store_true', help='Use labeled demo fixtures for this run without editing the env file.')
    parser.add_argument('--demo-db',action='store_true',help='Use an isolated native loopback PostgreSQL cluster for synthetic local acceptance; leaves configured databases unchanged.')
    args = parser.parse_args()
    env_file = (args.env_file or next((p for p in (ROOT / 'backend' / '.env', ROOT / '.env') if p.exists()), ROOT / 'backend' / '.env')).resolve()
    if not env_file.is_file():
        parser.error('Create .env from .env.example, or supply --env-file backend/.env. Existing files are never overwritten.')
    for port in (args.api_port, args.web_port):
        if not available(port):
            parser.error(f'Port {port} is already in use. Stop only the previous EPISTEME process or choose another port. No process was stopped.')
    from dotenv import dotenv_values
    env = dict(os.environ)
    # The explicit env file is authoritative for local launch; flags select published dev ports.
    env.update({k: v for k, v in dotenv_values(env_file).items() if v is not None})
    if args.demo:
        env['AI_PROVIDER']='demo';env['AGENT_PROVIDER']='demo'
        print('Demo fixture provider enabled for this run. The env file is unchanged.',flush=True)
    env['EPISTEME_ENV_FILE'] = str(env_file)
    env['EPISTEME_API_TARGET'] = f'http://127.0.0.1:{args.api_port}'
    env.setdefault('CORS_ORIGINS', f'http://localhost:{args.web_port},http://127.0.0.1:{args.web_port}')
    demo_database=None
    if args.demo_db:
        if not args.demo:parser.error('--demo-db requires --demo so this isolated trust-authenticated loopback database is used only for synthetic local demonstration.')
        env['SESSION_COOKIE_NAME']='episteme_synthetic_demo_session'
        from app.local_demo_db import prepare_demo_database
        try:demo_database=prepare_demo_database(ROOT,env,args.db_port)
        except RuntimeError as exc:parser.error(str(exc))
    elif not args.external_db:
        if env.get('DATABASE_URL'):
            parser.error('DATABASE_URL is set. Use --external-db for that existing database, or remove that override to use Compose db.')
        env.update(POSTGRES_HOST='127.0.0.1', POSTGRES_PORT=str(args.db_port))
        env.setdefault('POSTGRES_DB', 'episteme'); env.setdefault('POSTGRES_USER', 'episteme')
        if not env.get('POSTGRES_PASSWORD'):
            parser.error('Set POSTGRES_PASSWORD in the env file before starting PostgreSQL.')
        command = ['docker', 'compose', '--env-file', str(env_file), 'up', '-d', '--wait', 'db']
        result = subprocess.run(command, cwd=ROOT, env=env)
        if result.returncode:
            parser.error('Could not start this project\'s PostgreSQL. Existing containers/volumes were preserved.')
    # Verify the database identity/authentication before migrations or any app process starts.
    os.environ.update(env)
    from app.db import engine
    from sqlalchemy import text
    try:
        with engine.connect() as connection:
            name, role = connection.execute(text('select current_database(), current_user')).one()
            print(f'PostgreSQL connected: database={name}, role={role}. Existing data retained.', flush=True)
    except Exception:
        parser.error('PostgreSQL connection failed. Check the selected env file and the existing database credentials; no data was reset.')
    from alembic import command
    from alembic.config import Config
    previous = Path.cwd()
    try:
        os.chdir(ROOT / 'backend')
        command.upgrade(Config('alembic.ini'), 'head')
    except Exception:
        parser.error('Database migration failed. Inspect migration configuration; no reset was attempted.')
    finally:
        os.chdir(previous)
    log_dir = ROOT / 'backend' / 'data' / 'local-logs'
    log_dir.mkdir(parents=True, exist_ok=True)
    children, handles = [], []
    def launch(name, command, cwd):
        handle = (log_dir / f'{name}.log').open('a', encoding='utf-8')
        handles.append(handle)
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=handle, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0)
        children.append((name, process)); return process
    try:
        api = launch('api', [sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', str(args.api_port)], ROOT / 'backend')
        for _ in range(80):
            if api.poll() is not None:
                raise RuntimeError('API exited; inspect backend/data/local-logs/api.log.')
            try:
                with urlopen(f'http://127.0.0.1:{args.api_port}/api/health', timeout=1) as response:
                    if json.load(response).get('service') == 'episteme-ai': break
            except Exception: pass
            time.sleep(.5)
        else:
            raise RuntimeError('API readiness timed out; inspect its local log.')
        launch('ingestion-worker', [sys.executable, '-m', 'app.worker'], ROOT / 'backend')
        launch('experiment-worker', [sys.executable, '-m', 'app.experiment_worker'], ROOT / 'backend')
        web_command=['node',str(ROOT/'node_modules'/'vite'/'bin'/'vite.js'),'--config',str(ROOT/'vite.config.ts'),'--host','127.0.0.1','--port',str(args.web_port),'--strictPort']
        # Separate demo ports were checked above; allow this explicit isolated instance alongside an existing project dev server.
        if args.demo_db:web_command.append('--bypass-lock')
        launch('web',web_command,ROOT)
        print(f'EPISTEME UI: http://127.0.0.1:{args.web_port}\nAPI: http://127.0.0.1:{args.api_port}\nLogs: backend/data/local-logs\nCtrl+C stops these app processes. Database files are retained.', flush=True)
        while True:
            for name, process in children:
                if process.poll() is not None:
                    raise RuntimeError(f'{name} exited; inspect backend/data/local-logs/{name}.log.')
            time.sleep(1)
    except KeyboardInterrupt:
        print('Stopping EPISTEME app processes; database remains running.', flush=True)
    finally:
        for _, process in reversed(children):
            if process.poll() is None: process.terminate()
        for _, process in children:
            try: process.wait(timeout=10)
            except subprocess.TimeoutExpired: process.kill()
        for handle in handles: handle.close()
        if demo_database and demo_database.poll() is None:
            demo_database.terminate()
            try:demo_database.wait(timeout=10)
            except subprocess.TimeoutExpired:demo_database.kill()


if __name__ == '__main__':
    main()
