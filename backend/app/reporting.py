"""Build selected-field Markdown reports from saved workspace records."""
import html
import json
import re
from urllib.parse import quote, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Edge, Entity, ExperimentPlan, ExperimentRun, Source, Workspace


def _text(value: object) -> str:
    escaped = html.escape(str(value if value is not None else '').replace('\r', ' ').replace('\n', ' '), quote=False)
    escaped = re.sub(r'([\\`*_{}\[\]()#+!|>~])', r'\\\1', escaped)
    return re.sub(r'^([-+])', r'\\\1', escaped)


def _inline_code(value: object) -> str:
    text = str(value if value is not None else '').replace('\r', ' ').replace('\n', ' ')
    longest = max((len(match.group(0)) for match in re.finditer(r'`+', text)), default=0)
    fence = '`' * (longest + 1)
    padding = ' ' if text.startswith(('`', ' ')) or text.endswith(('`', ' ')) else ''
    return f'{fence}{padding}{text}{padding}{fence}'


def _safe_source_url(url: str, doi: str) -> str | None:
    candidate = (url or '').strip()
    if not candidate and doi.strip():
        candidate = f'https://doi.org/{doi.strip()}'
    parsed = urlsplit(candidate)
    if parsed.scheme not in {'http', 'https'} or not parsed.netloc or parsed.username or parsed.password:
        return None
    return quote(candidate, safe=':/?&=#%')


def _json_fence(value: object) -> list[str]:
    serialized = json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2)
    longest = max((len(match.group(0)) for match in re.finditer(r'`+', serialized)), default=0)
    fence = '`' * max(3, longest + 1)
    return [f'{fence}json', serialized, fence]


