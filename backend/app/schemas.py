from pydantic import BaseModel,ConfigDict,EmailStr,Field,field_validator,model_validator
from typing import Literal
class SignUpIn(BaseModel):
 name:str=Field(min_length=1,max_length=180); email:EmailStr; password:str=Field(min_length=8,max_length=256); confirm_password:str=Field(min_length=8,max_length=256)
 @field_validator('name',mode='before')
 @classmethod
 def trim_name(cls,v):return v.strip() if isinstance(v,str) else v
 @field_validator('email',mode='before')
 @classmethod
 def normalize_email(cls,v):return v.strip().lower() if isinstance(v,str) else v
 @model_validator(mode='after')
 def passwords_match(self):
  if self.password!=self.confirm_password:raise ValueError('Passwords do not match')
  return self
class SignInIn(BaseModel):
 email:EmailStr;password:str=Field(min_length=1,max_length=256)
 @field_validator('email',mode='before')
 @classmethod
 def normalize_email(cls,v):return v.strip().lower() if isinstance(v,str) else v
class WorkspaceIn(BaseModel):
 name:str=Field(min_length=1,max_length=180)
 @field_validator('name',mode='before')
 @classmethod
 def trim_name(cls,v):return v.strip() if isinstance(v,str) else v
GraphNodeType=Literal['question','note','topic','method','paper','dataset','webpage','code','suggestion','run','result']
GraphRelationType=Literal['related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures','contrasts_with','uses_same_method','uses_same_dataset','extends','related_to']

class PositionIn(BaseModel):
 x:float=Field(ge=-1000000,le=1000000)
 y:float=Field(ge=-1000000,le=1000000)

class EntityIn(BaseModel):
 type:GraphNodeType
 title:str=Field(min_length=1,max_length=500)
 content:str=''
 position:PositionIn|None=None
 @field_validator('title',mode='before')
 @classmethod
 def trim_title(cls,v):return v.strip() if isinstance(v,str) else v

class EntityUpdate(BaseModel):
 type:GraphNodeType|None=None
 title:str|None=Field(default=None,min_length=1,max_length=500)
 content:str|None=None
 position:PositionIn|None=None
 @field_validator('title',mode='before')
 @classmethod
 def trim_title(cls,v):return v.strip() if isinstance(v,str) else v

class EdgeIn(BaseModel):
 source_id:str
 target_id:str
 relation:GraphRelationType='related'

class EdgeUpdate(BaseModel):
 relation:GraphRelationType
class SourceUpdate(BaseModel):
 notes:str|None=None
 tags:list[str]|None=None
 title:str|None=Field(default=None,min_length=1,max_length=500)
 authors:str|None=None
 year:str|None=Field(default=None,max_length=20)
 venue:str|None=Field(default=None,max_length=500)
 doi:str|None=Field(default=None,max_length=500)
 url:str|None=None
 @field_validator('tags',mode='before')
 @classmethod
 def clean_tags(cls,v):
  if v is None:return v
  if not isinstance(v,list):raise ValueError('Tags must be a list')
  return list(dict.fromkeys(str(x).strip()[:50] for x in v if str(x).strip()))[:30]
 @field_validator('title','authors','year','venue','doi','url','notes',mode='before')
 @classmethod
 def trim_source_text(cls,v):return v.strip() if isinstance(v,str) else v
class WhatIfIn(BaseModel): parameter:str='clusters'; values:list[int]=[2,3,4,5]
class MemberIn(BaseModel):
 email:EmailStr
 role:str=Field(pattern='^(editor|viewer)$')
 @field_validator('email',mode='before')
 @classmethod
 def normalize_email(cls,v):return v.strip().lower() if isinstance(v,str) else v

