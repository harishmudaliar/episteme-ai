"""Workspace-authorized paper workflows layered on the existing source/graph APIs."""
import os
import json
import hashlib
from pathlib import Path
from typing import Literal
from fastapi import Depends, HTTPException, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from .db import get_db
from .models import Source, SourcePassage, Entity, Edge, Job, Workspace, Activity, uid, now
from .paper_models import PaperIdentity, PaperAnalysis, PaperPoint, PaperConnectionRun, PaperConnection
from .paper_metadata import lookup_doi, normalize_doi
from .paper_workflows import evidence_for, validate_citations, fingerprint, RELATIONS, recover_paper_jobs


def identities(doi='',digest=''):
    return ([('doi',doi)] if doi else [])+([('pdf',digest)] if digest else [])


def duplicate_for(db,wid,doi='',digest=''):
    for kind,value in identities(doi,digest):
        item=db.scalar(select(PaperIdentity).where(PaperIdentity.workspace_id==wid,PaperIdentity.kind==kind,PaperIdentity.value==value))
        if item:
            source=db.scalar(select(Source).join(Entity,Entity.id==Source.entity_id).where(Source.id==item.source_id,Source.workspace_id==wid))
            if source:return source
            db.delete(item);db.flush()
    return None


def register_identity(db,source):
    for kind,value in identities(source.doi,source.fingerprint if source.kind=='pdf' else ''):
        found=db.scalar(select(PaperIdentity.id).where(PaperIdentity.workspace_id==source.workspace_id,PaperIdentity.kind==kind,PaperIdentity.value==value))
        if not found:db.add(PaperIdentity(workspace_id=source.workspace_id,source_id=source.id,kind=kind,value=value))


def save_abstract(db,source,text):
    source.abstract=text.strip()
    for ordinal,start in enumerate(range(0,len(source.abstract),1800)):
        db.add(SourcePassage(source_id=source.id,page_number=1,ordinal=ordinal,text=source.abstract[start:start+1800],section='Abstract'))


class PaperIn(BaseModel):
    mode: Literal['manual','reference'] = 'manual'
    title: str = Field(default='',max_length=500)
    authors: str = Field(default='',max_length=4000)
    year: str = Field(default='',max_length=20)
    doi: str = Field(default='',max_length=500)
    url: str = Field(default='',max_length=2000)
    abstract: str = Field(default='',max_length=20000)


class AnalyzeIn(BaseModel):
    excerpt_ids: list[str] = Field(default_factory=list,max_length=40)
    use_memory: bool = True
    question_id: str | None = None


class AbstractIn(BaseModel):
    text: str = Field(min_length=1,max_length=20000)


class FindIn(BaseModel):
    source_ids: list[str] = Field(min_length=1,max_length=8)
    point_id: str | None = None
    use_memory: bool = True


class DecisionIn(BaseModel):
    action: Literal['accept','edit','dismiss']
    relation: RELATIONS | None = None
    explanation: str | None = Field(default=None,min_length=1,max_length=4000)
    reason: str = Field(min_length=1,max_length=2000)


def analysis_out(db,row):
    if not row:return None
    from .agent_learning import target_info
    try:target_info(db,row.workspace_id,'analysis',row.id)
    except ValueError:
        return {'id':row.id,'source_id':row.source_id,'mode':row.mode,'status':'stale','provider':row.provider,'result':{},'key_points':[],'error':'Stored evidence changed or became unavailable. Reanalyze current text.'}
    points=list(db.scalars(select(PaperPoint).where(PaperPoint.analysis_id==row.id).order_by(PaperPoint.id)))
    return {'id':row.id,'source_id':row.source_id,'mode':row.mode,'status':row.status,'provider':row.provider,
            'error':row.error,'result':row.result,'created_at':row.created_at.isoformat(),'updated_at':row.updated_at.isoformat(),
            'key_points':[{'id':p.id,'title':p.title,'type':p.type,'explanation':p.explanation,'citations':p.citations,
                           'node_id':p.node_id if p.node_id and db.get(Entity,p.node_id) else None} for p in points]}


def enqueue(db,row,kind):
    job=Job(workspace_id=row.workspace_id,kind=kind,payload={'object_id':row.id})
    db.add(job);db.flush();row.job_id=job.id;row.status='pending';row.error='';row.updated_at=now();db.commit()


