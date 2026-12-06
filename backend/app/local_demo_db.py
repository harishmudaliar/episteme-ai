"""Explicit disposable loopback PostgreSQL launcher; never resets an existing database."""
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time


def prepare_demo_database(root,env,port):
    from sqlalchemy import create_engine,text
    installed=shutil.which('postgres')
    candidates=sorted((Path(env.get('ProgramFiles','C:/Program Files'))/'PostgreSQL').glob('*/bin/postgres.exe'),reverse=True)
    binary=Path(installed) if installed else candidates[0] if candidates else None
    if not binary:raise RuntimeError('Native PostgreSQL was not found. Install PostgreSQL or use the normal Compose/external database launcher.')
    folder=(root/'backend/data/local-demo-pg').resolve()
    logs=(root/'backend/data/local-logs');logs.mkdir(parents=True,exist_ok=True)
    url=f'postgresql+psycopg://episteme_demo@127.0.0.1:{port}/postgres'
    with socket.socket() as probe:occupied=probe.connect_ex(('127.0.0.1',port))==0
    owned=None
    if not occupied:
        if not (folder/'PG_VERSION').is_file():
            if folder.exists() and any(folder.iterdir()):raise RuntimeError('Demo cluster directory is nonempty but incomplete; inspect it manually. No data was removed.')
            init=binary.with_name('initdb.exe' if os.name=='nt' else 'initdb')
            result=subprocess.run([str(init),'-D',str(folder),'-U','episteme_demo','--auth=trust','--encoding=UTF8','--locale=C'],capture_output=True,text=True,env=env)
            if result.returncode:raise RuntimeError('Isolated PostgreSQL initialization failed. Existing data was retained; inspect the native installation.')
        handle=(logs/'demo-postgres.log').open('a',encoding='utf-8')
        owned=subprocess.Popen([str(binary),'-D',str(folder),'-h','127.0.0.1','-p',str(port)],stdout=handle,stderr=subprocess.STDOUT,env=env,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        handle.close()
    engine=create_engine(url,connect_args={'connect_timeout':2})
    try:
        for _ in range(60):
            try:
                with engine.connect() as connection:
                    if connection.execute(text('select current_user')).scalar()!='episteme_demo':raise RuntimeError('Unexpected database role.')
                env['DATABASE_URL']=url
                print(f'Isolated synthetic-demo PostgreSQL ready on loopback port {port}. Original database settings are unchanged.',flush=True)
                return owned
            except Exception:
                if owned and owned.poll() is not None:break
                time.sleep(.5)
        raise RuntimeError('Could not connect to the isolated demo database. No existing service or credentials were changed.')
    finally:engine.dispose()
