"""Persistent database queue worker; run as a separate compose service."""
import time
from datetime import datetime,timezone
from sqlalchemy import select,func
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from .db import SessionLocal
from .models import Job,Entity,Edge,Memory,Activity,Source,SourcePassage,DatasetVersion
import numpy as np
import csv,hashlib,os
from pathlib import Path
def infer_column(values):
 vals=[str(v).strip() for v in values if v is not None and str(v).strip()!='']
 if not vals:return 'empty'
 low={v.lower() for v in vals}
 if low.issubset({'true','false','yes','no','0','1'}):return 'boolean'
 try:
  for v in vals:int(v)
  return 'integer'
 except ValueError:pass
 try:
  for v in vals:float(v)
  return 'number'
 except ValueError:pass
 return 'string'

def ingest_source(job,db):
 source=db.scalar(select(Source).where(Source.id==job.payload.get('source_id'),Source.workspace_id==job.workspace_id))
 if not source:raise ValueError('Source record was not found in its workspace.')
 source.status='processing';source.ingestion_progress=5;source.error='';db.add(Activity(workspace_id=job.workspace_id,action='Source ingestion processing',detail=source.original_name or source.kind,object_type='source',object_id=source.id));db.commit()
 entity=db.get(Entity,source.entity_id)
 if source.kind=='pdf':
  try:import pymupdf
  except ImportError:raise ValueError('PDF extraction is unavailable in this worker image.')
  try:document=pymupdf.open(source.storage_path)
  except Exception as exc:raise ValueError('PDF could not be read. It may be scanned, damaged, or unreadable; add a manual reference or upload a readable PDF.') from exc
  try:
   if document.page_count>500:raise ValueError('PDF exceeds the 500-page extraction limit.')
   extracted=[];passage_count=0;total=0
   for index,page in enumerate(document):
    if index%5==0:
     source.ingestion_progress=5+int(85*index/max(1,document.page_count));db.commit()
    text=page.get_text('text')[:12000].strip()
    if not text:continue
    total+=len(text)
    for part in [p.strip() for p in text.split('\n\n') if p.strip()]:
     for start in range(0,len(part),1800):
      chunk=part[start:start+1800]
      extracted.append(SourcePassage(source_id=source.id,page_number=index+1,ordinal=passage_count,text=chunk));passage_count+=1
      if passage_count>=10000 or total>2_000_000:break
     if passage_count>=10000 or total>2_000_000:break
    if passage_count>=10000 or total>2_000_000:break
   if not extracted:raise ValueError('No text could be extracted. This PDF may be scanned or unreadable; upload a text-based PDF or add a manual reference.')
   db.add_all(extracted)
   if entity and not entity.content:entity.content=' '.join(p.text for p in extracted[:2])[:500]
  finally:document.close()
 elif source.kind=='csv':
  file_path=job.payload.get('storage_path') or source.storage_path
  fingerprint=job.payload.get('fingerprint') or source.fingerprint
  path=Path(file_path)
  if not path.is_file():raise ValueError('The original CSV file is unavailable to the worker.')
  with path.open('r',encoding='utf-8-sig',newline='') as handle:
   reader=csv.reader(handle)
   try:headers=next(reader)
   except StopIteration:raise ValueError('CSV is empty and has no header row.')
   if not headers:raise ValueError('CSV has no columns.')
   if len(headers)>50:raise ValueError('CSV exceeds the 50-column processing limit.')
   headers=[str(v).strip()[:120] or f'column_{i+1}' for i,v in enumerate(headers)]
   rows=[];columns=[[] for _ in headers]
   for row_num,row in enumerate(reader):
    if row_num>=5000:break
    row=(row+['']*len(headers))[:len(headers)]
    for i,value in enumerate(row):columns[i].append(value)
    if len(rows)<20:rows.append({headers[i]:row[i] for i in range(len(headers))})
   schema=[{'name':headers[i],'type':infer_column(columns[i])} for i in range(len(headers))]
   if not any(columns):raise ValueError('CSV contains headers but no data rows.')
  if fingerprint and not db.scalar(select(DatasetVersion.id).where(DatasetVersion.source_id==source.id,DatasetVersion.fingerprint==fingerprint)):
   version=job.payload.get('version') or (db.scalar(select(func.max(DatasetVersion.version)).where(DatasetVersion.source_id==source.id)) or 0)+1
   numeric=[i for i,c in enumerate(schema) if c['type'] in ('integer','number')]
   missing_rows={headers[i]:[j for j,v in enumerate(columns[i]) if str(v).strip().lower() in ('','na','nan','null','none','n/a')] for i in numeric}
   incomplete=set().union(*(set(v) for v in missing_rows.values())) if missing_rows else set()
   diagnostics={'missing_cells':sum(len(v) for v in missing_rows.values()),'complete_numeric_rows':len(columns[0])-len(incomplete),'numeric_missing_rows':missing_rows,'inspected_rows':len(columns[0])}
   db.add(DatasetVersion(workspace_id=job.workspace_id,source_id=source.id,version=version,fingerprint=fingerprint,storage_path=str(path),original_name=job.payload.get('original_name') or source.original_name,diagnostics=diagnostics,columns=schema,preview=rows,row_count=min(len(columns[0]),5000)))
 elif source.kind in ('paper','webpage','repository'):
  # References are deliberately not fetched; users can edit and search their manual metadata.
  pass
 else:raise ValueError('Unsupported source kind.')
 source.status='ready';source.ingestion_progress=100;source.error='';source.updated_at=datetime.now(timezone.utc)
 db.add(Activity(workspace_id=job.workspace_id,action='Source ingestion ready',detail=entity.title if entity else source.id,object_type='source',object_id=source.id))
 job.result={'source_id':source.id,'status':'ready','fingerprint':source.fingerprint or None};job.status='completed';job.finished_at=datetime.now(timezone.utc);db.commit()