def install_papers(app,current,access,source_public,validate_url):
    base='/api/workspaces/{wid}/papers'

    def source_owned(db,wid,sid,user,write=False):
        access(wid,user,db,write=write)
        source=db.scalar(select(Source).join(Entity,Entity.id==Source.entity_id).where(Source.id==sid,Source.workspace_id==wid,Source.kind.in_(['paper','pdf'])))
        if not source:raise HTTPException(404,'Paper not found')
        return source

    def analysis_owned(db,wid,aid,user,write=False):
        row=db.get(PaperAnalysis,aid)
        if not row or row.workspace_id!=wid:raise HTTPException(404,'Analysis not found')
        source_owned(db,wid,row.source_id,user,write)
        return row

    @app.get(base+'/lookup')
    def lookup(wid:str,identifier:str,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db,write=True)
        try:return lookup_doi(identifier)
        except ValueError as exc:raise HTTPException(422,str(exc)) from None

    @app.post(base,status_code=201)
    def create(wid:str,data:PaperIn,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db,write=True)
        values=data.model_dump();origin='manual'
        try:
            if data.mode=='reference':
                identifier=data.doi or data.url
                if not identifier:raise ValueError('Enter a DOI or paper link.')
                if data.doi or 'doi.org/' in data.url.lower():values.update(lookup_doi(identifier));origin='crossref'
                elif data.url:validate_url(data.url)
            doi=normalize_doi(values['doi']) if values['doi'] else ''
        except ValueError as exc:raise HTTPException(422,str(exc)) from None
        url=validate_url(values['url']) if values.get('url') else ''
        if not values['title'].strip():
            if data.mode=='manual':raise HTTPException(422,'Enter a paper title.')
            values['title']=url or doi
        db.scalar(select(Workspace).where(Workspace.id==wid).with_for_update())
        existing=duplicate_for(db,wid,doi)
        if existing:return {**source_public(existing,db.get(Entity,existing.entity_id)),'duplicate':True}
        entity=Entity(workspace_id=wid,type='paper',title=values['title'].strip(),content=values['abstract'][:4000],metadata_json={'source':True})
        db.add(entity);db.flush()
        source=Source(workspace_id=wid,entity_id=entity.id,kind='paper',status='ready',doi=doi,url=url,
            authors=values['authors'],year=values['year'],venue=values.get('venue',''),metadata_origin=origin,ingestion_progress=100)
        db.add(source);db.flush();save_abstract(db,source,values['abstract']);register_identity(db,source)
        db.add(Activity(workspace_id=wid,actor_id=user.id,action='Paper added',detail=entity.title,object_type='source',object_id=source.id))
        try:db.commit()
        except IntegrityError:
            db.rollback();existing=duplicate_for(db,wid,doi)
            if existing:return {**source_public(existing,db.get(Entity,existing.entity_id)),'duplicate':True}
            raise HTTPException(409,'Another paper was added. Refresh and open the existing record.')
        return source_public(source,entity)

    @app.post(base+'/{sid}/pdf')
    async def attach(wid:str,sid:str,upload:UploadFile=File(...),user=Depends(current),db=Depends(get_db)):
        source=source_owned(db,wid,sid,user,True)
        db.scalar(select(Source).where(Source.id==sid).with_for_update())
        if source.status in ('queued','processing'):raise HTTPException(409,'Wait for the current upload to finish.')
        if source.kind=='pdf' and source.status=='ready':raise HTTPException(409,'This paper already has extracted PDF text. Open its existing evidence.')
        name=Path((upload.filename or '').replace('\\','/')).name[:500]
        data=await upload.read(20*1024*1024+1)
        if len(data)>20*1024*1024:raise HTTPException(413,'PDF exceeds the 20 MB limit.')
        if not name.lower().endswith('.pdf') or not data.startswith(b'%PDF-'):raise HTTPException(415,'Choose a valid PDF file.')
        digest=hashlib.sha256(data).hexdigest();existing=duplicate_for(db,wid,digest=digest)
        if existing and existing.id!=sid:return {**source_public(existing,db.get(Entity,existing.entity_id)),'duplicate':True}
        root=Path(os.getenv('SOURCE_STORAGE_DIR','./data/sources')).resolve()/wid/sid
        root.mkdir(parents=True,exist_ok=True);path=root/(uid()+'.pdf');path.write_bytes(data)
        source.kind='pdf';source.status='queued';source.error='';source.fingerprint=digest
        source.storage_path=str(path);source.original_name=name;source.mime_type='application/pdf';source.ingestion_progress=0;source.updated_at=now()
        register_identity(db,source)
        db.add(Job(workspace_id=wid,kind='ingest_source',payload={'source_id':sid,'fingerprint':digest}))
        try:db.commit()
        except IntegrityError:
            db.rollback();raise HTTPException(409,'This PDF was added concurrently. Refresh and open the existing paper.')
        return source_public(source,db.get(Entity,source.entity_id))

    @app.get(base+'/{sid}/analysis')
    def latest(wid:str,sid:str,user=Depends(current),db=Depends(get_db)):
        source=source_owned(db,wid,sid,user);recover_paper_jobs(db)
        row=db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id==sid).order_by(PaperAnalysis.created_at.desc()))
        evidence,limited=evidence_for(db,[source])
        mode='metadata_only' if not evidence else 'abstract' if all(e['section']=='Abstract' for e in evidence) else 'excerpts' if limited else 'full_text'
        return {'availability':mode,'passage_count':len(evidence),'analysis':analysis_out(db,row)}

    @app.post(base+'/{sid}/abstract')
    def add_abstract(wid:str,sid:str,data:AbstractIn,user=Depends(current),db=Depends(get_db)):
        source=source_owned(db,wid,sid,user,True)
        db.scalar(select(Source).where(Source.id==sid).with_for_update())
        if source.abstract:raise HTTPException(409,'This paper already has an abstract. Select excerpts or upload its PDF.')
        if not data.text.strip():raise HTTPException(422,'Enter abstract text.')
        save_abstract(db,source,data.text);source.updated_at=now();db.commit()
        return source_public(source,db.get(Entity,source.entity_id))

    @app.post(base+'/{sid}/analyze')
    def analyze(wid:str,sid:str,data:AnalyzeIn,user=Depends(current),db=Depends(get_db)):
        source=source_owned(db,wid,sid,user,True);recover_paper_jobs(db)
        db.scalar(select(Source).where(Source.id==sid).with_for_update())
        active=db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id==sid,PaperAnalysis.status.in_(['pending','analyzing'])))
        if active:return analysis_out(db,active)
        if source.status!='ready':raise HTTPException(409,'Wait for PDF extraction, or retry the failed upload first.')
        question=''
        if data.question_id:
            chosen=db.scalar(select(Entity).where(Entity.id==data.question_id,Entity.workspace_id==wid,Entity.type=='question'))
            if not chosen:raise HTTPException(404,'Research question is unavailable.')
            question=chosen.title+' '+chosen.content
        evidence,limited=evidence_for(db,[source],data.excerpt_ids,question=question)
        if data.excerpt_ids and set(data.excerpt_ids)!={e['excerpt_id'] for e in evidence}:
            raise HTTPException(404,'A selected excerpt is unavailable or belongs to another paper.')
        if not evidence:raise HTTPException(422,'Provide a text-readable PDF or abstract before analyzing this metadata-only paper.')
        mode='excerpts' if data.excerpt_ids or limited else 'abstract' if all(e['section']=='Abstract' for e in evidence) else 'full_text'
        from .agent_learning import retrieve_feedback, conditions_for_paper
        from .agent_accuracy import PROMPT_VERSION
        payload={'source_id':sid,'mode':mode,'evidence':evidence,'use_memory':data.use_memory,'prompt_version':PROMPT_VERSION,'research_question':question}
        payload['feedback_ids']=[m['id'] for m in retrieve_feedback(db,wid,'paper',conditions_for_paper(payload),data.use_memory)]
        digest=fingerprint(payload)
        row=db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id==sid,PaperAnalysis.input_hash==digest))
        if row and row.status!='failed':return analysis_out(db,row)
        if not row:
            row=PaperAnalysis(workspace_id=wid,source_id=sid,created_by=user.id,input_hash=digest,mode=mode,input_json=payload,provider=os.getenv('AI_PROVIDER','demo'))
            db.add(row)
        else:row.created_by=user.id;row.provider=os.getenv('AI_PROVIDER','demo')
        try:db.flush();enqueue(db,row,'paper_analysis')
        except IntegrityError:
            db.rollback();row=db.scalar(select(PaperAnalysis).where(PaperAnalysis.source_id==sid,PaperAnalysis.status.in_(['pending','analyzing'])))
            if not row:raise HTTPException(409,'Analysis changed concurrently. Refresh the paper.')
        return analysis_out(db,row)

    @app.post(base+'/analyses/{aid}/points/{pid}/save')
    def save_point(wid:str,aid:str,pid:str,user=Depends(current),db=Depends(get_db)):
        analysis=analysis_owned(db,wid,aid,user,True)
        point=db.scalar(select(PaperPoint).where(PaperPoint.id==pid,PaperPoint.analysis_id==aid).with_for_update())
        if not point or analysis.status!='completed':raise HTTPException(404,'Completed key point not found')
        if point.node_id and db.get(Entity,point.node_id):return {'node_id':point.node_id,'already_saved':True}
        validate_citations(db,[c['excerpt_id'] for c in point.citations],analysis.input_json['evidence'],wid)
        source=db.get(Source,analysis.source_id)
        node=Entity(workspace_id=wid,type='note',title=point.title,
            content=('AI-suggested question: ' if point.type=='question' else '')+point.explanation,
            metadata_json={'paper_point_id':pid,'point_type':point.type,'source_id':source.id,'citations':point.citations})
        db.add(node);db.flush();point.node_id=node.id
        db.add(Edge(workspace_id=wid,source_id=node.id,target_id=source.entity_id,relation='derived_from',
                    evidence_json={'explanation':'Selected key point extracted from this paper.','citations':point.citations,'analysis_id':aid}))
        db.add(Activity(workspace_id=wid,actor_id=user.id,action='Paper key point saved',detail=point.title,object_type='entity',object_id=node.id))
        db.commit();return {'node_id':node.id,'already_saved':False}

    @app.post(base+'/connections/find')
    def find(wid:str,data:FindIn,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db,write=True);recover_paper_jobs(db)
        ids=list(dict.fromkeys(data.source_ids));sources=[source_owned(db,wid,sid,user,True) for sid in ids]
        if any(s.status!='ready' for s in sources):raise HTTPException(409,'Wait until each selected paper is ready.')
        anchor=None
        if data.point_id:
            point=db.get(PaperPoint,data.point_id)
            if not point:raise HTTPException(404,'Key point not found')
            analysis=analysis_owned(db,wid,point.analysis_id,user,True)
            if analysis.source_id not in ids:raise HTTPException(422,'Include the key point paper in the selection.')
            if not point.node_id or not db.get(Entity,point.node_id):raise HTTPException(422,'Save the selected key point to the graph before finding its connections.')
            anchor=point.node_id
        # Reserve per-paper evidence to avoid one long paper consuming the whole context.
        evidence=[]
        for source in sources:
            passages,_=evidence_for(db,[source],budget=10000)
            if not passages:raise HTTPException(422,'Each paper needs extracted text or an abstract before finding evidence connections.')
            evidence.extend(passages)
        nodes=[];entity_sources={s.entity_id:s.id for s in sources}
        for n in db.scalars(select(Entity).where(Entity.workspace_id==wid).order_by(Entity.created_at.desc()).limit(300)):
            sid=entity_sources.get(n.id) or n.metadata_json.get('source_id')
            if n.id not in entity_sources and sid not in ids and n.type not in ('question','method','dataset'):continue
            nodes.append({'id':n.id,'type':n.type,'title':n.title,'content':n.content[:2000],'source_id':sid,
                          'citations':n.metadata_json.get('citations',[])})
        from .agent_learning import retrieve_feedback, conditions_for_paper
        from .agent_accuracy import PROMPT_VERSION
        payload={'source_ids':ids,'anchor_node_id':anchor,'nodes':nodes,'evidence':evidence,'use_memory':data.use_memory,'prompt_version':PROMPT_VERSION}
        payload['feedback_ids']=[m['id'] for m in retrieve_feedback(db,wid,'graph',conditions_for_paper(payload),data.use_memory)]
        digest=fingerprint(payload);row=db.scalar(select(PaperConnectionRun).where(PaperConnectionRun.workspace_id==wid,PaperConnectionRun.input_hash==digest))
        if row and row.status!='failed':return {'id':row.id,'status':row.status}
        if not row:
            row=PaperConnectionRun(workspace_id=wid,created_by=user.id,input_hash=digest,source_ids=ids,input_json=payload,provider=os.getenv('AI_PROVIDER','demo'));db.add(row)
        else:row.created_by=user.id;row.provider=os.getenv('AI_PROVIDER','demo')
        try:db.flush();enqueue(db,row,'paper_connections')
        except IntegrityError:
            db.rollback();row=db.scalar(select(PaperConnectionRun).where(PaperConnectionRun.workspace_id==wid,PaperConnectionRun.input_hash==digest))
            if not row:raise HTTPException(409,'Connection search changed. Refresh and retry.')
        return {'id':row.id,'status':row.status}

    @app.get(base+'/{sid}/connections')
    def list_connections(wid:str,sid:str,user=Depends(current),db=Depends(get_db)):
        source_owned(db,wid,sid,user);recover_paper_jobs(db)
        runs=[r for r in db.scalars(select(PaperConnectionRun).where(PaperConnectionRun.workspace_id==wid).order_by(PaperConnectionRun.created_at.desc()).limit(100)) if sid in r.source_ids]
        result=[]
        for run in runs:
            # Current permissions and source existence apply to BOTH sides on every reopen.
            if any(not db.scalar(select(Source.id).join(Entity,Entity.id==Source.entity_id).where(Source.id==other,Source.workspace_id==wid)) for other in run.source_ids):continue
            suggestions=[]
            for p in db.scalars(select(PaperConnection).where(PaperConnection.run_id==run.id).order_by(PaperConnection.id)):
                left,right=db.get(Entity,p.source_id),db.get(Entity,p.target_id)
                if not left or not right:continue
                try:validate_citations(db,[c['excerpt_id'] for c in p.citations],run.input_json['evidence'],wid)
                except ValueError:continue
                suggestions.append({'id':p.id,'source_id':p.source_id,'target_id':p.target_id,'source_title':left.title,'target_title':right.title,
                    'relation':p.relation,'explanation':p.explanation,'context':p.context,'citations':p.citations,'status':p.status,'decisions':p.decisions,'edge_id':p.edge_id})
            result.append({'id':run.id,'status':run.status,'provider':run.provider,'error':run.error,'suggestions':suggestions})
        return result

    @app.post(base+'/connections/{pid}/decision')
    def decide(wid:str,pid:str,data:DecisionIn,user=Depends(current),db=Depends(get_db)):
        access(wid,user,db,write=True)
        proposal=db.scalar(select(PaperConnection).where(PaperConnection.id==pid).with_for_update())
        run=db.get(PaperConnectionRun,proposal.run_id) if proposal else None
        if not run or run.workspace_id!=wid:raise HTTPException(404,'Connection suggestion not found')
        for sid in run.source_ids:source_owned(db,wid,sid,user,True)
        if proposal.status!='proposed':return {'status':proposal.status,'edge_id':proposal.edge_id}
        if not data.reason.strip():raise HTTPException(422,'Add a review reason.')
        validate_citations(db,[c['excerpt_id'] for c in proposal.citations],run.input_json['evidence'],wid)
        previous_value={'relation':proposal.relation,'explanation':proposal.explanation}
        if data.relation:proposal.relation=data.relation
        if data.explanation:proposal.explanation=data.explanation
        if data.action=='accept':
            for node_id in (proposal.source_id,proposal.target_id):
                node=db.get(Entity,node_id)
                if not node or node.workspace_id!=wid:raise HTTPException(404,'Graph endpoint is no longer available')
            edge=db.scalar(select(Edge).where(Edge.workspace_id==wid,Edge.source_id==proposal.source_id,Edge.target_id==proposal.target_id,Edge.relation==proposal.relation))
            if not edge:
                edge=Edge(workspace_id=wid,source_id=proposal.source_id,target_id=proposal.target_id,relation=proposal.relation);db.add(edge)
            edge.evidence_json={'signal_type':'researcher_decision','scientific_truth_verified':False,'explanation':proposal.explanation,'context':proposal.context,'citations':proposal.citations,'proposal_id':proposal.id,'reviewer_id':user.id}
            db.flush();proposal.edge_id=edge.id;proposal.status='accepted'
        elif data.action=='dismiss':proposal.status='dismissed'
        proposal.decisions=[*proposal.decisions,{'action':data.action,'reason':data.reason,'actor_id':user.id,'created_at':now().isoformat(),'relation':proposal.relation,'explanation':proposal.explanation}]
        from .agent_learning import save_feedback
        memory=save_feedback(db,wid,user.id,'graph','connection',proposal.id,{'accept':'accepted','edit':'corrected','dismiss':'rejected'}[data.action],data.reason)
        memory.content={**memory.content,'old_value':previous_value,'corrected_value':json.dumps({'relation':proposal.relation,'explanation':proposal.explanation}) if data.action=='edit' else None}
        db.add(Activity(workspace_id=wid,actor_id=user.id,action='Paper connection '+data.action,detail=data.reason,object_type='entity',object_id=proposal.source_id));db.commit()
        return {'status':proposal.status,'edge_id':proposal.edge_id}
