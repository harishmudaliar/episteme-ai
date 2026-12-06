"""Fixed-host Crossref lookup; arbitrary paper URLs are stored, never fetched."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen
from urllib.error import HTTPError


def normalize_doi(value):
    value=unquote(value.strip())
    value=re.sub(r'^https?://(?:dx\.)?doi\.org/','',value,flags=re.I)
    value=re.sub(r'^doi:\s*','',value,flags=re.I).strip().lower()
    if not re.fullmatch(r'10\.\d{4,9}/[^\s?#]{1,450}',value):
        raise ValueError('Enter a DOI such as 10.1234/example or its doi.org link.')
    return value


class PlainText(HTMLParser):
    def __init__(self):super().__init__();self.parts=[]
    def handle_data(self,data):self.parts.append(data)


def lookup_doi(value):
    doi=normalize_doi(value)
    request=Request('https://api.crossref.org/works/'+quote(doi,safe=''),
                    headers={'User-Agent':'EPISTEME-AI/0.2 (research metadata lookup)','Accept':'application/json'})
    try:
        with urlopen(request,timeout=15) as response:metadata=json.loads(response.read(2_000_000))['message']
    except HTTPError as exc:
        if exc.code==404:raise ValueError('DOI not found in Crossref. Check it or add the paper manually.') from None
        raise ValueError('Crossref lookup is unavailable. Retry or enter metadata manually.') from None
    except Exception:
        raise ValueError('Could not reach Crossref. Retry or enter metadata manually.') from None
    abstract=PlainText();abstract.feed(str(metadata.get('abstract','')))
    dates=metadata.get('published',metadata.get('issued',{})).get('date-parts',[[]])[0]
    return {'doi':doi,'title':str((metadata.get('title') or [doi])[0])[:500],
            'authors':', '.join(' '.join(str(a.get(k,'')) for k in ('given','family')).strip() for a in metadata.get('author',[]))[:4000],
            'year':str(dates[0]) if dates else '', 'venue':str((metadata.get('container-title') or [''])[0])[:500],
            'url':'https://doi.org/'+doi,'abstract':' '.join(abstract.parts).strip()[:20000],
            'metadata_origin':'crossref','full_text_available':False,
            'availability':'abstract' if abstract.parts else 'metadata_only'}
