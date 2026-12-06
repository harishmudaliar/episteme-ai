"""Persist graph canvas positions and constrain node/edge types."""
from alembic import op
import sqlalchemy as sa
revision='0003_graph_positions_types';down_revision='0002_sessions_roles';branch_labels=None;depends_on=None

NODE_TYPES="'question','note','topic','method','paper','dataset','webpage','code','suggestion','run','result'"
EDGE_TYPES="'related','grounded_by','evaluated_on','suggests','tested_by','produced','supports','uses','cites','answers','derived_from','contradicts','implements','measures'"

def upgrade():
 op.add_column('entities',sa.Column('position_x',sa.Float(),nullable=True))
 op.add_column('entities',sa.Column('position_y',sa.Float(),nullable=True))
 op.execute("UPDATE edges SET relation=lower(replace(trim(relation),' ','_'))")
 op.execute("UPDATE edges SET relation='suggests' WHERE relation='suggested'")
 with op.batch_alter_table('entities') as batch:
  batch.create_check_constraint('ck_entity_graph_node_type',f'type in ({NODE_TYPES})')
 with op.batch_alter_table('edges') as batch:
  batch.create_check_constraint('ck_edge_relation_type',f'relation in ({EDGE_TYPES})')

def downgrade():
 with op.batch_alter_table('edges') as batch:batch.drop_constraint('ck_edge_relation_type',type_='check')
 with op.batch_alter_table('entities') as batch:batch.drop_constraint('ck_entity_graph_node_type',type_='check')
 op.drop_column('entities','position_y');op.drop_column('entities','position_x')
