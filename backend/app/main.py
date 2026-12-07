import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError, VerificationError
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response, UploadFile, File, Form
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy import select, delete, or_, func, cast, String
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from .db import get_db
from .models import Activity, AgentReview, DatasetVersion, Edge, EdgeProposal, Entity, ExperimentFailure, ExperimentPlan, ExperimentPlanDecision, ExperimentRun, ExperimentSpecialistRun, Job, LoginSession, Membership, Memory, ProposalDecision, ReportSnapshot, SavedGraphView, Source, SourcePassage, User, Workspace
from .schemas import ClusteringConfiguration, EdgeIn, EdgeUpdate, EntityIn, EntityUpdate, ExperimentPlanDecisionIn, ExperimentPlanEditIn, ExperimentPlanProposalIn, ExperimentWhatIfIn, MemberIn, ProposalDecisionIn, ReportOptionsIn, SignInIn, SignUpIn, SourceUpdate, WhatIfIn, WorkspaceIn
from .workflows import InvalidAgentOutput, ProviderConfigurationError, get_provider, review_workspace
from .experiment_planner import DEMO_DATASET, TEMPLATE_ID, TEMPLATE_VERSION, propose_clustering
from .experiment_specialists import comparison_result
from .reporting import build_report_markdown
from pathlib import Path
from urllib.parse import urlsplit
import re
import uuid

app = FastAPI(title='EPISTEME AI ResearchGraph API', version='0.2.0')
app.add_middleware(CORSMiddleware, allow_origins=[origin.strip() for origin in os.getenv('CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173').split(',') if origin.strip()], allow_credentials=True, allow_methods=['GET','POST','PATCH','PUT','DELETE','OPTIONS'], allow_headers=['Content-Type', 'X-CSRF-Token'])
password_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16, type=Type.ID)
SESSION_COOKIE = os.getenv('SESSION_COOKIE_NAME','episteme_session')
SESSION_TTL = timedelta(days=14)
COOKIE_SECURE = os.getenv('COOKIE_SECURE', 'false').lower() == 'true'
ATTEMPT_LIMIT = 8
ATTEMPT_WINDOW_SECONDS = 15 * 60
_auth_attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_attempt_lock = threading.Lock()


@app.exception_handler(OperationalError)
async def database_unavailable(_request: Request, _exc: OperationalError):
    return JSONResponse(status_code=503, content={'detail': 'Database unavailable. Check the server database configuration and migrations.'})


@dataclass
class Principal:
    user: User
    session: LoginSession
    @property
    def id(self): return self.user.id
    @property
    def email(self): return self.user.email
    @property
    def name(self): return self.user.name


@app.exception_handler(RequestValidationError)
async def sanitized_validation_errors(_request: Request, exc: RequestValidationError):
    # Pydantic errors include submitted `input`, which may contain a password. Never echo it.
    errors = [{'loc': list(error.get('loc', ())), 'msg': error.get('msg', 'Invalid value'), 'type': error.get('type', 'value_error')} for error in exc.errors()]
    return JSONResponse(status_code=422, content={'detail': errors})


def normalized_email(value: str) -> str:
    return value.strip().lower()


def digest(value: str) -> str:
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def verify_password(user: User, candidate: str) -> bool:
    stored = user.password_hash
    if stored.startswith('$argon2id$'):
        try:
            return password_hasher.verify(stored, candidate)
        except (InvalidHashError, VerifyMismatchError, VerificationError):
            return False
    # Upgrade credentials created by the previous local prototype after one successful sign-in.
    try:
        salt, expected = stored.split('$', 1)
        actual = hashlib.pbkdf2_hmac('sha256', candidate.encode(), bytes.fromhex(salt), 210000).hex()
        if hmac.compare_digest(actual, expected):
            user.password_hash = password_hasher.hash(candidate)
            return True
    except (ValueError, TypeError):
        pass
    return False


def set_session_cookie(response: Response, request: Request, raw_token: str):
    response.set_cookie(SESSION_COOKIE, raw_token, max_age=int(SESSION_TTL.total_seconds()), httponly=True, secure=COOKIE_SECURE or request.url.scheme == 'https', samesite='lax', path='/')


def clear_session_cookie(response: Response, request: Request | None = None):
    response.delete_cookie(SESSION_COOKIE, path='/', httponly=True, secure=COOKIE_SECURE or bool(request and request.url.scheme == 'https'), samesite='lax')


def reject_session(request: Request, response: Response, detail: str):
    # Headers set on an injected Response are discarded when HTTPException is raised.
    # Forward the deletion header on the exception response itself.
    clear_session_cookie(response, request)
    raise HTTPException(401, detail, headers={'Set-Cookie': response.headers['set-cookie'], 'Cache-Control': 'no-store'})


def create_session(user: User, db: Session, response: Response, request: Request):
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(LoginSession(token_hash=digest(raw_token), user_id=user.id, csrf_token=csrf_token, expires_at=now + SESSION_TTL, created_at=now, last_seen_at=now))
    db.commit()
    set_session_cookie(response, request, raw_token)
    return csrf_token


def record_auth_failure(request: Request, email: str):
    key = (request.client.host if request.client else 'unknown', email)
    now = time.monotonic()
    with _attempt_lock:
        for stale_key, stale_attempts in list(_auth_attempts.items()):
            while stale_attempts and now - stale_attempts[0] > ATTEMPT_WINDOW_SECONDS:
                stale_attempts.popleft()
            if not stale_attempts:
                _auth_attempts.pop(stale_key, None)
        attempts = _auth_attempts[key]
        while attempts and now - attempts[0] > ATTEMPT_WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= ATTEMPT_LIMIT:
            raise HTTPException(429, 'Too many sign-in attempts. Try again later.')
        attempts.append(now)


def clear_auth_failures(request: Request, email: str):
    key = (request.client.host if request.client else 'unknown', email)
    with _attempt_lock:
        _auth_attempts.pop(key, None)


def current(request: Request, response: Response, db: Session = Depends(get_db)) -> Principal:
    raw_token = request.cookies.get(SESSION_COOKIE)
    if not raw_token:
        raise HTTPException(401, 'Sign in required')
    session = db.get(LoginSession, digest(raw_token))
    if not session:
        reject_session(request, response, 'Sign in required')
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        db.delete(session)
        db.commit()
        reject_session(request, response, 'Session expired. Sign in again.')
    if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
        supplied_csrf = request.headers.get('x-csrf-token', '')
        if not supplied_csrf or not secrets.compare_digest(supplied_csrf, session.csrf_token):
            raise HTTPException(403, 'Request verification failed. Refresh and try again.')
    user = db.get(User, session.user_id)
    if not user:
        db.delete(session)
        db.commit()
        reject_session(request, response, 'Sign in required')
    session.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return Principal(user=user, session=session)


def workspace_access(wid: str, principal: Principal, db: Session, write: bool = False, owner: bool = False) -> tuple[Workspace, Membership]:
    workspace = db.get(Workspace, wid)
    membership = db.scalar(select(Membership).where(Membership.workspace_id == wid, Membership.user_id == principal.id))
    if not workspace or not membership:
        raise HTTPException(404, 'Workspace not found')
    if owner and membership.role != 'owner':
        raise HTTPException(403, 'Workspace owner permission required')
    if write and membership.role not in {'owner', 'editor'}:
        raise HTTPException(403, 'Editor permission required')
    return workspace, membership


def ent_out(entity: Entity):
    position = {'x': entity.position_x, 'y': entity.position_y} if entity.position_x is not None and entity.position_y is not None else None
    return {'id': entity.id, 'type': entity.type, 'title': entity.title, 'content': entity.content, 'metadata': entity.metadata_json, 'position': position, 'created_at': entity.created_at.isoformat()}


def user_out(user: User):
    return {'id': user.id, 'name': user.name, 'email': user.email}


@app.get('/api/health')
def health(db: Session = Depends(get_db)):
    # A process-only response hid the exact production failure: the function
    # could serve health while every authenticated operation failed on DB I/O.
    db.execute(select(1))
    return {'status': 'ok', 'service': 'episteme-ai', 'database': 'connected'}