def execute(job,db):
 if job.kind in ('paper_analysis','paper_connections'):
  from .paper_workflows import run_paper_job
  run_paper_job(job,db);return
 if job.kind=='ingest_source':
  ingest_source(job,db);return
 if job.kind in ('experiment','whatif'):
  vals=job.payload.get('values') if job.kind=='whatif' else [job.payload.get('clusters',3)]
  rng=np.random.RandomState(17); data=np.r_[rng.normal([0,0],.55,(40,2)),rng.normal([3,3],.55,(40,2)),rng.normal([0,4],.55,(40,2))]
  results=[]
  for k in vals:
   k=max(2,min(int(k),8)); labels=KMeans(n_clusters=k,random_state=17,n_init=10).fit_predict(data); results.append({'clusters':k,'silhouette':round(float(silhouette_score(data,labels)),4)})
  payload={'provider':'scikit-learn-cpu','fixture_data':True,'results':results,'best':max(results,key=lambda x:x['silhouette']),'dataset_versions':job.payload.get('dataset_versions',[])}
  run=Entity(workspace_id=job.workspace_id,type='run',title=f'{job.kind.title()} · completed',content=f"Evaluated {len(results)} cluster-count variant(s) using a CPU worker.",metadata_json={'job_id':job.id,'provider':payload['provider'],'fixture_data':True,'dataset_versions':payload['dataset_versions']});db.add(run);db.flush()
  ent=Entity(workspace_id=job.workspace_id,type='result',title='CPU clustering result',content=f"Best silhouette {payload['best']['silhouette']} at k={payload['best']['clusters']}; synthetic fixture dataset.",metadata_json=payload);db.add(ent);db.flush()
  question_id=job.payload.get('question_id')
  if question_id:
   question=db.get(Entity,question_id)
   if question and question.workspace_id==job.workspace_id:db.add(Edge(workspace_id=job.workspace_id,source_id=question.id,target_id=run.id,relation='tested_by'))
  db.add(Edge(workspace_id=job.workspace_id,source_id=run.id,target_id=ent.id,relation='produced'))
  db.add(Memory(workspace_id=job.workspace_id,job_id=job.id,kind=job.kind,content=payload));db.add(Activity(workspace_id=job.workspace_id,action='Experiment completed',detail=ent.title,object_type='entity',object_id=run.id))
  job.result=payload;job.status='completed';job.finished_at=datetime.now(timezone.utc);db.commit()
def main():
 while True:
  db=SessionLocal()
  try:
   from .paper_workflows import recover_paper_jobs
   recover_paper_jobs(db)
   from .team_api import advance_pending
   advance_pending(db)
   job=db.scalar(select(Job).where(Job.status=='queued').order_by(Job.created_at).with_for_update(skip_locked=True).limit(1))
   if job:
    job.status='running';db.commit()
    try:execute(job,db)
    except Exception as exc:
     job_id=job.id;db.rollback();job=db.get(Job,job_id)
     job.status='failed';job.error=str(exc);job.finished_at=datetime.now(timezone.utc)
     if job.kind=='ingest_source':
      source=db.scalar(select(Source).where(Source.id==job.payload.get('source_id'),Source.workspace_id==job.workspace_id))
      if source:
       source.status='failed';source.error=str(exc)[:2000];source.updated_at=datetime.now(timezone.utc)
       db.add(Activity(workspace_id=job.workspace_id,action='Source ingestion failed',detail=source.error[:1000],object_type='source',object_id=source.id))
     db.commit()
   else:time.sleep(1)
  except Exception as exc:
   db.rollback();print(f'Worker database poll failed: {exc}',flush=True);time.sleep(3)
  finally:db.close()
if __name__=='__main__':main()
