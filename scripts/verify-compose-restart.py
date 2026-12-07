"""Recheck only the disposable acceptance workspace across a service restart."""
import http.cookiejar
import json
from pathlib import Path
import subprocess
import time
from urllib.request import build_opener, HTTPCookieProcessor, Request

root = Path(__file__).resolve().parents[1]
account = json.loads((root / 'backend/data/team-demo-evidence/web-demo/account.json').read_text())
origin = 'http://127.0.0.1:4173'
opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
def get(route, payload=None):
    request = Request(origin + '/api' + route,
                      data=json.dumps(payload).encode() if payload else None,
                      headers={'Content-Type': 'application/json'})
    with opener.open(request, timeout=20) as response:
        return json.load(response)

get('/auth/signin', {'email': account['email'], 'password': account['password']})
base = '/workspaces/' + account['wid']
def snapshot():
    sources = get(base + '/sources')
    return {
        'workspace_id': account['wid'],
        'sources': sorted((s['id'], s['status'], s['fingerprint']) for s in sources),
        'entities': sorted(e['id'] for e in get(base + '/entities')),
        'edges': sorted(e['id'] for e in get(base + '/edges')),
        'conversation': get(base + '/chat/conversations/' + account['cid']),
        'runs': sorted((r['id'], r['status'], r['result']) for r in get(base + '/experiments/runs')),
    }
before = snapshot()
subprocess.run(['docker', 'compose', '--env-file', 'backend/.env', 'restart',
                'api', 'worker', 'experiment-worker'], cwd=root, check=True)
for _ in range(60):
    try:
        get('/health')
        session = get('/auth/session')
        break
    except Exception:
        time.sleep(1)
else:
    raise SystemExit('API/session did not recover after restart.')
after = snapshot()
assert before == after, 'Disposable workspace state changed across restart.'
result = {'status': 'passed', 'workspace_id': account['wid'],
          'source_count': len(after['sources']), 'entity_count': len(after['entities']),
          'edge_count': len(after['edges']), 'chat_messages': len(after['conversation']['messages']),
          'run_count': len(after['runs']), 'session_survived': True,
          'scope': 'Same authenticated HTTP session and saved records after API and both worker restarts.'}
destination = root / 'backend/data/team-demo-evidence/restart.json'
destination.write_text(json.dumps(result, indent=2))
print(json.dumps(result))