def build_report_markdown(db: Session, workspace: Workspace, options: dict) -> str:
    lines = [
        f'# {_text(workspace.name)} — Research report',
        '',
        'Generated from saved workspace records.',
        '',
    ]

    entities = db.execute(
        select(Entity.id, Entity.type, Entity.title).where(Entity.workspace_id == workspace.id)
    ).all()
    entity_by_id = {row.id: row for row in entities}

    if options['include_source_links']:
        sources = db.execute(
            select(Source.entity_id, Source.url, Source.doi)
            .where(Source.workspace_id == workspace.id)
            .order_by(Source.created_at, Source.id)
        ).all()
        lines.extend(['## Source links', ''])
        found_link = False
        for source in sources:
            entity = entity_by_id.get(source.entity_id)
            if not entity:
                continue
            safe_url = _safe_source_url(source.url or '', source.doi or '')
            if not safe_url:
                continue
            lines.append(f'- [{_text(entity.title)}](<{safe_url}>)')
            found_link = True
        if not found_link:
            lines.append('No shareable source links are recorded.')
        lines.append('')

    if options['include_notes']:
        notes = db.execute(
            select(Entity.title, Entity.content)
            .where(Entity.workspace_id == workspace.id, Entity.type == 'note')
            .order_by(Entity.created_at, Entity.id)
        ).all()
        source_notes = db.execute(
            select(Source.entity_id, Source.notes)
            .where(Source.workspace_id == workspace.id, Source.notes != '')
            .order_by(Source.created_at, Source.id)
        ).all()
        lines.extend(['## Notes', ''])
        if not notes and not source_notes:
            lines.append('No researcher notes are recorded.')
        for note in notes:
            lines.extend([f'### {_text(note.title)}', ''])
            lines.extend(f'> {_text(part)}' for part in (note.content or '').splitlines() or [''])
            lines.append('')
        for source_note in source_notes:
            entity = entity_by_id.get(source_note.entity_id)
            if not entity:
                continue
            lines.extend([f'### {_text(entity.title)} — source note', ''])
            lines.extend(f'> {_text(part)}' for part in source_note.notes.splitlines())
            lines.append('')

    if options['include_relationships']:
        relationships = db.execute(
            select(Edge.source_id, Edge.target_id, Edge.relation)
            .where(Edge.workspace_id == workspace.id)
            .order_by(Edge.source_id, Edge.target_id, Edge.id)
        ).all()
        lines.extend(['## Accepted relationships', ''])
        valid = [
            row for row in relationships
            if row.source_id in entity_by_id and row.target_id in entity_by_id
        ]
        if not valid:
            lines.append('No accepted relationships are recorded.')
        for edge in valid:
            source = entity_by_id[edge.source_id]
            target = entity_by_id[edge.target_id]
            lines.append(
                f'- {_text(source.title)} — **{_text(edge.relation.replace("_", " "))}** → '
                f'{_text(target.title)}'
            )
        lines.append('')

    if options['include_configurations']:
        plans = db.execute(
            select(
                ExperimentPlan.id,
                ExperimentPlan.question_id,
                ExperimentPlan.revision,
                ExperimentPlan.dataset_snapshot,
                ExperimentPlan.configuration,
                ExperimentPlan.status,
            )
            .where(ExperimentPlan.workspace_id == workspace.id)
            .order_by(ExperimentPlan.created_at, ExperimentPlan.id)
        ).all()
        lines.extend(['## Saved experiment plan configurations', ''])
        if not plans:
            lines.append('No experiment plan configurations are recorded.')
        for plan in plans:
            question = entity_by_id.get(plan.question_id)
            snapshot = plan.dataset_snapshot or {}
            dataset_version_id = snapshot.get('dataset_version_id') or snapshot.get('id') or 'not recorded'
            lines.extend([
                f'### Plan {_inline_code(plan.id)} · revision {plan.revision}',
                '',
                f'- Question: {_text(question.title if question else "Deleted question")}',
                f'- Status: {_text(plan.status)}',
                f'- Dataset version ID: {_inline_code(dataset_version_id)}',
                f'- Dataset fingerprint: {_inline_code(snapshot.get("fingerprint") or "not recorded")}',
                '',
            ])
            lines.extend(_json_fence(plan.configuration or {}))
            lines.append('')

    include_run_details = any(
        options[name]
        for name in ('include_configurations', 'include_metrics', 'include_limitations')
    )
    if include_run_details:
        runs = db.execute(
            select(
                ExperimentRun.id,
                ExperimentRun.plan_id,
                ExperimentRun.status,
                ExperimentRun.approved_configuration,
                ExperimentRun.dataset_snapshot,
                ExperimentRun.result,
            )
            .where(ExperimentRun.workspace_id == workspace.id)
            .order_by(ExperimentRun.created_at, ExperimentRun.id)
        ).all()
        lines.extend(['## Experiment runs and results', ''])
        if not runs:
            lines.append('No experiment runs are recorded.')
            lines.append('')
        for run in runs:
            plan = db.get(ExperimentPlan, run.plan_id)
            snapshot = run.dataset_snapshot or {}
            result = run.result or {}
            dataset_version_id = snapshot.get('dataset_version_id') or snapshot.get('id') or 'not recorded'
            question = entity_by_id.get(plan.question_id) if plan else None
            lines.extend([
                f'### Run {_inline_code(run.id)}',
                '',
                f'- Plan ID: {_inline_code(run.plan_id)}',
                f'- Question: {_text(question.title if question else "Deleted question")}',
                f'- Status: {_text(run.status)}',
                f'- Dataset version ID: {_inline_code(dataset_version_id)}',
                f'- Dataset fingerprint: {_inline_code(snapshot.get("fingerprint") or "not recorded")}',
            ])
            if options['include_configurations']:
                lines.extend(['', '**Approved configuration**', ''])
                lines.extend(_json_fence(run.approved_configuration or {}))
            if options['include_metrics']:
                lines.extend(['', '**Recorded metrics**', ''])
                metrics = result.get('metrics') if isinstance(result, dict) else None
                if run.status != 'succeeded' or not isinstance(metrics, dict) or not metrics:
                    lines.append('No successful metric results are recorded for this run.')
                else:
                    for metric_name, metric in metrics.items():
                        if not isinstance(metric, dict):
                            continue
                        if metric.get('available') and metric.get('value') is not None:
                            lines.append(f'- {_text(metric_name)}: {_inline_code(metric["value"])}')
                        else:
                            lines.append(f'- {_text(metric_name)}: unavailable')
                lines.append('')
            if options['include_limitations']:
                lines.extend(['', '**Limitations**', ''])
                reasons = []
                metrics = result.get('metrics') if isinstance(result, dict) else None
                if isinstance(metrics, dict):
                    reasons = [
                        f'{name}: {metric.get("reason")}'
                        for name, metric in metrics.items()
                        if isinstance(metric, dict) and not metric.get('available') and metric.get('reason')
                    ]
                if reasons:
                    lines.extend(f'- {_text(reason)}' for reason in reasons)
                lines.append('- Clustering metrics describe this saved run and do not establish causal effects.')
                lines.append('')
            lines.append('')

    if options['include_limitations']:
        lines.extend([
            '## Report scope limitations',
            '',
            '- Raw uploads, private excerpts, and execution logs are excluded.',
            '- Only fields selected for this report are included.',
            '',
        ])

    return '\n'.join(lines).rstrip() + '\n'
