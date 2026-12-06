"""Persist paper analysis, key points, and reviewed evidence connections."""
from alembic import op
import sqlalchemy as sa

revision='0012_paper_evidence'
down_revision='0011_research_chat'
branch_labels=None
depends_on=None
OLD="'related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures'"


def upgrade():
    op.create_table('paper_identities',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id'),nullable=False),
        sa.Column('source_id',sa.String(36),sa.ForeignKey('sources.id',ondelete='CASCADE'),nullable=False),
        sa.Column('kind',sa.String(20),nullable=False),sa.Column('value',sa.String(500),nullable=False),
        sa.UniqueConstraint('workspace_id','kind','value',name='uq_paper_identity'))
    op.create_index('ix_paper_identities_workspace_id','paper_identities',['workspace_id'])
    # Register the oldest matching source without deleting/merging pre-existing duplicates.
    if not op.get_context().as_sql:
        import uuid
        from app.paper_metadata import normalize_doi
        seen=set()
        for row in op.get_bind().execute(sa.text("SELECT id,workspace_id,doi,fingerprint,kind FROM sources ORDER BY created_at,id")).mappings():
            if row['kind'] not in ('pdf','paper'):continue
            identities=[]
            if row['doi']:
                try:identities.append(('doi',normalize_doi(row['doi'])))
                except ValueError:pass
            if row['fingerprint']:identities.append(('pdf',row['fingerprint']))
            for kind,value in identities:
                key=(row['workspace_id'],kind,value)
                if key in seen:continue
                seen.add(key)
                op.get_bind().execute(sa.text('INSERT INTO paper_identities (id,workspace_id,source_id,kind,value) VALUES (:id,:wid,:sid,:kind,:value)'),
                    dict(id=str(uuid.uuid4()),wid=row['workspace_id'],sid=row['id'],kind=kind,value=value))
    op.add_column('sources',sa.Column('abstract',sa.Text(),nullable=False,server_default=''))
    op.add_column('sources',sa.Column('metadata_origin',sa.String(30),nullable=False,server_default='manual'))
    op.add_column('sources',sa.Column('ingestion_progress',sa.Integer(),nullable=False,server_default='0'))
    op.add_column('source_passages',sa.Column('section',sa.String(120),nullable=False,server_default=''))
    with op.batch_alter_table('edges') as batch:
        batch.add_column(sa.Column('evidence_json',sa.JSON(),nullable=False,server_default='{}'))
        batch.drop_constraint('ck_edge_relation_type',type_='check')
        batch.create_check_constraint('ck_edge_relation_type',f"relation in ({OLD},'contrasts_with','uses_same_method','extends','related_to')")
    op.create_table('paper_analyses',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id'),nullable=False),
        sa.Column('source_id',sa.String(36),sa.ForeignKey('sources.id',ondelete='CASCADE'),nullable=False),
        sa.Column('created_by',sa.String(36),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('job_id',sa.String(36),nullable=True),sa.Column('mode',sa.String(24),nullable=False),
        sa.Column('input_json',sa.JSON(),nullable=False),sa.Column('result',sa.JSON(),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('provider',sa.String(40),nullable=False),
        sa.Column('error',sa.Text(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('source_id','input_hash',name='uq_paper_analysis_input'))
    op.create_index('uq_paper_analysis_active','paper_analyses',['source_id'],unique=True,
        postgresql_where=sa.text("status IN ('pending','analyzing')"),sqlite_where=sa.text("status IN ('pending','analyzing')"))
    op.create_table('paper_points',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('analysis_id',sa.String(36),sa.ForeignKey('paper_analyses.id',ondelete='CASCADE'),nullable=False),
        sa.Column('title',sa.String(300),nullable=False),sa.Column('type',sa.String(40),nullable=False),
        sa.Column('explanation',sa.Text(),nullable=False),sa.Column('citations',sa.JSON(),nullable=False),
        sa.Column('node_id',sa.String(36),nullable=True))
    op.create_table('paper_connection_runs',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('workspace_id',sa.String(36),sa.ForeignKey('workspaces.id'),nullable=False),
        sa.Column('created_by',sa.String(36),sa.ForeignKey('users.id'),nullable=False),
        sa.Column('input_hash',sa.String(64),nullable=False),sa.Column('job_id',sa.String(36),nullable=True),sa.Column('source_ids',sa.JSON(),nullable=False),
        sa.Column('input_json',sa.JSON(),nullable=False),sa.Column('status',sa.String(20),nullable=False),
        sa.Column('provider',sa.String(40),nullable=False),sa.Column('error',sa.Text(),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint('workspace_id','input_hash',name='uq_paper_connection_input'))
    op.create_table('paper_connections',sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('run_id',sa.String(36),sa.ForeignKey('paper_connection_runs.id',ondelete='CASCADE'),nullable=False),
        sa.Column('source_id',sa.String(36),sa.ForeignKey('entities.id',ondelete='CASCADE'),nullable=False),
        sa.Column('target_id',sa.String(36),sa.ForeignKey('entities.id',ondelete='CASCADE'),nullable=False),
        sa.Column('relation',sa.String(40),nullable=False),sa.Column('explanation',sa.Text(),nullable=False),
        sa.Column('context',sa.Text(),nullable=False),sa.Column('citations',sa.JSON(),nullable=False),
        sa.Column('status',sa.String(20),nullable=False),sa.Column('decisions',sa.JSON(),nullable=False),
        sa.Column('edge_id',sa.String(36),nullable=True))
    for table,cols in [('paper_analyses',['workspace_id','source_id']),('paper_points',['analysis_id']),
                       ('paper_connection_runs',['workspace_id']),('paper_connections',['run_id'])]:
        for col in cols:op.create_index(f'ix_{table}_{col}',table,[col])


def downgrade():
    for table in ['paper_connections','paper_connection_runs','paper_points','paper_analyses','paper_identities']:op.drop_table(table)
    # Preserve meaningful edge data: an operator must resolve new relation types before downgrading.
    with op.batch_alter_table('edges') as batch:
        batch.drop_constraint('ck_edge_relation_type',type_='check')
        batch.create_check_constraint('ck_edge_relation_type',f'relation in ({OLD})')
        batch.drop_column('evidence_json')
    op.drop_column('source_passages','section')
    for col in ['ingestion_progress','metadata_origin','abstract']:op.drop_column('sources',col)