@app.post('/api/auth/signup', status_code=201)
def signup(data: SignUpIn, db: Session = Depends(get_db)):
    email = normalized_email(str(data.email))
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, 'An account with this email already exists.')
    user = User(name=data.name.strip(), email=email, password_hash=password_hasher.hash(data.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'An account with this email already exists.')
    return {'message': 'Account created. Please sign in.', 'user': user_out(user)}


@app.post('/api/auth/signin')
def signin(data: SignInIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = normalized_email(str(data.email))
    record_auth_failure(request, email)
    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(user, data.password) if user else False
    if not valid:
        raise HTTPException(401, 'Invalid email or password.')
    clear_auth_failures(request, email)
    csrf_token = create_session(user, db, response, request)
    return {'user': user_out(user), 'csrf_token': csrf_token}


@app.get('/api/auth/session')
def current_session(response: Response, principal: Principal = Depends(current)):
    response.headers['Cache-Control'] = 'no-store'
    return {'user': user_out(principal.user), 'csrf_token': principal.session.csrf_token, 'expires_at': principal.session.expires_at.isoformat()}


@app.post('/api/auth/signout', status_code=204)
def signout(request: Request, response: Response, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    db.delete(principal.session)
    db.commit()
    clear_session_cookie(response, request)
    response.status_code = 204
    return response


@app.get('/api/workspaces')
def workspaces(principal: Principal = Depends(current), db: Session = Depends(get_db)):
    rows = db.execute(select(Workspace, Membership.role).join(Membership).where(Membership.user_id == principal.id).order_by(Workspace.created_at.desc())).all()
    return [{'id': workspace.id, 'name': workspace.name, 'role': role} for workspace, role in rows]


@app.post('/api/workspaces', status_code=201)
def create_workspace(data: WorkspaceIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    name = data.name.strip()
    if not name:
        raise HTTPException(422, 'Workspace name is required.')
    workspace = Workspace(name=name, owner_id=principal.id)
    db.add(workspace)
    db.flush()
    db.add(Membership(workspace_id=workspace.id, user_id=principal.id, role='owner'))
    db.add(Activity(workspace_id=workspace.id, actor_id=principal.id, action='Workspace created', detail=workspace.name))
    db.commit()
    return {'id': workspace.id, 'name': workspace.name, 'role': 'owner'}


@app.patch('/api/workspaces/{wid}')
def rename_workspace(wid: str, data: WorkspaceIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace, _ = workspace_access(wid, principal, db, owner=True)
    name = data.name.strip()
    if not name:
        raise HTTPException(422, 'Workspace name is required.')
    workspace.name = name
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Workspace renamed', detail=name))
    db.commit()
    return {'id': workspace.id, 'name': workspace.name, 'role': 'owner'}


@app.get('/api/workspaces/{wid}/members')
def list_members(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    rows = db.execute(select(User.id, User.name, User.email, Membership.role).join(Membership, Membership.user_id == User.id).where(Membership.workspace_id == wid).order_by(Membership.role, User.name)).all()
    return [{'id': uid, 'name': name, 'email': email, 'role': role} for uid, name, email, role in rows]


@app.post('/api/workspaces/{wid}/members', status_code=201)
def invite_member(wid: str, data: MemberIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, owner=True)
    email = normalized_email(str(data.email))
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        raise HTTPException(404, 'No existing account uses that email. Ask them to sign up first.')
    if db.scalar(select(Membership.id).where(Membership.workspace_id == wid, Membership.user_id == user.id)):
        raise HTTPException(409, 'That account is already a workspace member.')
    db.add(Membership(workspace_id=wid, user_id=user.id, role=data.role))
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Workspace member added', detail=f'{user.email} · {data.role}'))
    db.commit()
    return {'id': user.id, 'name': user.name, 'email': user.email, 'role': data.role}


@app.delete('/api/workspaces/{wid}/members/{user_id}', status_code=204)
def remove_member(wid: str, user_id: str, response: Response, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace, _ = workspace_access(wid, principal, db, owner=True)
    member = db.scalar(select(Membership).where(Membership.workspace_id == wid, Membership.user_id == user_id))
    if not member:
        raise HTTPException(404, 'Workspace member not found')
    if member.role == 'owner' or user_id == workspace.owner_id:
        raise HTTPException(409, 'The workspace owner cannot be removed.')
    user = db.get(User, user_id)
    db.delete(member)
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Workspace member removed', detail=user.email if user else user_id))
    db.commit()
    response.status_code = 204
    return response


@app.get('/api/workspaces/{wid}/entities')
def entities(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return [ent_out(e) for e in db.scalars(select(Entity).where(Entity.workspace_id == wid).order_by(Entity.created_at)).all()]


SOURCE_PDF_MAX=20*1024*1024
SOURCE_CSV_MAX=8*1024*1024

def source_public(source: Source, entity: Entity, matched: list[dict] | None = None):
    return {'id':source.id,'workspace_id':source.workspace_id,'entity_id':entity.id,'title':entity.title,'kind':source.kind,'type':entity.type,'status':source.status,'url':source.url,'doi':source.doi,'authors':source.authors,'year':source.year,'venue':source.venue,'notes':source.notes,'tags':source.tags or [],'original_name':source.original_name,'has_file':bool(source.storage_path),'error':source.error,'fingerprint':source.fingerprint or None,'abstract':source.abstract,'metadata_origin':source.metadata_origin,'ingestion_progress':source.ingestion_progress,'text_availability':('full_text' if source.kind=='pdf' and source.status=='ready' else 'abstract' if source.abstract else 'metadata_only'),'created_at':source.created_at.isoformat(),'matched_passages':matched or []}

def validate_reference_url(value: str) -> str:
    url=value.strip()
    parts=urlsplit(url)
    if len(url)>2000 or parts.scheme not in ('http','https') or not parts.hostname:
        raise HTTPException(422,'Enter a valid http or https reference URL.')
    return url

@app.post('/api/workspaces/{wid}/sources')
async def add_source(wid: str, source_type: str = Form(...), title: str = Form(''), authors: str = Form(''), year: str = Form(''), venue: str = Form(''), doi: str = Form(''), url: str = Form(''), notes: str = Form(''), tags: str = Form(''), abstract: str = Form(''), upload: UploadFile | None = File(default=None), principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid,principal,db,write=True)
    if source_type not in {'pdf','paper','webpage','repository','csv'}:
        raise HTTPException(422,'Choose a PDF, paper reference, webpage, repository, or CSV dataset.')
    if len(title.strip())>500 or len(authors)>4000 or len(venue)>500 or len(year)>20 or len(notes)>20000 or len(abstract)>20000:
        raise HTTPException(422,'Source metadata exceeds the supported length.')
    clean_title=title.strip()
    clean_doi=doi.strip()
    if clean_doi.lower().startswith('https://doi.org/'):clean_doi=clean_doi[16:]
    if clean_doi.lower().startswith('http://doi.org/'):clean_doi=clean_doi[15:]
    from .paper_api import duplicate_for, register_identity, save_abstract
    from .paper_metadata import normalize_doi
    if clean_doi and source_type in ('pdf','paper'):
        try:clean_doi=normalize_doi(clean_doi)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
    clean_url=validate_reference_url(url) if url.strip() else ''
    if source_type in ('webpage','repository') and not clean_url:
        raise HTTPException(422,'Add a webpage or repository URL.')
    file_bytes=b''; original_name=''; mime=''
    if source_type in ('pdf','csv'):
        if upload is None:raise HTTPException(422,'Select a PDF or CSV file.')
        original_name=(upload.filename or '').replace('\\','/').split('/')[-1][:500]
        suffix=Path(original_name).suffix.lower()
        expected='.pdf' if source_type=='pdf' else '.csv'
        max_size=SOURCE_PDF_MAX if source_type=='pdf' else SOURCE_CSV_MAX
        if suffix!=expected:raise HTTPException(415,f'This source type requires a {expected} file.')
        file_bytes=await upload.read(max_size+1)
        if len(file_bytes)>max_size:raise HTTPException(413,f'File exceeds the {max_size//(1024*1024)} MB limit.')
        if source_type=='pdf' and not file_bytes.startswith(b'%PDF-'):raise HTTPException(415,'The selected file is not a readable PDF.')
        if source_type=='csv':
            try:file_bytes.decode('utf-8-sig')
            except UnicodeDecodeError:raise HTTPException(415,'CSV files must use UTF-8 encoding.')
        mime=upload.content_type or ('application/pdf' if source_type=='pdf' else 'text/csv')
    upload_fingerprint=hashlib.sha256(file_bytes).hexdigest() if source_type=='pdf' and file_bytes else ''
    if source_type in ('pdf','paper'):
        db.scalar(select(Workspace).where(Workspace.id==wid).with_for_update())
        duplicate=duplicate_for(db,wid,clean_doi,upload_fingerprint)
        if duplicate:return {**source_public(duplicate,db.get(Entity,duplicate.entity_id)),'duplicate':True}
    if not clean_title:
        clean_title=Path(original_name).stem if original_name else clean_doi or clean_url or 'Untitled source'
    entity_type='paper' if source_type in ('pdf','paper') else 'dataset' if source_type=='csv' else 'webpage' if source_type=='webpage' else 'code'
    count=db.scalar(select(func.count(Entity.id)).where(Entity.workspace_id==wid)) or 0
    entity=Entity(workspace_id=wid,type=entity_type,title=clean_title,content=notes.strip()[:4000],metadata_json={'source':True},position_x=80+(count%3)*250,position_y=60+(count//3)*170)
    db.add(entity);db.flush()
    source_id=str(uuid.uuid4())
    storage_path=''
    if file_bytes:
        root=Path(os.getenv('SOURCE_STORAGE_DIR','./data/sources')).resolve()
        folder=root/wid/source_id;folder.mkdir(parents=True,exist_ok=True)
        stored=folder/('source.pdf' if source_type=='pdf' else 'dataset.csv')
        stored.write_bytes(file_bytes);storage_path=str(stored)
    fingerprint=hashlib.sha256(file_bytes).hexdigest() if file_bytes else ''
    clean_tags=list(dict.fromkeys(t.strip()[:50] for t in tags.split(',') if t.strip()))[:30]
    source=Source(id=source_id,workspace_id=wid,entity_id=entity.id,kind=source_type,status='queued',url=clean_url,doi=clean_doi,authors=authors.strip(),year=year.strip(),venue=venue.strip(),notes=notes.strip(),tags=clean_tags,original_name=original_name,storage_path=storage_path,mime_type=mime,fingerprint=fingerprint)
    db.add(source);db.flush()
    if source_type in ('pdf','paper'):
        register_identity(db,source)
        if abstract.strip():save_abstract(db,source,abstract)
    job=Job(workspace_id=wid,kind='ingest_source',payload={'source_id':source.id,'fingerprint':source.fingerprint,'storage_path':source.storage_path,'original_name':source.original_name,'version':1 if source_type=='csv' else None})
    db.add(job);db.add(Activity(workspace_id=wid,actor_id=principal.id,action='Source added',detail=entity.title,object_type='source',object_id=source.id))
    if entity_type=='dataset':
        questions=db.scalars(select(Entity).where(Entity.workspace_id==wid,Entity.type=='question')).all()
        for question in questions:db.add(Edge(workspace_id=wid,source_id=question.id,target_id=entity.id,relation='grounded_by'))
    try:db.commit()
    except IntegrityError:
        db.rollback();duplicate=duplicate_for(db,wid,clean_doi,upload_fingerprint)
        if duplicate:return {**source_public(duplicate,db.get(Entity,duplicate.entity_id)),'duplicate':True}
        raise HTTPException(409,'This source was added concurrently. Refresh and open the existing paper.')
    return source_public(source,entity)

@app.get('/api/workspaces/{wid}/sources')
def list_sources(wid: str, q: str = '', kind: str = '', status: str = '', principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid,principal,db)
    statement=select(Source,Entity).join(Entity,Entity.id==Source.entity_id).where(Source.workspace_id==wid)
    if kind:statement=statement.where(Source.kind==kind)
    if status:statement=statement.where(Source.status==status)
    if q.strip():
        pattern=f'%{q.strip()[:120]}%'
        passage_sources=select(SourcePassage.source_id).where(SourcePassage.text.ilike(pattern))
        statement=statement.where(or_(Entity.title.ilike(pattern),Entity.content.ilike(pattern),Source.url.ilike(pattern),Source.doi.ilike(pattern),Source.authors.ilike(pattern),Source.notes.ilike(pattern),Source.id.in_(passage_sources)))
    rows=db.execute(statement.order_by(Source.created_at.desc()).limit(100)).all()
    result=[]
    for source,entity in rows:
        matches=[]
        if q.strip():
            match_rows=db.execute(select(SourcePassage.page_number,SourcePassage.text).where(SourcePassage.source_id==source.id,SourcePassage.text.ilike(f'%{q.strip()[:120]}%')).limit(5)).all()
            matches=[{'page':page,'excerpt':text[:420]} for page,text in match_rows]
        item=source_public(source,entity,matches)
        item['passage_count']=db.scalar(select(func.count(SourcePassage.id)).where(SourcePassage.source_id==source.id)) or 0
        result.append(item)
    return result

@app.get('/api/workspaces/{wid}/sources/{source_id}')
def get_source(wid: str,source_id: str,q: str='',principal: Principal = Depends(current),db: Session = Depends(get_db)):
    workspace_access(wid,principal,db)
    source=db.scalar(select(Source).where(Source.id==source_id,Source.workspace_id==wid))
    if not source:raise HTTPException(404,'Source not found')
    entity=db.get(Entity,source.entity_id)
    query=select(SourcePassage).where(SourcePassage.source_id==source.id)
    if q.strip():query=query.where(SourcePassage.text.ilike(f'%{q.strip()[:120]}%'))
    passages=db.scalars(query.order_by(SourcePassage.page_number,SourcePassage.ordinal).limit(200)).all()
    version=db.scalar(select(DatasetVersion).where(DatasetVersion.source_id==source.id).order_by(DatasetVersion.version.desc()))
    result=source_public(source,entity)
    result['passages']=[{'id':p.id,'page':None if p.section=='Abstract' else p.page_number,'section':p.section,'text':p.text} for p in passages]
    result['dataset_version']=({'id':version.id,'version':version.version,'fingerprint':version.fingerprint,'columns':version.columns,'preview':version.preview,'row_count':version.row_count} if version else None)
    return result

@app.patch('/api/workspaces/{wid}/sources/{source_id}')
def update_source(wid: str,source_id: str,data: SourceUpdate,principal: Principal = Depends(current),db: Session = Depends(get_db)):
    workspace_access(wid,principal,db,write=True)
    source=db.scalar(select(Source).where(Source.id==source_id,Source.workspace_id==wid))
    if not source:raise HTTPException(404,'Source not found')
    entity=db.get(Entity,source.entity_id)
    values=data.model_dump(exclude_unset=True)
    for name in ('title','authors','year','venue','doi','url','notes','tags'):
        if name not in values:continue
        value=values[name]
        if name=='title':entity.title=value
        elif name=='doi' and value:
            source.doi=value.removeprefix('https://doi.org/').removeprefix('http://doi.org/')
        elif name=='url' and value:source.url=validate_reference_url(value)
        else:setattr(source,name,value)
    entity.content=source.notes[:4000]
    source.updated_at=datetime.now(timezone.utc)
    db.add(Activity(workspace_id=wid,actor_id=principal.id,action='Source metadata updated',detail=entity.title,object_type='source',object_id=source.id));db.commit()
    return source_public(source,entity)

@app.post('/api/workspaces/{wid}/sources/{source_id}/retry')
def retry_source(wid: str,source_id: str,principal: Principal = Depends(current),db: Session = Depends(get_db)):
    workspace_access(wid,principal,db,write=True)
    source=db.scalar(select(Source).where(Source.id==source_id,Source.workspace_id==wid))
    if not source:raise HTTPException(404,'Source not found')
    if source.status!='failed':raise HTTPException(409,'Only failed ingestion jobs can be retried.')
    source.status='queued';source.error='';source.updated_at=datetime.now(timezone.utc)
    job=Job(workspace_id=wid,kind='ingest_source',payload={'source_id':source.id})
    db.add(job);db.add(Activity(workspace_id=wid,actor_id=principal.id,action='Source ingestion retried',detail=source.id,object_type='source',object_id=source.id));db.commit()
    return {'id':job.id,'status':job.status}

@app.get('/api/workspaces/{wid}/sources/{source_id}/file')
def source_file(wid: str,source_id: str,principal: Principal = Depends(current),db: Session = Depends(get_db)):
    workspace_access(wid,principal,db)
    source=db.scalar(select(Source).where(Source.id==source_id,Source.workspace_id==wid))
    if not source or not source.storage_path or not Path(source.storage_path).is_file():raise HTTPException(404,'Original source file is unavailable.')
    return FileResponse(source.storage_path,filename=source.original_name,media_type=source.mime_type or 'application/octet-stream')


@app.get('/api/workspaces/{wid}/edges')
def edges(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return [{'id': e.id, 'source_id': e.source_id, 'target_id': e.target_id, 'relation': e.relation,'evidence':safe_edge_evidence(db,wid,e.evidence_json)} for e in db.scalars(select(Edge).where(Edge.workspace_id == wid)).all()]


@app.post('/api/workspaces/{wid}/entities')
def add_entity(wid: str, data: EntityIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    entity = Entity(workspace_id=wid, type=data.type, title=data.title.strip(), content=data.content.strip(), metadata_json={}, position_x=data.position.x if data.position else None, position_y=data.position.y if data.position else None)
    if not entity.title:
        raise HTTPException(422, 'A title is required.')
    db.add(entity); db.flush()
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action=f'{data.type.title()} added', detail=entity.title))
    if data.type == 'question':
        for source in db.scalars(select(Entity).where(Entity.workspace_id == wid, Entity.type.in_(['paper', 'dataset']))).all():
            db.add(Edge(workspace_id=wid, source_id=entity.id, target_id=source.id, relation='grounded_by'))
    if data.type in ('paper', 'dataset'):
        for question in db.scalars(select(Entity).where(Entity.workspace_id == wid, Entity.type == 'question')).all():
            db.add(Edge(workspace_id=wid, source_id=question.id, target_id=entity.id, relation='grounded_by'))
    db.commit()
    return ent_out(entity)


@app.patch('/api/workspaces/{wid}/entities/{entity_id}')
def update_entity(wid: str, entity_id: str, data: EntityUpdate, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    entity = db.get(Entity, entity_id)
    if not entity or entity.workspace_id != wid:
        raise HTTPException(404, 'Graph node not found')
    values = data.model_dump(exclude_unset=True)
    for field in ('type', 'title', 'content'):
        if field in values and values[field] is not None:
            setattr(entity, field, values[field].strip() if isinstance(values[field], str) else values[field])
    if 'position' in values:
        if values['position'] is None:
            raise HTTPException(422, 'A graph position requires both x and y coordinates.')
        entity.position_x = values['position']['x']; entity.position_y = values['position']['y']
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Graph node updated', detail=entity.title))
    db.commit()
    return ent_out(entity)


@app.delete('/api/workspaces/{wid}/entities/{entity_id}')
def delete_entity(wid: str, entity_id: str, response: Response, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    entity = db.get(Entity, entity_id)
    if not entity or entity.workspace_id != wid:
        raise HTTPException(404, 'Graph node not found')
    # Relationship cleanup is explicit: deleting a node removes every incident edge in this workspace.
    db.execute(delete(Edge).where(Edge.workspace_id == wid, or_(Edge.source_id == entity_id, Edge.target_id == entity_id)))
    proposal_ids = db.scalars(select(EdgeProposal.id).where(
        EdgeProposal.workspace_id == wid,
        or_(EdgeProposal.source_id == entity_id, EdgeProposal.target_id == entity_id),
    )).all()
    if proposal_ids:
        db.execute(delete(ProposalDecision).where(ProposalDecision.proposal_id.in_(proposal_ids)))
        db.execute(delete(EdgeProposal).where(EdgeProposal.id.in_(proposal_ids)))
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Graph node deleted', detail=entity.title))
    db.delete(entity); db.commit()
    response.status_code = 204
    return response


@app.post('/api/workspaces/{wid}/edges')
def add_edge(wid: str, data: EdgeIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    source = db.get(Entity, data.source_id); target = db.get(Entity, data.target_id)
    if not source or not target or source.workspace_id != wid or target.workspace_id != wid:
        raise HTTPException(422, 'Both graph nodes must belong to this workspace')
    edge = Edge(workspace_id=wid, source_id=source.id, target_id=target.id, relation=data.relation)
    db.add(edge); db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Graph relationship added', detail=f'{source.title} → {target.title}')); db.commit()
    return {'id': edge.id, 'source_id': edge.source_id, 'target_id': edge.target_id, 'relation': edge.relation}


@app.patch('/api/workspaces/{wid}/edges/{edge_id}')
def update_edge(wid: str, edge_id: str, data: EdgeUpdate, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    edge = db.get(Edge, edge_id)
    if not edge or edge.workspace_id != wid:
        raise HTTPException(404, 'Graph relationship not found')
    edge.relation = data.relation
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Graph relationship updated', detail=data.relation)); db.commit()
    return {'id': edge.id, 'source_id': edge.source_id, 'target_id': edge.target_id, 'relation': edge.relation}


@app.delete('/api/workspaces/{wid}/edges/{edge_id}', status_code=204)
def delete_edge(wid: str, edge_id: str, response: Response, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    edge = db.get(Edge, edge_id)
    if not edge or edge.workspace_id != wid:
        raise HTTPException(404, 'Graph relationship not found')
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action='Graph relationship removed', detail=edge.relation)); db.delete(edge); db.commit()
    response.status_code = 204
    return response


@app.post('/api/workspaces/{wid}/sources/{source_id}/versions')
async def add_dataset_version(wid: str,source_id: str,upload: UploadFile = File(...),principal: Principal = Depends(current),db: Session = Depends(get_db)):
    workspace_access(wid,principal,db,write=True)
    source=db.scalar(select(Source).where(Source.id==source_id,Source.workspace_id==wid))
    if not source:raise HTTPException(404,'Source not found')
    if source.kind!='csv':raise HTTPException(422,'Only CSV dataset sources support new versions.')
    if source.status in ('queued','processing'):raise HTTPException(409,'Wait for the current ingestion to finish before adding a version.')
    filename=(upload.filename or '').replace('\\','/').split('/')[-1][:500]
    if Path(filename).suffix.lower()!='.csv':raise HTTPException(415,'This dataset version requires a .csv file.')
    contents=await upload.read(SOURCE_CSV_MAX+1)
    if len(contents)>SOURCE_CSV_MAX:raise HTTPException(413,'CSV file exceeds the 8 MB limit.')
    try:contents.decode('utf-8-sig')
    except UnicodeDecodeError:raise HTTPException(415,'CSV files must use UTF-8 encoding.')
    fingerprint=hashlib.sha256(contents).hexdigest()
    if db.scalar(select(DatasetVersion.id).where(DatasetVersion.source_id==source.id,DatasetVersion.fingerprint==fingerprint)):
        raise HTTPException(409,'This exact dataset fingerprint is already saved as an immutable version.')
    current=db.scalar(select(func.max(DatasetVersion.version)).where(DatasetVersion.source_id==source.id)) or 0
    pending=db.scalars(select(Job).where(Job.workspace_id==wid,Job.kind=='ingest_source',Job.status.in_(['queued','running']))).all()
    pending_versions=[j.payload.get('version') or 0 for j in pending if j.payload.get('source_id')==source.id]
    version=max([current,*pending_versions])+1
    folder=Path(os.getenv('SOURCE_STORAGE_DIR','./data/sources')).resolve()/wid/source.id
    folder.mkdir(parents=True,exist_ok=True)
    saved=folder/f'version-{version}.csv';saved.write_bytes(contents)
    source.storage_path=str(saved);source.original_name=filename;source.fingerprint=fingerprint;source.status='queued';source.error='';source.updated_at=datetime.now(timezone.utc)
    job=Job(workspace_id=wid,kind='ingest_source',payload={'source_id':source.id,'fingerprint':fingerprint,'storage_path':str(saved),'original_name':filename,'version':version})
    db.add(job);db.add(Activity(workspace_id=wid,actor_id=principal.id,action='Dataset version added',detail=f'{source.id} ? v{version}'));db.commit()
    return {'job_id':job.id,'source_id':source.id,'version':version,'fingerprint':fingerprint,'status':'queued'}


@app.get('/api/workspaces/{wid}/activity')
def activities(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return [{'id': a.id, 'action': a.action, 'detail': a.detail, 'object_type': a.object_type, 'object_id': a.object_id, 'created_at': a.created_at.isoformat()} for a in db.scalars(select(Activity).where(Activity.workspace_id == wid).order_by(Activity.created_at.desc()).limit(500)).all()]


def _search_match(db: Session, *fields):
    """PostgreSQL full text search; SQLite fallback keeps focused API tests portable."""
    dialect = db.get_bind().dialect.name
    if dialect == 'postgresql':
        return func.to_tsvector('simple', func.concat_ws(' ', *fields)).op('@@')(func.plainto_tsquery('simple', db.info.get('search_query', '')))
    query = db.info.get('search_query', '').replace('%', r'\%').replace('_', r'\_')
    return or_(*(field.ilike(f'%{query}%') for field in fields))


def _search_entry(group, object_type, object_id, title, snippet, **extra):
    return {'group': group, 'object_type': object_type, 'object_id': object_id, 'title': title, 'snippet': (snippet or '')[:260], **extra}


@app.get('/api/workspaces/{wid}/search')
def workspace_search(wid: str, q: str, page: int = 1, page_size: int = 10, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    # Authorization happens before any search query is constructed or executed.
    workspace_access(wid, principal, db)
    term = q.strip()
    if not term:
        return {'query': term, 'page': page, 'page_size': page_size, 'groups': {}, 'has_more': False}
    if page < 1 or page_size < 1 or page_size > 50:
        raise HTTPException(422, 'Page must be positive and page size must be between 1 and 50.')
    db.info['search_query'] = term
    offset = (page - 1) * page_size
    groups: dict[str, list[dict]] = {}
    node_rows = db.scalars(select(Entity).where(Entity.workspace_id == wid, _search_match(db, Entity.title, Entity.content, cast(Entity.metadata_json, String))).order_by(Entity.created_at.desc()).offset(offset).limit(page_size + 1)).all()
    groups['Nodes'] = [_search_entry('Nodes', 'entity', e.id, e.title, e.content, node_type=e.type) for e in node_rows[:page_size]]
    source_rows = db.execute(select(Source, Entity).join(Entity, Entity.id == Source.entity_id).where(Source.workspace_id == wid, _search_match(db, Entity.title, Source.notes, Source.doi, Source.url, cast(Source.tags, String))).order_by(Source.created_at.desc()).offset(offset).limit(page_size + 1)).all()
    groups['Sources'] = [_search_entry('Sources', 'source', s.id, e.title, s.notes or s.doi or s.url, entity_id=e.id) for s, e in source_rows[:page_size]]
    passage_rows = db.execute(select(SourcePassage, Source, Entity).join(Source, Source.id == SourcePassage.source_id).join(Entity, Entity.id == Source.entity_id).where(Source.workspace_id == wid, _search_match(db, SourcePassage.text)).order_by(Source.created_at.desc(), SourcePassage.page_number, SourcePassage.ordinal).offset(offset).limit(page_size + 1)).all()
    groups['Excerpts'] = [_search_entry('Excerpts', 'passage', p.id, e.title, p.text, source_id=s.id, entity_id=e.id, page=p.page_number) for p, s, e in passage_rows[:page_size]]
    runs_rows = db.execute(select(ExperimentRun, ExperimentPlan, Entity).join(ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id).join(Entity, Entity.id == ExperimentPlan.question_id).where(ExperimentRun.workspace_id == wid, _search_match(db, Entity.title, Entity.content, ExperimentRun.status, ExperimentRun.logs)).order_by(ExperimentRun.created_at.desc()).offset(offset).limit(page_size + 1)).all()
    groups['Runs'] = [_search_entry('Runs', 'run', run.id, f'{question.title} · {run.status}', run.logs or run.error, question_id=question.id, status=run.status, plan_id=plan.id) for run, plan, question in runs_rows[:page_size]]
    return {'query': term, 'page': page, 'page_size': page_size, 'groups': {key: value for key, value in groups.items() if value}, 'has_more': any(len(rows) > page_size for rows in (node_rows, source_rows, passage_rows, runs_rows))}


def saved_view_public(item: SavedGraphView):
    return {'id': item.id, 'name': item.name, 'filters': item.filters or {}, 'created_at': item.created_at.isoformat(), 'updated_at': item.updated_at.isoformat()}


@app.get('/api/workspaces/{wid}/graph-views')
def list_graph_views(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return [saved_view_public(item) for item in db.scalars(select(SavedGraphView).where(SavedGraphView.workspace_id == wid).order_by(SavedGraphView.name)).all()]


@app.post('/api/workspaces/{wid}/graph-views')
def create_graph_view(wid: str, data: dict = Body(...), principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    name = str(data.get('name', '')).strip()[:180]
    filters = data.get('filters', {})
    if not name or not isinstance(filters, dict):
        raise HTTPException(422, 'A name and filter object are required.')
    node_types = filters.get('node_types', [])
    relation_types = filters.get('relation_types', [])
    valid_nodes = {'question','note','topic','method','paper','dataset','webpage','code','suggestion','run','result'}
    valid_relations = {'related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures'}
    if not isinstance(node_types, list) or len(node_types) > 11 or any(kind not in valid_nodes for kind in node_types):
        raise HTTPException(422, 'Saved view contains an unsupported node filter.')
    if not isinstance(relation_types, list) or len(relation_types) > 14 or any(kind not in valid_relations for kind in relation_types):
        raise HTTPException(422, 'Saved view contains an unsupported relationship filter.')
    focus_id = filters.get('focused_topic_id')
    if focus_id and not db.scalar(select(Entity.id).where(Entity.id == focus_id, Entity.workspace_id == wid, Entity.type == 'topic')):
        raise HTTPException(422, 'Focused Topic must belong to this workspace.')
    allowed = {'node_types', 'relation_types', 'focused_topic_id'}
    filters = {key: value for key, value in filters.items() if key in allowed}
    filters['node_types'] = node_types
    filters['relation_types'] = relation_types
    item = SavedGraphView(workspace_id=wid, created_by=principal.id, name=name, filters=filters)
    db.add(item); db.commit(); db.refresh(item)
    return saved_view_public(item)


@app.patch('/api/workspaces/{wid}/graph-views/{view_id}')
def rename_graph_view(wid: str, view_id: str, data: dict = Body(...), principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    item = db.scalar(select(SavedGraphView).where(SavedGraphView.id == view_id, SavedGraphView.workspace_id == wid))
    if not item: raise HTTPException(404, 'Saved view not found.')
    name = str(data.get('name', '')).strip()[:180]
    if not name: raise HTTPException(422, 'View name is required.')
    item.name = name; item.updated_at = datetime.now(timezone.utc); db.commit()
    return saved_view_public(item)


@app.delete('/api/workspaces/{wid}/graph-views/{view_id}')
def delete_graph_view(wid: str, view_id: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    item = db.scalar(select(SavedGraphView).where(SavedGraphView.id == view_id, SavedGraphView.workspace_id == wid))
    if not item: raise HTTPException(404, 'Saved view not found.')
    db.delete(item); db.commit(); return {'deleted': True}


def review_public(review: AgentReview):
    return {
        'id': review.id,
        'specialist': review.specialist,
        'provider': review.provider,
        'status': review.status,
        'result': review.result or {},
        'error': review.error,
        'created_at': review.created_at.isoformat(),
        'finished_at': review.finished_at.isoformat() if review.finished_at else None,
    }


def proposal_public(proposal: EdgeProposal, decisions: list[ProposalDecision], entities: dict[str, Entity]):
    latest = decisions[-1] if decisions else None
    relation = latest.relation if latest and latest.relation else proposal.relation
    explanation = latest.explanation if latest and latest.explanation else proposal.explanation
    return {
        'id': proposal.id,
        'review_id': proposal.review_id,
        'source_id': proposal.source_id,
        'target_id': proposal.target_id,
        'source_title': entities[proposal.source_id].title if proposal.source_id in entities else 'Deleted node',
        'target_title': entities[proposal.target_id].title if proposal.target_id in entities else 'Deleted node',
        'relation': relation,
        'explanation': explanation,
        'evidence_excerpt_ids': proposal.evidence_excerpt_ids or [],
        'specialist': proposal.specialist,
        'status': latest.outcome if latest else 'proposed',
        'decisions': [{
            'specialist': decision.specialist,
            'action': decision.action,
            'reason': decision.reason,
            'outcome': decision.outcome,
            'created_at': decision.created_at.isoformat(),
        } for decision in decisions],
        'created_at': proposal.created_at.isoformat(),
    }


@app.get('/api/workspaces/{wid}/agents/provider')
def agent_provider(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    configured = os.getenv('AGENT_PROVIDER', 'demo').strip().lower()
    if configured == 'demo':
        return {'provider': 'demo', 'label': 'Demo provider', 'ready': True}
    if configured == 'openai-compatible':
        ready = all(os.getenv(key, '').strip() for key in ('LIVE_PROVIDER_URL', 'LIVE_PROVIDER_API_KEY', 'LIVE_PROVIDER_MODEL'))
        return {'provider': configured, 'label': 'Live provider', 'ready': ready}
    return {'provider': configured or 'unknown', 'label': 'Provider unavailable', 'ready': False}


@app.post('/api/workspaces/{wid}/agents/review')
def create_agent_review(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    question = db.scalar(select(Entity).where(
        Entity.workspace_id == wid,
        Entity.type == 'question',
    ).order_by(Entity.created_at.desc()))
    if not question:
        raise HTTPException(422, 'Add a research question before running the research agents.')

    catalog_rows = db.execute(
        select(Source, Entity)
        .join(Entity, Entity.id == Source.entity_id)
        .where(Source.workspace_id == wid)
        .order_by(Source.created_at)
    ).all()
    source_catalog = [{
        'id': source.id,
        'entity_id': entity.id,
        'title': entity.title,
        'kind': source.kind,
        'status': source.status,
    } for source, entity in catalog_rows]
    graph_nodes = [{
        'id': entity.id,
        'type': entity.type,
        'title': entity.title,
    } for entity in db.scalars(select(Entity).where(Entity.workspace_id == wid)).all()]
    graph_node_titles = {node['id']: node['title'] for node in graph_nodes}
    existing_edges = [{
        'source_id': edge.source_id,
        'target_id': edge.target_id,
        'relation': edge.relation,
    } for edge in db.scalars(select(Edge).where(Edge.workspace_id == wid)).all()]

    configured_provider = os.getenv('AGENT_PROVIDER', 'demo').strip().lower() or 'unknown'
    review = AgentReview(workspace_id=wid, provider=configured_provider, status='running')
    db.add(review)
    db.commit()
    try:
        provider = get_provider()

        def load_excerpts(source_ids: list[str]):
            if not source_ids:
                return []
            rows = db.execute(
                select(SourcePassage, Source)
                .join(Source, Source.id == SourcePassage.source_id)
                .where(Source.workspace_id == wid, Source.id.in_(source_ids))
                .order_by(SourcePassage.source_id, SourcePassage.page_number, SourcePassage.ordinal)
                .limit(40)
            ).all()
            return [{
                'id': passage.id,
                'source_id': source.id,
                'page': passage.page_number,
                'text': passage.text,
            } for passage, source in rows]

        result = review_workspace(
            provider,
            f'{question.title}\n{question.content}'.strip(),
            source_catalog,
            graph_nodes,
            existing_edges,
            load_excerpts,
        )
        review.provider = result['provider']
        review.status = 'completed'
        review.result = result
        review.finished_at = datetime.now(timezone.utc)
        proposals = []
        entity_ids = {node['id'] for node in graph_nodes}
        for connection in result['connections']:
            if connection['source_entity_id'] not in entity_ids or connection['target_entity_id'] not in entity_ids:
                raise InvalidAgentOutput('Organizer suggested a graph connection outside this workspace.')
            if db.scalar(select(Edge.id).where(
                Edge.workspace_id == wid,
                Edge.source_id == connection['source_entity_id'],
                Edge.target_id == connection['target_entity_id'],
                Edge.relation == connection['relation'],
            )):
                continue
            proposal = EdgeProposal(
                workspace_id=wid,
                review_id=review.id,
                source_id=connection['source_entity_id'],
                target_id=connection['target_entity_id'],
                relation=connection['relation'],
                explanation=connection['explanation'],
                evidence_excerpt_ids=connection['excerpt_ids'],
                specialist='Organizer',
            )
            db.add(proposal)
            proposals.append(proposal)
        if proposals:
            db.flush()
            for proposal in proposals:
                db.add(Activity(
                    workspace_id=wid,
                    actor_id=principal.id,
                    action='Agent proposal created',
                    detail=f'{graph_node_titles.get(proposal.source_id, "Node")} → {graph_node_titles.get(proposal.target_id, "Node")} ({proposal.relation}).',
                    object_type='proposal',
                    object_id=proposal.id,
                ))
        db.add(Activity(
            workspace_id=wid,
            actor_id=principal.id,
            action='Research agent review completed',
            detail=f'{provider.name} provider; {len(proposals)} graph connection proposal(s).',
            object_type='agent_review',
            object_id=review.id,
        ))
        db.commit()
        for proposal in proposals:
            db.refresh(proposal)
        entities_by_id = {node.id: node for node in db.scalars(select(Entity).where(Entity.workspace_id == wid)).all()}
        return {
            'review': review_public(review),
            'proposals': [proposal_public(proposal, [], entities_by_id) for proposal in proposals],
        }
    except (ProviderConfigurationError, InvalidAgentOutput, RuntimeError, ValueError) as exc:
        db.rollback()
        review = db.get(AgentReview, review.id)
        review.status = 'invalid_output' if isinstance(exc, (InvalidAgentOutput, ValueError)) else 'failed'
        review.error = str(exc)[:2000]
        review.finished_at = datetime.now(timezone.utc)
        db.add(Activity(
            workspace_id=wid,
            actor_id=principal.id,
            action='Research agent review failed',
            detail=review.error,
            object_type='agent_review',
            object_id=review.id,
        ))
        db.commit()
        if review.status == 'invalid_output':
            raise HTTPException(422, f'Research output could not be verified: {review.error}')
        raise HTTPException(502, f'Research provider unavailable: {review.error}')


@app.get('/api/workspaces/{wid}/agents/reviews')
def list_agent_reviews(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    reviews = db.scalars(
        select(AgentReview)
        .where(AgentReview.workspace_id == wid)
        .order_by(AgentReview.created_at.desc())
        .limit(30)
    ).all()
    return [review_public(review) for review in reviews]


@app.get('/api/workspaces/{wid}/proposals')
def list_proposals(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    proposals = db.scalars(
        select(EdgeProposal)
        .where(EdgeProposal.workspace_id == wid)
        .order_by(EdgeProposal.created_at.desc())
        .limit(100)
    ).all()
    proposal_ids = [proposal.id for proposal in proposals]
    decisions = db.scalars(
        select(ProposalDecision)
        .where(ProposalDecision.workspace_id == wid, ProposalDecision.proposal_id.in_(proposal_ids))
        .order_by(ProposalDecision.created_at)
    ).all() if proposal_ids else []
    decision_map: dict[str, list[ProposalDecision]] = {}
    for decision in decisions:
        decision_map.setdefault(decision.proposal_id, []).append(decision)
    entities = {
        entity.id: entity
        for entity in db.scalars(select(Entity).where(Entity.workspace_id == wid)).all()
    }
    return [proposal_public(proposal, decision_map.get(proposal.id, []), entities) for proposal in proposals]


@app.post('/api/workspaces/{wid}/proposals/{proposal_id}/decision')
def decide_proposal(wid: str, proposal_id: str, data: ProposalDecisionIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    proposal = db.scalar(select(EdgeProposal).where(
        EdgeProposal.id == proposal_id,
        EdgeProposal.workspace_id == wid,
    ))
    if not proposal:
        raise HTTPException(404, 'Suggested graph connection not found.')
    latest = db.scalar(
        select(ProposalDecision)
        .where(ProposalDecision.proposal_id == proposal.id, ProposalDecision.workspace_id == wid)
        .order_by(ProposalDecision.created_at.desc())
    )
    if latest and latest.outcome != 'proposed':
        raise HTTPException(409, f'This suggestion was already {latest.outcome}.')

    relation = data.relation if data.action == 'edit' else latest.relation if latest and latest.action == 'edit' else proposal.relation
    explanation = data.explanation if data.action == 'edit' else latest.explanation if latest and latest.action == 'edit' else proposal.explanation
    outcome = 'proposed' if data.action == 'edit' else 'accepted' if data.action == 'accept' else 'dismissed'
    decision = ProposalDecision(
        workspace_id=wid,
        proposal_id=proposal.id,
        specialist='Researcher',
        action=data.action,
        reason=data.reason,
        outcome=outcome,
        relation=relation if data.action in ('edit', 'accept') else None,
        explanation=explanation if data.action in ('edit', 'accept') else None,
    )
    db.add(decision)
    if data.action == 'accept':
        source = db.get(Entity, proposal.source_id)
        target = db.get(Entity, proposal.target_id)
        if not source or not target or source.workspace_id != wid or target.workspace_id != wid:
            raise HTTPException(409, 'The graph nodes for this suggestion are no longer available.')
        edge = db.scalar(select(Edge).where(
            Edge.workspace_id == wid,
            Edge.source_id == source.id,
            Edge.target_id == target.id,
            Edge.relation == relation,
        ))
        if not edge:
            db.add(Edge(workspace_id=wid, source_id=source.id, target_id=target.id, relation=relation))
        activity_action = 'Suggested graph connection accepted'
        activity_detail = f'{source.title} → {target.title} ({relation}). {data.reason}'
    elif data.action == 'dismiss':
        activity_action = 'Suggested graph connection dismissed'
        activity_detail = f'{proposal.id}. {data.reason}'
    else:
        activity_action = 'Suggested graph connection edited'
        activity_detail = f'{proposal.id}: {relation}. {data.reason}'
    db.add(Activity(workspace_id=wid, actor_id=principal.id, action=activity_action, detail=activity_detail, object_type='proposal', object_id=proposal.id))
    db.commit()
    db.refresh(decision)
    decisions = db.scalars(
        select(ProposalDecision)
        .where(ProposalDecision.proposal_id == proposal.id, ProposalDecision.workspace_id == wid)
        .order_by(ProposalDecision.created_at)
    ).all()
    entities = {
        entity.id: entity
        for entity in db.scalars(select(Entity).where(Entity.workspace_id == wid)).all()
    }
    return proposal_public(proposal, decisions, entities)


def latest_dataset_versions(wid: str,db: Session):
    latest=select(DatasetVersion.source_id,func.max(DatasetVersion.version).label('version')).where(DatasetVersion.workspace_id==wid).group_by(DatasetVersion.source_id).subquery()
    versions=db.scalars(select(DatasetVersion).join(latest,(DatasetVersion.source_id==latest.c.source_id)&(DatasetVersion.version==latest.c.version)).where(DatasetVersion.workspace_id==wid)).all()
    return [{'source_id':v.source_id,'version_id':v.id,'version':v.version,'fingerprint':v.fingerprint} for v in versions]


def experiment_dataset(wid: str, mode: str, dataset_version_id: str | None, db: Session):
    if mode == 'demo':
        return dict(DEMO_DATASET)
    if not dataset_version_id:
        raise HTTPException(422, 'Select an exact saved CSV dataset version.')
    row = db.execute(
        select(DatasetVersion, Source, Entity)
        .join(Source, Source.id == DatasetVersion.source_id)
        .join(Entity, Entity.id == Source.entity_id)
        .where(
            DatasetVersion.id == dataset_version_id,
            DatasetVersion.workspace_id == wid,
            Source.workspace_id == wid,
        )
    ).first()
    if not row:
        raise HTTPException(404, 'CSV dataset version was not found in this workspace.')
    version, source, entity = row
    if source.kind != 'csv':
        raise HTTPException(422, 'The selected dataset version is not a CSV source.')
    return {
        'id': version.id,
        'mode': 'csv_version',
        'dataset_version_id': version.id,
        'source_id': source.id,
        'title': entity.title,
        'file_name': version.original_name,
        'version': version.version,
        'fingerprint': version.fingerprint,
        'row_count': version.row_count,
        'columns': version.columns or [],
        'diagnostics': version.diagnostics or {},
    }


def validated_experiment_configuration(wid: str, question_id: str, configuration: ClusteringConfiguration, db: Session):
    question = db.scalar(select(Entity).where(Entity.id == question_id, Entity.workspace_id == wid))
    if not question or question.type != 'question':
        raise HTTPException(422, 'Choose a research question in this workspace.')
    dataset = experiment_dataset(wid, configuration.dataset_mode, configuration.dataset_version_id, db)
    numeric_columns = {
        column.get('name')
        for column in dataset['columns']
        if column.get('type') in {'integer', 'number'}
    }
    if not set(configuration.feature_columns).issubset(numeric_columns):
        raise HTTPException(422, 'Feature columns must exist in the selected dataset version and be numeric.')
    if configuration.cluster_count > dataset['row_count']:
        raise HTTPException(422, 'Cluster count cannot exceed the selected dataset row count.')
    return question, dataset


def experiment_failure_public(failure: ExperimentFailure, db: Session):
    specialists = db.scalars(
        select(ExperimentSpecialistRun)
        .where(
            ExperimentSpecialistRun.workspace_id == failure.workspace_id,
            ExperimentSpecialistRun.run_id == failure.failed_run_id,
        )
        .order_by(ExperimentSpecialistRun.created_at)
    ).all()
    from .experiment_memory import retrieve_history
    failed_run = db.get(ExperimentRun, failure.failed_run_id)
    failed_plan = db.get(ExperimentPlan, failed_run.plan_id) if failed_run else None
    earlier_fixes = retrieve_history(db, failure.workspace_id, failed_plan.template_id,
        failed_run.dataset_snapshot, failure.failure_type, failure.failed_run_id) if failed_plan else []
    return {
        'id': failure.id,
        'failed_run_id': failure.failed_run_id,
        'failure_type': failure.failure_type,
        'memory_context': failure.memory_context,
        'error': failure.error,
        'proposed_fix': failure.proposed_fix,
        'fix_reason': failure.fix_reason,
        'retry_plan_id': failure.retry_plan_id,
        'retry_run_id': failure.retry_run_id,
        'outcome': failure.outcome,
        'created_at': failure.created_at.isoformat(),
        'updated_at': failure.updated_at.isoformat(),
        'earlier_fixes': earlier_fixes,
        'specialists': [{
            'specialist': item.specialist,
            'activation_reason': item.activation_reason,
            'status': item.status,
            'completion': item.completion,
            'result': item.result,
            'created_at': item.created_at.isoformat(),
            'finished_at': item.finished_at.isoformat(),
        } for item in specialists],
    }


def experiment_run_public(run: ExperimentRun, plan: ExperimentPlan, db: Session, include_logs: bool = False):
    question = db.get(Entity, plan.question_id)
    artifacts = [{
        'id': artifact.get('id'),
        'file_name': artifact.get('file_name'),
        'media_type': artifact.get('media_type'),
        'size_bytes': artifact.get('size_bytes'),
        'url': f'/api/workspaces/{run.workspace_id}/experiments/runs/{run.id}/artifacts/{artifact.get("id")}',
    } for artifact in (run.artifacts or [])]
    public_run = {
        'id': run.id,
        'plan_id': plan.id,
        'parent_run_id': plan.parent_run_id,
        'revision': plan.revision,
        'question_id': plan.question_id,
        'question_title': question.title if question else 'Deleted question',
        'status': run.status,
        'approved_configuration': run.approved_configuration,
        'dataset_snapshot': run.dataset_snapshot,
        'created_at': run.created_at.isoformat(),
        'started_at': run.started_at.isoformat() if run.started_at else None,
        'finished_at': run.finished_at.isoformat() if run.finished_at else None,
        'attempts': run.attempts,
        'error': run.error,
        'result': run.result,
        'artifacts': artifacts,
    }
    if include_logs:
        public_run['logs'] = run.logs
        failure = db.scalar(select(ExperimentFailure).where(
            ExperimentFailure.failed_run_id == run.id,
            ExperimentFailure.workspace_id == run.workspace_id,
        ))
        public_run['failure_history'] = experiment_failure_public(failure, db) if failure else None
        specialists = db.scalars(
            select(ExperimentSpecialistRun)
            .where(
                ExperimentSpecialistRun.workspace_id == run.workspace_id,
                ExperimentSpecialistRun.run_id == run.id,
            )
            .order_by(ExperimentSpecialistRun.created_at)
        ).all()
        public_run['specialists'] = [{
            'specialist': item.specialist,
            'activation_reason': item.activation_reason,
            'status': item.status,
            'completion': item.completion,
            'result': item.result,
            'created_at': item.created_at.isoformat(),
            'finished_at': item.finished_at.isoformat(),
        } for item in specialists]
    return public_run


def experiment_plan_public(plan: ExperimentPlan, db: Session):
    question = db.get(Entity, plan.question_id)
    decisions = db.scalars(
        select(ExperimentPlanDecision)
        .where(
            ExperimentPlanDecision.workspace_id == plan.workspace_id,
            ExperimentPlanDecision.plan_id == plan.id,
        )
        .order_by(ExperimentPlanDecision.created_at)
    ).all()
    run = db.scalar(select(ExperimentRun).where(
        ExperimentRun.workspace_id == plan.workspace_id,
        ExperimentRun.plan_id == plan.id,
    ))
    return {
        'id': plan.id,
        'workspace_id': plan.workspace_id,
        'question_id': plan.question_id,
        'question_title': question.title if question else 'Deleted question',
        'template_id': plan.template_id,
        'template_version': plan.template_version,
        'revision': plan.revision,
        'parent_run_id': plan.parent_run_id,
        'dataset_mode': plan.dataset_mode,
        'dataset_version_id': plan.dataset_version_id,
        'dataset_snapshot': plan.dataset_snapshot,
        'configuration': plan.configuration,
        'planner_summary': plan.planner_summary,
        'research_context': safe_context(db, plan.workspace_id, plan.research_context),
        'status': plan.status,
        'created_at': plan.created_at.isoformat(),
        'decisions': [{
            'specialist': decision.specialist,
            'action': decision.action,
            'reason': decision.reason,
            'outcome': decision.outcome,
            'created_at': decision.created_at.isoformat(),
        } for decision in decisions],
        'run': experiment_run_public(run, plan, db) if run else None,
    }


def next_experiment_revision(wid: str, question_id: str, db: Session):
    return (db.scalar(select(func.max(ExperimentPlan.revision)).where(
        ExperimentPlan.workspace_id == wid,
        ExperimentPlan.template_id == TEMPLATE_ID,
        ExperimentPlan.question_id == question_id,
    )) or 0) + 1


@app.get('/api/workspaces/{wid}/experiments/template')
def clustering_template(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return {
        'id': TEMPLATE_ID,
        'version': TEMPLATE_VERSION,
        'name': 'K-means clustering',
        'description': 'Cluster numeric dataset features and evaluate the selected cluster count.',
        'input_schema': ClusteringConfiguration.model_json_schema(),
        'preprocessing_options': ['none', 'standardize', 'minmax'],
        'missing_value_strategies': ['drop_rows', 'mean_impute'],
        'methods': ['kmeans'],
        'evaluation_metrics': ['silhouette', 'calinski_harabasz', 'davies_bouldin'],
    }


@app.get('/api/workspaces/{wid}/experiments/datasets')
def experiment_datasets(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    rows = db.execute(
        select(DatasetVersion, Source, Entity)
        .join(Source, Source.id == DatasetVersion.source_id)
        .join(Entity, Entity.id == Source.entity_id)
        .where(DatasetVersion.workspace_id == wid, Source.workspace_id == wid, Source.kind == 'csv')
        .order_by(DatasetVersion.created_at.desc())
        .limit(100)
    ).all()
    datasets = [{
        'id': version.id,
        'mode': 'csv_version',
        'source_id': source.id,
        'title': entity.title,
        'file_name': version.original_name,
        'version': version.version,
        'fingerprint': version.fingerprint,
        'row_count': version.row_count,
        'columns': version.columns or [],
        'diagnostics': version.diagnostics or {},
    } for version, source, entity in rows]
    return {'datasets': [dict(DEMO_DATASET), *datasets]}


@app.post('/api/workspaces/{wid}/experiments/plans/propose')
def propose_experiment_plan(wid: str, data: ExperimentPlanProposalIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    question = db.scalar(select(Entity).where(Entity.id == data.question_id, Entity.workspace_id == wid))
    if not question or question.type != 'question':
        raise HTTPException(422, 'Choose a research question in this workspace.')
    dataset = experiment_dataset(wid, data.dataset_mode, data.dataset_version_id, db)
    try:
        configuration, summary = propose_clustering(question.content or question.title, dataset)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    from .experiment_memory import inform_plan
    informed, context = inform_plan(db, wid, dataset, configuration.model_dump(mode='json'))
    configuration = ClusteringConfiguration.model_validate(informed)
    question, dataset = validated_experiment_configuration(wid, question.id, configuration, db)
    revision = next_experiment_revision(wid, question.id, db)
    plan = ExperimentPlan(
        workspace_id=wid,
        question_id=question.id,
        template_id=TEMPLATE_ID,
        template_version=TEMPLATE_VERSION,
        revision=revision,
        dataset_mode=configuration.dataset_mode,
        dataset_version_id=configuration.dataset_version_id,
        dataset_snapshot=dataset,
        configuration=configuration.model_dump(mode='json'),
        planner_summary=summary,
        research_context=context,
        status='proposed',
        created_by=principal.id,
    )
    db.add(plan)
    db.add(Activity(
        workspace_id=wid,
        actor_id=principal.id,
        action='Clustering plan proposed',
        detail=f'{question.title} · revision {revision} · {dataset["title"]}',
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A newer plan revision was created at the same time. Refresh and review it.')
    db.refresh(plan)
    from .agent_learning import record_task
    record_task(db,wid,'experiment',plan.id,[{'kind':'node','id':plan.question_id}],[{'kind':'plan','id':plan.id,'version':str(plan.revision)}],plan.status,'registered-policy',validation={'preflight':(plan.research_context or {}).get('preflight',{})},used=(plan.research_context or {}).get('used_previous_work',[]))
    db.commit()
    return experiment_plan_public(plan, db)


@app.get('/api/workspaces/{wid}/experiments/plans')
def list_experiment_plans(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    plans = db.scalars(
        select(ExperimentPlan)
        .where(ExperimentPlan.workspace_id == wid)
        .order_by(ExperimentPlan.created_at.desc())
        .limit(100)
    ).all()
    return [experiment_plan_public(plan, db) for plan in plans]


@app.get('/api/workspaces/{wid}/experiments/runs')
def list_experiment_runs(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    rows = db.execute(
        select(ExperimentRun, ExperimentPlan)
        .join(ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id)
        .where(ExperimentRun.workspace_id == wid)
        .order_by(ExperimentRun.created_at.desc())
        .limit(100)
    ).all()
    return [experiment_run_public(run, plan, db) for run, plan in rows]


@app.get('/api/workspaces/{wid}/experiments/runs/{run_id}')
def experiment_run_detail(wid: str, run_id: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    row = db.execute(
        select(ExperimentRun, ExperimentPlan)
        .join(ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id)
        .where(ExperimentRun.id == run_id, ExperimentRun.workspace_id == wid)
    ).first()
    if not row:
        raise HTTPException(404, 'Experiment run was not found in this workspace.')
    run, plan = row
    return experiment_run_public(run, plan, db, include_logs=True)


@app.post('/api/workspaces/{wid}/experiments/runs/{run_id}/what-if')
def create_experiment_what_if(
    wid: str,
    run_id: str,
    data: ExperimentWhatIfIn,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db, write=True)
    parent_run = db.scalar(select(ExperimentRun).where(
        ExperimentRun.id == run_id,
        ExperimentRun.workspace_id == wid,
    ))
    if not parent_run:
        raise HTTPException(404, 'Experiment run was not found in this workspace.')
    if parent_run.status not in {'succeeded', 'failed'}:
        raise HTTPException(409, 'Create a what-if proposal only from a completed succeeded or failed run.')
    parent_plan = db.get(ExperimentPlan, parent_run.plan_id)
    if not parent_plan or parent_plan.workspace_id != wid:
        raise HTTPException(404, 'The completed run plan was not found in this workspace.')
    failure = db.scalar(select(ExperimentFailure).where(
        ExperimentFailure.workspace_id == wid,
        ExperimentFailure.failed_run_id == parent_run.id,
    ))
    if data.apply_suggested_fix:
        if not failure or not failure.proposed_fix:
            raise HTTPException(409, 'This failure has no supported proposed fix to apply.')
        configuration = ClusteringConfiguration.model_validate(failure.proposed_fix)
    else:
        configuration = ClusteringConfiguration.model_validate(parent_run.approved_configuration)
    question, dataset = validated_experiment_configuration(wid, parent_plan.question_id, configuration, db)
    if dataset.get('fingerprint') != parent_run.dataset_snapshot.get('fingerprint'):
        raise HTTPException(409, 'The original dataset version is no longer available with the approved fingerprint.')
    latest = next_experiment_revision(wid, question.id, db) - 1
    revision = latest + 1
    pending = db.scalars(select(ExperimentPlan).where(
        ExperimentPlan.workspace_id == wid,
        ExperimentPlan.template_id == parent_plan.template_id,
        ExperimentPlan.question_id == question.id,
        ExperimentPlan.status.in_({'proposed', 'changes_requested'}),
    )).all()
    for existing in pending:
        existing.status = 'superseded'
    plan = ExperimentPlan(
        workspace_id=wid,
        question_id=question.id,
        template_id=parent_plan.template_id,
        template_version=parent_plan.template_version,
        revision=revision,
        dataset_mode=configuration.dataset_mode,
        dataset_version_id=configuration.dataset_version_id,
        dataset_snapshot=parent_run.dataset_snapshot,
        configuration=configuration.model_dump(mode='json'),
        parent_run_id=parent_run.id,
        research_context={**(parent_plan.research_context or {}), "reference_run": {"id": parent_run.id, "status": parent_run.status, "result": parent_run.result, "error": parent_run.error, "logs": parent_run.logs, "dataset": parent_run.dataset_snapshot}, "local_result": "No local result is available for this proposed configuration.", "history": (failure.memory_context or {}).get("history", []) if failure else [], "diff": configuration_diff(parent_run.approved_configuration, configuration.model_dump(mode="json"))},
        planner_summary=(
            f'What-if proposal linked to run {parent_run.id}; frozen settings are copied '
            f'{"with the supported Debugger fix applied" if data.apply_suggested_fix else "unchanged"}. '
            'This proposal requires a new approval before execution.'
        ),
        status='proposed',
        created_by=principal.id,
    )
    db.add(plan)
    db.flush()
    if failure:
        failure.retry_plan_id = plan.id
        failure.outcome = 'retry_proposed'
        failure.updated_at = datetime.now(timezone.utc)
    db.add(ExperimentPlanDecision(
        workspace_id=wid,
        plan_id=plan.id,
        actor_id=principal.id,
        specialist='Researcher',
        action='edit',
        reason=data.reason,
        outcome='proposed',
    ))
    db.add(Activity(
        workspace_id=wid,
        actor_id=principal.id,
        action='Experiment what-if proposed',
        detail=f'Run {parent_run.id} · revision {revision} · {data.reason}',
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A newer plan revision was created at the same time. Refresh and review it.')
    db.refresh(plan)
    return experiment_plan_public(plan, db)


@app.get('/api/workspaces/{wid}/experiments/runs/{run_id}/comparison')
def experiment_run_comparison(wid: str, run_id: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    row = db.execute(select(ExperimentRun, ExperimentPlan).join(
        ExperimentPlan, ExperimentPlan.id == ExperimentRun.plan_id
    ).where(ExperimentRun.id == run_id, ExperimentRun.workspace_id == wid)).first()
    if not row:
        raise HTTPException(404, 'Experiment run was not found in this workspace.')
    variant, plan = row
    if variant.status != 'succeeded' or not plan.parent_run_id:
        raise HTTPException(409, 'A comparison is available after a linked variant succeeds.')
    baseline = db.scalar(select(ExperimentRun).where(
        ExperimentRun.id == plan.parent_run_id,
        ExperimentRun.workspace_id == wid,
    ))
    if not baseline:
        raise HTTPException(404, 'The comparison baseline was not found in this workspace.')
    if baseline.status != 'succeeded':
        raise HTTPException(409, 'Both the baseline and variant must succeed before comparison.')
    return comparison_result(baseline, variant)


@app.post('/api/workspaces/{wid}/experiments/runs/{run_id}/cancel')
def cancel_experiment_run(wid: str, run_id: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    run = db.scalar(
        select(ExperimentRun)
        .where(ExperimentRun.id == run_id, ExperimentRun.workspace_id == wid)
        .with_for_update()
    )
    if not run:
        raise HTTPException(404, 'Experiment run was not found in this workspace.')
    if run.status not in {'queued', 'running'}:
        raise HTTPException(409, f'A run in {run.status} state cannot be cancelled.')
    run.status = 'cancelled'
    run.error = 'Cancelled by a workspace researcher.'
    run.finished_at = datetime.now(timezone.utc)
    run.worker_id = None
    run.lease_expires_at = None
    run.logs = (f'{run.logs}\n{run.finished_at.isoformat()} Cancellation requested by {principal.name}.')[-32000:]
    db.add(Activity(
        workspace_id=wid,
        actor_id=principal.id,
        action='Experiment run cancelled',
        detail=f'Run {run.id} · plan {run.plan_id}',
        object_type='run',
        object_id=run.id,
    ))
    db.commit()
    plan = db.get(ExperimentPlan, run.plan_id)
    return experiment_run_public(run, plan, db)


@app.get('/api/workspaces/{wid}/experiments/runs/{run_id}/artifacts/{artifact_id}')
def experiment_run_artifact(
    wid: str,
    run_id: str,
    artifact_id: str,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db)
    run = db.scalar(select(ExperimentRun).where(
        ExperimentRun.id == run_id,
        ExperimentRun.workspace_id == wid,
    ))
    if not run:
        raise HTTPException(404, 'Experiment run was not found in this workspace.')
    artifact = next((item for item in (run.artifacts or []) if item.get('id') == artifact_id), None)
    if not artifact:
        raise HTTPException(404, 'Experiment artifact was not found.')
    root = Path(os.getenv('EXPERIMENT_STORAGE_DIR', './data/experiments')).resolve()
    path = (root / str(artifact.get('path', ''))).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, 'Experiment artifact is unavailable.')
    return FileResponse(
        path,
        media_type=artifact.get('media_type') or 'application/octet-stream',
        filename=artifact.get('file_name') or 'artifact',
        content_disposition_type='inline',
        headers={'X-Content-Type-Options': 'nosniff'},
    )


@app.patch('/api/workspaces/{wid}/experiments/plans/{plan_id}')
def revise_experiment_plan(wid: str, plan_id: str, data: ExperimentPlanEditIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    plan = db.scalar(select(ExperimentPlan).where(
        ExperimentPlan.id == plan_id,
        ExperimentPlan.workspace_id == wid,
    ).with_for_update())
    if not plan:
        raise HTTPException(404, 'Experiment plan revision not found.')
    latest = db.scalar(select(func.max(ExperimentPlan.revision)).where(
        ExperimentPlan.workspace_id == wid,
        ExperimentPlan.template_id == plan.template_id,
        ExperimentPlan.question_id == plan.question_id,
    ))
    if plan.revision != latest:
        raise HTTPException(409, 'This is not the latest plan revision. Open the latest revision to make changes.')
    question, dataset = validated_experiment_configuration(wid, plan.question_id, data.configuration, db)
    revision = (latest or 0) + 1
    updated = ExperimentPlan(
        workspace_id=wid,
        question_id=question.id,
        template_id=plan.template_id,
        template_version=plan.template_version,
        revision=revision,
        dataset_mode=data.configuration.dataset_mode,
        dataset_version_id=data.configuration.dataset_version_id,
        dataset_snapshot=dataset,
        configuration=data.configuration.model_dump(mode='json'),
        parent_run_id=plan.parent_run_id,
        planner_summary=plan.planner_summary,
        research_context={**(plan.research_context or {}), 'preflight': experiment_preflight(dataset,data.configuration.model_dump(mode='json'))},
        status='proposed',
        created_by=principal.id,
    )
    if plan.status in {'proposed', 'changes_requested'}:
        plan.status = 'superseded'
    db.add(updated)
    db.flush()
    db.add(ExperimentPlanDecision(
        workspace_id=wid,
        plan_id=updated.id,
        actor_id=principal.id,
        specialist='Researcher',
        action='edit',
        reason=data.reason,
        outcome='proposed',
    ))
    db.add(Activity(
        workspace_id=wid,
        actor_id=principal.id,
        action='Clustering plan revised',
        detail=f'{question.title} · revision {revision} · {data.reason}',
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'A newer plan revision was created at the same time. Refresh and review it.')
    db.refresh(updated)
    return experiment_plan_public(updated, db)


@app.post('/api/workspaces/{wid}/experiments/plans/{plan_id}/decision')
def decide_experiment_plan(wid: str, plan_id: str, data: ExperimentPlanDecisionIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    plan = db.scalar(select(ExperimentPlan).where(
        ExperimentPlan.id == plan_id,
        ExperimentPlan.workspace_id == wid,
    ).with_for_update())
    if not plan:
        raise HTTPException(404, 'Experiment plan revision not found.')
    latest_revision = db.scalar(select(func.max(ExperimentPlan.revision)).where(
        ExperimentPlan.workspace_id == wid,
        ExperimentPlan.template_id == plan.template_id,
        ExperimentPlan.question_id == plan.question_id,
    ))
    if plan.revision != latest_revision or plan.status == 'superseded':
        raise HTTPException(409, 'Only the latest plan revision can be reviewed.')

    run = db.scalar(select(ExperimentRun).where(
        ExperimentRun.workspace_id == wid,
        ExperimentRun.plan_id == plan.id,
    ))
    if data.action == 'approve':
        if plan.status == 'approved':
            if not run:
                raise HTTPException(409, 'Approved plan has no queued run; contact a workspace administrator.')
            outcome = 'already_queued'
        else:
            if plan.status not in {'proposed', 'changes_requested'}:
                raise HTTPException(409, f'A plan in {plan.status} state cannot be approved. Create a new revision first.')
            from .team_api import validate_plan_evidence
            validate_plan_evidence(db, plan)
            configuration = ClusteringConfiguration.model_validate(plan.configuration)
            _, dataset = validated_experiment_configuration(wid, plan.question_id, configuration, db)
            plan.status = 'approved'
            run = ExperimentRun(
                workspace_id=wid,
                plan_id=plan.id,
                approved_configuration=configuration.model_dump(mode='json'),
                dataset_snapshot=dataset,
                status='queued',
            )
            db.add(run)
            outcome = 'queued'
        action_detail = f'{plan.template_id} revision {plan.revision} · {outcome} · {data.reason}'
        action_name = 'Clustering plan approved'
    elif data.action == 'request_changes':
        if plan.status not in {'proposed', 'changes_requested'}:
            raise HTTPException(409, f'A plan in {plan.status} state cannot request changes.')
        plan.status = 'changes_requested'
        outcome = 'changes_requested'
        action_detail = f'{plan.template_id} revision {plan.revision} · {data.reason}'
        action_name = 'Clustering plan changes requested'
    else:
        if plan.status not in {'proposed', 'changes_requested'}:
            raise HTTPException(409, f'A plan in {plan.status} state cannot be rejected.')
        plan.status = 'rejected'
        outcome = 'rejected'
        action_detail = f'{plan.template_id} revision {plan.revision} · {data.reason}'
        action_name = 'Clustering plan rejected'

    db.add(ExperimentPlanDecision(
        workspace_id=wid,
        plan_id=plan.id,
        actor_id=principal.id,
        specialist='Researcher',
        action=data.action,
        reason=data.reason,
        outcome=outcome,
    ))
    try:
        if run:
            db.flush()
        from .agent_learning import save_feedback
        save_feedback(db,wid,principal.id,'experiment','plan',plan.id,{'approve':'accepted','reject':'rejected','request_changes':'note'}[data.action],data.reason)
        db.add(Activity(workspace_id=wid, actor_id=principal.id, action=action_name, detail=action_detail, object_type='run' if run else 'plan', object_id=run.id if run else plan.id))
        if data.action == 'approve' and outcome == 'queued' and plan.parent_run_id:
            db.flush()
            parent_failure = db.scalar(select(ExperimentFailure).where(
                ExperimentFailure.workspace_id == wid,
                ExperimentFailure.failed_run_id == plan.parent_run_id,
            ))
            if parent_failure:
                parent_failure.retry_plan_id = plan.id
                parent_failure.retry_run_id = run.id
                parent_failure.outcome = 'retry_queued'
                parent_failure.updated_at = datetime.now(timezone.utc)
        db.commit()
    except IntegrityError:
        db.rollback()
        if data.action != 'approve':
            raise HTTPException(409, 'The plan changed while this decision was being saved. Refresh and try again.')
        plan = db.scalar(select(ExperimentPlan).where(
            ExperimentPlan.id == plan_id,
            ExperimentPlan.workspace_id == wid,
        ))
        run = db.scalar(select(ExperimentRun).where(
            ExperimentRun.workspace_id == wid,
            ExperimentRun.plan_id == plan_id,
        ))
        if not plan or plan.status != 'approved' or not run:
            raise HTTPException(409, 'The approval could not be saved because the plan changed. Refresh and try again.')
        db.add(ExperimentPlanDecision(
            workspace_id=wid,
            plan_id=plan.id,
            actor_id=principal.id,
            specialist='Researcher',
            action='approve',
            reason=data.reason,
            outcome='already_queued',
        ))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, 'The repeated approval decision could not be recorded.')
    plan = db.get(ExperimentPlan, plan_id)
    return {
        'plan': experiment_plan_public(plan, db),
        'run': experiment_run_public(run, plan, db) if data.action == 'approve' and run else None,
    }


@app.post('/api/workspaces/{wid}/what-if')
def whatif(wid: str, data: WhatIfIn, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db, write=True)
    question = db.scalar(select(Entity).where(Entity.workspace_id == wid, Entity.type == 'question'))
    if not question:
        raise HTTPException(422, 'Add a research question first')
    dataset_versions=latest_dataset_versions(wid,db)
    job = Job(workspace_id=wid, kind='whatif', payload={'question_id': question.id, 'parameter': data.parameter, 'values': data.values,'dataset_versions':dataset_versions})
    db.add(job); db.add(Activity(workspace_id=wid, actor_id=principal.id, action='What-if comparison started', detail=f'{data.parameter}: {data.values}')); db.commit()
    return {'id': job.id, 'status': job.status, 'results': []}


@app.get('/api/workspaces/{wid}/export')
def export(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace, _ = workspace_access(wid, principal, db)
    all_entities = db.scalars(select(Entity).where(Entity.workspace_id == wid)).all(); all_edges = db.scalars(select(Edge).where(Edge.workspace_id == wid)).all(); all_activity = db.scalars(select(Activity).where(Activity.workspace_id == wid).order_by(Activity.created_at)).all(); all_memory = db.scalars(select(Memory).where(Memory.workspace_id == wid)).all()
    all_reviews = db.scalars(select(AgentReview).where(AgentReview.workspace_id == wid).order_by(AgentReview.created_at)).all()
    all_proposals = db.scalars(select(EdgeProposal).where(EdgeProposal.workspace_id == wid).order_by(EdgeProposal.created_at)).all()
    all_experiment_plans = db.scalars(select(ExperimentPlan).where(ExperimentPlan.workspace_id == wid).order_by(ExperimentPlan.created_at)).all()
    all_experiment_runs = db.scalars(select(ExperimentRun).where(ExperimentRun.workspace_id == wid).order_by(ExperimentRun.created_at)).all()
    proposal_ids = [proposal.id for proposal in all_proposals]
    all_decisions = db.scalars(select(ProposalDecision).where(
        ProposalDecision.workspace_id == wid,
        ProposalDecision.proposal_id.in_(proposal_ids),
    ).order_by(ProposalDecision.created_at)).all() if proposal_ids else []
    decision_map: dict[str, list[ProposalDecision]] = {}
    for decision in all_decisions:
        decision_map.setdefault(decision.proposal_id, []).append(decision)
    entities_by_id = {entity.id: entity for entity in all_entities}
    return {
        'format': 'episteme-research-trail-v1',
        'workspace': {'id': workspace.id, 'name': workspace.name},
        'exported_at': datetime.now(timezone.utc).isoformat(),
        'entities': [ent_out(entity) for entity in all_entities],
        'edges': [{'source': edge.source_id, 'target': edge.target_id, 'relation': edge.relation} for edge in all_edges],
        'activity': [{'action': item.action, 'detail': item.detail, 'created_at': item.created_at.isoformat()} for item in all_activity],
        'research_memory': [{'kind': item.kind, 'content': item.content} for item in all_memory],
        'agent_reviews': [review_public(review) for review in all_reviews],
        'edge_proposals': [
            proposal_public(proposal, decision_map.get(proposal.id, []), entities_by_id)
            for proposal in all_proposals
        ],
        'experiment_plans': [experiment_plan_public(plan, db) for plan in all_experiment_plans],
        'experiment_runs': [
            experiment_run_public(run, db.get(ExperimentPlan, run.plan_id), db)
            for run in all_experiment_runs
            if db.get(ExperimentPlan, run.plan_id)
        ],
    }


def report_snapshot_public(snapshot: ReportSnapshot):
    return {
        'id': snapshot.id,
        'title': snapshot.title,
        'state': snapshot.state,
        'created_at': snapshot.created_at.isoformat(),
        'published_at': snapshot.published_at.isoformat() if snapshot.published_at else None,
        'revoked_at': snapshot.revoked_at.isoformat() if snapshot.revoked_at else None,
    }


@app.post('/api/workspaces/{wid}/reports/snapshots/preview', status_code=201)
def preview_report(
    wid: str,
    data: ReportOptionsIn,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace, _ = workspace_access(wid, principal, db)
    options = data.model_dump()
    snapshot = ReportSnapshot(
        workspace_id=wid,
        created_by=principal.id,
        title=f'{workspace.name} — Research report',
        options=options,
        markdown=build_report_markdown(db, workspace, options),
        state='draft',
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return {**report_snapshot_public(snapshot), 'markdown': snapshot.markdown}


@app.get('/api/workspaces/{wid}/reports/snapshots')
def list_report_snapshots(
    wid: str,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db, owner=True)
    snapshots = db.scalars(
        select(ReportSnapshot)
        .where(ReportSnapshot.workspace_id == wid, ReportSnapshot.state != 'draft')
        .order_by(ReportSnapshot.created_at.desc())
    ).all()
    return [report_snapshot_public(snapshot) for snapshot in snapshots]


@app.get('/api/workspaces/{wid}/reports/snapshots/{snapshot_id}/download')
def download_report(
    wid: str,
    snapshot_id: str,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db)
    snapshot = db.scalar(
        select(ReportSnapshot).where(
            ReportSnapshot.id == snapshot_id,
            ReportSnapshot.workspace_id == wid,
        )
    )
    if not snapshot:
        raise HTTPException(404, 'Report snapshot not found')
    filename = re.sub(r'[^A-Za-z0-9._-]+', '-', snapshot.title).strip('-') or 'research-report'
    return Response(
        content=snapshot.markdown,
        media_type='text/markdown',
        headers={
            'Content-Disposition': f'attachment; filename="{filename}.md"',
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
        },
    )


@app.post('/api/workspaces/{wid}/reports/snapshots/{snapshot_id}/publish')
def publish_report_snapshot(
    wid: str,
    snapshot_id: str,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db, owner=True)
    snapshot = db.scalar(
        select(ReportSnapshot)
        .where(ReportSnapshot.id == snapshot_id, ReportSnapshot.workspace_id == wid)
        .with_for_update()
    )
    if not snapshot:
        raise HTTPException(404, 'Report snapshot not found')
    if snapshot.state != 'draft':
        raise HTTPException(409, 'Only a draft report snapshot can be published.')
    raw_token = secrets.token_urlsafe(32)
    snapshot.token_hash = digest(raw_token)
    snapshot.state = 'published'
    snapshot.published_at = datetime.now(timezone.utc)
    db.add(Activity(
        workspace_id=wid,
        actor_id=principal.id,
        action='Report snapshot shared',
        detail=f'Published an immutable report snapshot: {snapshot.title}',
        object_type='report_snapshot',
        object_id=snapshot.id,
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(503, 'Could not publish the report snapshot. Please try again.') from exc
    return {**report_snapshot_public(snapshot), 'token': raw_token}


@app.post('/api/workspaces/{wid}/reports/snapshots/{snapshot_id}/revoke')
def revoke_report_snapshot(
    wid: str,
    snapshot_id: str,
    principal: Principal = Depends(current),
    db: Session = Depends(get_db),
):
    workspace_access(wid, principal, db, owner=True)
    snapshot = db.scalar(
        select(ReportSnapshot)
        .where(ReportSnapshot.id == snapshot_id, ReportSnapshot.workspace_id == wid)
        .with_for_update()
    )
    if not snapshot:
        raise HTTPException(404, 'Report snapshot not found')
    if snapshot.state == 'draft':
        raise HTTPException(409, 'A draft report snapshot has not been published.')
    if snapshot.state == 'published':
        snapshot.state = 'revoked'
        snapshot.revoked_at = datetime.now(timezone.utc)
        db.add(Activity(
            workspace_id=wid,
            actor_id=principal.id,
            action='Report snapshot revoked',
            detail=f'Revoked the read-only link for: {snapshot.title}',
            object_type='report_snapshot',
            object_id=snapshot.id,
        ))
        db.commit()
    return report_snapshot_public(snapshot)


@app.get('/api/shared/{token}')
def read_shared_report(token: str, db: Session = Depends(get_db)):
    if not re.fullmatch(r'[A-Za-z0-9_-]{40,64}', token):
        raise HTTPException(404, 'Shared report not found')
    snapshot = db.scalar(
        select(ReportSnapshot).where(
            ReportSnapshot.token_hash == digest(token),
            ReportSnapshot.state == 'published',
        )
    )
    if not snapshot:
        raise HTTPException(404, 'Shared report not found')
    return JSONResponse(
        content={'title': snapshot.title, 'markdown': snapshot.markdown},
        headers={
            'Cache-Control': 'no-store',
            'X-Content-Type-Options': 'nosniff',
            'X-Robots-Tag': 'noindex, nofollow',
            'Referrer-Policy': 'no-referrer',
        },
    )


@app.get('/api/workspaces/{wid}/memory')
def research_memory(wid: str, principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace_access(wid, principal, db)
    return [{'id': m.id, 'kind': m.kind, 'content': m.content, 'created_at': m.created_at.isoformat()} for m in db.scalars(select(Memory).where(Memory.workspace_id == wid).order_by(Memory.created_at.desc())).all()]


@app.post('/api/demo')
def demo(principal: Principal = Depends(current), db: Session = Depends(get_db)):
    workspace = Workspace(name='Silhouette Analysis · Demo', owner_id=principal.id); db.add(workspace); db.flush(); db.add(Membership(workspace_id=workspace.id, user_id=principal.id, role='owner'))
    paper = Entity(workspace_id=workspace.id, type='paper', title='Silhouette Analysis (Rousseeuw, 1987)', content='A graphical aid to the interpretation and validation of cluster analysis. DOI: 10.1016/0377-0427(87)90125-7', metadata_json={'fixture': True}, position_x=80, position_y=50)
    question = Entity(workspace_id=workspace.id, type='question', title='Which clustering setup best separates the cell populations?', content='Compare silhouette scores across candidate cluster counts.', metadata_json={'fixture': True}, position_x=350, position_y=185)
    dataset = Entity(workspace_id=workspace.id, type='dataset', title='scRNA-seq cell embeddings', content='Synthetic 2D dataset for safe CPU demonstration.', metadata_json={'fixture': True}, position_x=80, position_y=320)
    suggestion = Entity(workspace_id=workspace.id, type='suggestion', title='AI experiment suggestion', content='Demo suggestion: compare silhouette scores across 2–5 clusters; inspect source evidence before approval.', metadata_json={'provider': 'fixture-demo', 'demo_output': True}, position_x=620, position_y=60)
    result = Entity(workspace_id=workspace.id, type='result', title='Previous CPU run · k=3', content='Silhouette score: 0.781 · synthetic fixture dataset.', metadata_json={'fixture_data': True, 'score': 0.781}, position_x=620, position_y=300)
    db.add_all([paper, question, dataset, suggestion, result]); db.flush()
    db.add_all([Edge(workspace_id=workspace.id, source_id=question.id, target_id=paper.id, relation='grounded_by'), Edge(workspace_id=workspace.id, source_id=question.id, target_id=dataset.id, relation='evaluated_on'), Edge(workspace_id=workspace.id, source_id=question.id, target_id=suggestion.id, relation='suggests'), Edge(workspace_id=workspace.id, source_id=question.id, target_id=result.id, relation='tested_by')])
    db.add(Activity(workspace_id=workspace.id, actor_id=principal.id, action='Demo workspace opened', detail='Sample papers, question, AI suggestion, and result (fixture data).')); db.commit()
    return {'id': workspace.id, 'name': workspace.name, 'role': 'owner'}

from .research_chat import install_chat
install_chat(app, current, workspace_access)


from .paper_api import install_papers
install_papers(app, current, workspace_access, source_public, validate_reference_url)

from .agent_accuracy import experiment_preflight
from .experiment_memory import configuration_diff
from .agent_learning import safe_context, safe_edge_evidence
from .team_api import install_team
install_team(app, current, workspace_access)

from .agent_learning import install_learning
install_learning(app, current, workspace_access)
