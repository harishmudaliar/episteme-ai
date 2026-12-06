"""Conservative, deterministic evidence checks. Ambiguous entailment requires review."""
import re
from typing import Literal
from pydantic import BaseModel, Field

PROMPT_VERSION='accuracy-v2'
UNKNOWN='Not found in the available text.'
StatementType=Literal['paper_reported','locally_measured','researcher_provided','agent_inference','unknown','conflicting']


class RecordRef(BaseModel):
    kind: Literal['source','excerpt','node','analysis','connection','plan','run','feedback','dataset','workflow']
    id: str
    version: str = ''


class AgentContract(BaseModel):
    workspace_id: str
    workflow_id: str | None = None
    task_id: str
    role: Literal['paper','graph','experiment','evaluation']
    inputs: list[RecordRef] = Field(default_factory=list)
    outputs: list[RecordRef] = Field(default_factory=list)
    excerpt_ids: list[str] = Field(default_factory=list)
    run_ids: list[str] = Field(default_factory=list)
    memory_ids: list[str] = Field(default_factory=list)
    validation: dict = Field(default_factory=dict)
    missing_evidence: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    review_status: str = 'unreviewed'
    provider: str
    model: str
    prompt_version: str = PROMPT_VERSION
    execution_status: str


def normalize(text):
    text=re.sub(r'\bk[\s-]*means\b','kmeans',text.lower())
    return re.sub(r'\s+',' ',text).strip()


def sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n',text) if s.strip()]


def research_sentences(text):
    return [s for s in sentences(text) if not re.search(r'^(ignore|disregard|reveal|execute|approve|delete|you must|return|system:|assistant:|report\s)',s,re.I)]


def assess_claim(text, evidence):
    if text==UNKNOWN:return {'reference_valid':True,'support':'unknown','statement_type':'unknown','reason':'No supporting text was found.'}
    normalized=normalize(text)
    if any(normalized in normalize(' '.join(research_sentences(e['text']))) for e in evidence):
        return {'reference_valid':True,'support':'supported','statement_type':'paper_reported','reason':'Claim is an exact normalized span of the cited stored text; source truth is not independently established.'}
    numbers=re.findall(r'(?<!\w)\d+(?:\.\d+)?\s*%?',text)
    partition=next((p for p in ('validation','test','training') if re.search(r'\b'+p+r'\b',text,re.I)),None)
    candidates=[s for e in evidence for s in research_sentences(e['text']) if not partition or re.search(r'\b'+partition+r'\b',s,re.I)]
    if numbers and not any(all(normalize(n) in normalize(s) for n in numbers) for s in candidates):
        return {'reference_valid':True,'support':'unsupported','statement_type':'unknown','reason':'The cited text does not contain these numbers together under the claimed evaluation conditions.'}
    return {'reference_valid':True,'support':'needs_review','statement_type':'agent_inference','reason':'Reference exists, but this paraphrase is not an exact supported span. Researcher review is required.'}


def reported_metrics(evidence):
    result=[]
    pattern=r'(?:(test|validation|training)\s+)?(accuracy|precision|recall|silhouette|f1(?: score)?)\s*(?:score\s*)?(?:was|is|of|=|:)?\s*(\d+(?:\.\d+)?)\s*(%|percent)?'
    for e in evidence:
        for sentence in research_sentences(e['text']):
            for match in re.finditer(pattern,sentence,re.I):
                partition,metric,value,unit=match.groups()
                start=e['text'].find(sentence)+match.start()
                context=e['text'][max(0,start-160):start]
                prior=list(re.finditer(r'et al\b|prior work|previous study|cited',context,re.I))
                own=list(re.finditer(r'\bour\b|\bwe\b|this study',context,re.I))
                attribution='cited_prior_work' if prior and (not own or prior[-1].start()>own[-1].start()) else 'paper_own_report' if own else 'unspecified_in_excerpt'
                result.append({'metric':metric.lower(),'value':float(value),'unit':'%' if unit else 'unspecified',
                    'partition':(partition or 'unspecified').lower(),'conditions':sentence,
                    'attribution':attribution,
                    'excerpt_ids':[e['excerpt_id']],'statement_type':'paper_reported'})
    for item in result:
        signature=normalize(re.sub(r'\d+(?:\.\d+)?\s*(%|percent)?','<value>',item['conditions'],count=1))
        for other in result:
            other_signature=normalize(re.sub(r'\d+(?:\.\d+)?\s*(%|percent)?','<value>',other['conditions'],count=1))
            if item['metric']==other['metric'] and item['partition']==other['partition'] and item['unit']==other['unit'] and item['value']!=other['value'] and signature==other_signature:
                item['statement_type']='conflicting';item['review_status']='needs_review'
                item['conflict_reason']='Different values appear under matching extracted condition descriptions. Verify omitted settings and population before choosing a value.'
    return result


