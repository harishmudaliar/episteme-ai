"""Shared server-only JSON transport for research chat and paper workflows."""
import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def generate_json(system, payload, schema=None):
    if os.getenv('AI_PROVIDER','demo').strip().lower() != 'mistral' or not os.getenv('AI_API_KEY'):
        raise ValueError('Configure AI_PROVIDER=mistral, AI_MODEL and AI_API_KEY on the server, or choose demo.')
    if schema:
        system += '\nReturn a JSON object matching this JSON Schema:\n' + json.dumps(schema)
    request = Request('https://api.mistral.ai/v1/chat/completions',
        data=json.dumps({'model':os.getenv('AI_MODEL','mistral-small-2603'),
            'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(payload)}],
            'response_format':{'type':'json_object'},'max_tokens':6000}).encode(),
        headers={'Authorization':'Bearer '+os.environ['AI_API_KEY'],'Content-Type':'application/json'})
    try:
        with urlopen(request,timeout=65) as response:
            result=json.loads(json.loads(response.read(2_000_000))['choices'][0]['message']['content'])
        if not isinstance(result,dict):raise ValueError()
        return result
    except HTTPError as exc:
        if exc.code==402:raise ValueError('Mistral returned HTTP 402. Check provider credits or billing, then retry.') from None
        if exc.code in (401,403):raise ValueError('Mistral rejected the server credentials. Check AI_API_KEY and model access.') from None
        if exc.code==429:raise ValueError('Mistral is rate limited. Wait briefly and retry.') from None
        raise ValueError(f'Mistral returned HTTP {exc.code}. Retry later or check server configuration.') from None
    except Exception:
        raise ValueError('Mistral could not complete this request. Check server configuration or retry later.') from None