class ProposalDecisionIn(BaseModel):
 action:Literal['accept','edit','dismiss']
 reason:str=Field(min_length=1,max_length=2000)
 relation:GraphRelationType|None=None
 explanation:str|None=Field(default=None,min_length=1,max_length=4000)
 @field_validator('reason','explanation',mode='before')
 @classmethod
 def trim_decision_text(cls,v):return v.strip() if isinstance(v,str) else v
 @model_validator(mode='after')
 def validate_edit(self):
  if self.action=='edit' and (self.relation is None or self.explanation is None):
   raise ValueError('Editing a proposal requires a relation and explanation.')
  if self.action!='edit' and (self.relation is not None or self.explanation is not None):
   raise ValueError('Relation and explanation can only be supplied when editing.')
  return self

EvaluationMetric=Literal['silhouette','calinski_harabasz','davies_bouldin']
class ClusteringConfiguration(BaseModel):
 model_config=ConfigDict(extra='forbid')
 dataset_mode:Literal['demo','csv_version']
 dataset_version_id:str|None=None
 feature_columns:list[str]=Field(min_length=1,max_length=50)
 preprocessing:Literal['none','standardize','minmax']='standardize'
 missing_value_strategy:Literal['drop_rows','mean_impute']='mean_impute'
 method:Literal['kmeans']='kmeans'
 cluster_count:int=Field(ge=2,le=20)
 random_seed:int=Field(ge=0,le=4294967295)
 evaluation_metrics:list[EvaluationMetric]=Field(min_length=1,max_length=3)
 @field_validator('feature_columns',mode='before')
 @classmethod
 def clean_feature_columns(cls,v):
  if isinstance(v,list):return list(dict.fromkeys(item.strip() for item in v if isinstance(item,str) and item.strip()))
  return v
 @field_validator('evaluation_metrics',mode='before')
 @classmethod
 def clean_metrics(cls,v):
  if isinstance(v,list):return list(dict.fromkeys(v))
  return v
 @model_validator(mode='after')
 def validate_dataset_selection(self):
  if self.dataset_mode=='demo' and self.dataset_version_id is not None:
   raise ValueError('The demo dataset does not use a CSV dataset version ID.')
  if self.dataset_mode=='csv_version' and not self.dataset_version_id:
   raise ValueError('Select an exact saved CSV dataset version.')
  return self

class ExperimentPlanProposalIn(BaseModel):
 model_config=ConfigDict(extra='forbid')
 question_id:str
 dataset_mode:Literal['demo','csv_version']
 dataset_version_id:str|None=None
 @model_validator(mode='after')
 def validate_dataset_selection(self):
  if self.dataset_mode=='demo' and self.dataset_version_id is not None:
   raise ValueError('The demo dataset does not use a CSV dataset version ID.')
  if self.dataset_mode=='csv_version' and not self.dataset_version_id:
   raise ValueError('Select an exact saved CSV dataset version.')
  return self

class ExperimentWhatIfIn(BaseModel):
 model_config=ConfigDict(extra='forbid')
 apply_suggested_fix:bool=False
 reason:str=Field(default='Create a what-if proposal from this completed run.',min_length=1,max_length=2000)
 @field_validator('reason',mode='before')
 @classmethod
 def trim_reason(cls,v):return v.strip() if isinstance(v,str) else v

class ExperimentPlanEditIn(BaseModel):
 model_config=ConfigDict(extra='forbid')
 configuration:ClusteringConfiguration
 reason:str=Field(min_length=1,max_length=2000)
 @field_validator('reason',mode='before')
 @classmethod
 def trim_reason(cls,v):return v.strip() if isinstance(v,str) else v

class ExperimentPlanDecisionIn(BaseModel):
 model_config=ConfigDict(extra='forbid')
 action:Literal['request_changes','reject','approve']
 reason:str=Field(min_length=1,max_length=2000)
 @field_validator('reason',mode='before')
 @classmethod
 def trim_reason(cls,v):return v.strip() if isinstance(v,str) else v

class ReportOptionsIn(BaseModel):
 model_config=ConfigDict(extra='forbid')
 include_source_links:bool=True
 include_notes:bool=False
 include_relationships:bool=True
 include_configurations:bool=True
 include_metrics:bool=True
 include_limitations:bool=True