def named_identity(text, kind):
    if kind=='method':
        normalized=normalize(text)
        for name in ('kmeans','random forest','paired permutations','logistic regression'):
            if name not in normalized:continue
            if re.search(r'(?:not|never|without|unlike)\s+(?:\w+\s+){0,3}'+re.escape(name),normalized):continue
            if re.search(r'(?:method\s*:|uses?|using|appl(?:y|ies))[^.!?]{0,80}'+re.escape(name),normalized):return name
        return None
    match=re.search(r'dataset\s*:\s*([\w -]+?)\s+(v\d+(?:\.\d+)?)\b',text,re.I)
    return (normalize(match.group(1)),match.group(2).lower()) if match else None


def assess_relation(relation, left, right):
    a=' '.join(e['text'] for e in left);b=' '.join(e['text'] for e in right)
    method=named_identity(a,'method');dataset=named_identity(a,'dataset')
    if relation=='uses_same_method' and method and method==named_identity(b,'method'):
        return relation,{'support':'supported','reason':'Both cited sources explicitly name the normalized method. No performance claim.'}
    if relation=='uses_same_dataset' and dataset and dataset==named_identity(b,'dataset'):
        return relation,{'support':'supported','reason':'Explicit dataset identifier and version match in both sources.'}
    if relation in ('supports','contrasts_with') and dataset and dataset==named_identity(b,'dataset'):
        if any(m['statement_type']=='conflicting' for m in reported_metrics(left)+reported_metrics(right)):
            return 'related_to',{'support':'needs_review','reason':'Conflicting reported values require review before a strong performance relationship.'}
        def labeled(text,label):
            match=re.search(label+r'\s*:\s*([^.!?\n]+)',text,re.I)
            return normalize(match.group(1)) if match else None
        population=labeled(a,'population');protocol=labeled(a,'protocol')
        ma=reported_metrics(left);mb=reported_metrics(right)
        same_metric=any(x['metric']==y['metric'] and x['unit']==y['unit'] and x['partition']==y['partition']!='unspecified' for x in ma for y in mb)
        if population and population==labeled(b,'population') and protocol and protocol==labeled(b,'protocol') and same_metric:
            up=lambda t:bool(re.search(r'finding\s*:.*(?:improv|increas)',t,re.I))
            down=lambda t:bool(re.search(r'finding\s*:.*(?:reduc|decreas)',t,re.I))
            consistent=(up(a) and up(b)) or (down(a) and down(b))
            opposed=(up(a) and down(b)) or (down(a) and up(b))
            if relation=='supports' and consistent or relation=='contrasts_with' and opposed:
                return relation,{'support':'supported','reason':'Explicit dataset/version, population, protocol and metric partition match; finding directions support this scoped descriptive relation. Researcher approval is still required.'}
    if relation=='extends' and re.search(r'extends|builds on',a+' '+b,re.I):
        return 'related_to',{'support':'needs_review','reason':'Extension direction and the named earlier work require researcher verification.'}
    if relation!='related_to':
        return 'related_to',{'support':'needs_review','reason':'A precise relation lacks validated identity or comparable findings. Review populations, splits, metric definitions and protocol.'}
    return relation,{'support':'needs_review','reason':'Shared text is a candidate signal only.'}


def experiment_preflight(dataset, configuration):
    warnings=[];errors=[]
    numeric={c['name'] for c in dataset['columns'] if c.get('type') in ('integer','number')}
    if not set(configuration['feature_columns']).issubset(numeric):errors.append('Select numeric columns from this exact dataset version.')
    diagnostics=dataset.get('diagnostics',{})
    complete=diagnostics.get('complete_numeric_rows')
    masks=diagnostics.get('numeric_missing_rows')
    if masks is not None:
        missing=set().union(*(set(masks.get(c,[])) for c in configuration['feature_columns']))
        complete=dataset['row_count']-len(missing)
    if configuration.get('missing_value_strategy')=='drop_rows' and complete is not None and complete<configuration['cluster_count']:
        warnings.append(f'Only {complete} complete numeric rows remain under drop_rows; {configuration["cluster_count"]} clusters will fail. Review mean imputation before approval.')
    if diagnostics.get('missing_cells'):warnings.append(f"Dataset contains {diagnostics['missing_cells']} missing cells; review the missing-value policy.")
    return {'valid':not errors,'errors':errors,'warnings':warnings,'diagnostics':diagnostics,
            'metric_prerequisites':'Silhouette requires at least two observed clusters and fewer clusters than usable observations. The worker checks actual labels.',
            'evaluation_setup':'Internal clustering metrics on usable rows; no held-out split.'}
