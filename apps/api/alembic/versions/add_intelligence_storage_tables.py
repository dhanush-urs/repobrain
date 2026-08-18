"""add intelligence storage tables

Revision ID: add_intelligence_storage
Revises: 
Create Date: 2026-07-17

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_intelligence_storage'
down_revision = None  # Will be set after checking latest migration
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create intelligence_symbol_nodes table
    op.create_table(
        'intelligence_symbol_nodes',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('node_id', sa.String(255), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('qualified_name', sa.Text(), nullable=False),
        sa.Column('type', sa.String(50), nullable=False),
        sa.Column('language', sa.String(50), nullable=False),
        sa.Column('file_path', sa.Text(), nullable=False),
        sa.Column('line_start', sa.Integer(), nullable=False),
        sa.Column('line_end', sa.Integer(), nullable=False),
        sa.Column('signature', sa.Text(), nullable=True),
        sa.Column('documentation', sa.Text(), nullable=True),
        sa.Column('visibility', sa.String(20), nullable=False, server_default='public'),
        sa.Column('annotations', sa.Text(), nullable=True),
        sa.Column('framework', sa.String(100), nullable=True),
        sa.Column('extra_data', sa.Text(), nullable=True),
        sa.Column('intelligence_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_symbol_nodes_repository_id', 'intelligence_symbol_nodes', ['repository_id'])
    op.create_index('ix_intelligence_symbol_nodes_node_id', 'intelligence_symbol_nodes', ['node_id'])
    op.create_index('ix_intelligence_symbol_nodes_type', 'intelligence_symbol_nodes', ['type'])
    op.create_index('ix_symbol_node_repo_version', 'intelligence_symbol_nodes', ['repository_id', 'intelligence_version'])
    op.create_index('ix_symbol_node_type_repo', 'intelligence_symbol_nodes', ['type', 'repository_id'])

    # Create intelligence_symbol_edges table
    op.create_table(
        'intelligence_symbol_edges',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('source_id', sa.String(255), nullable=False),
        sa.Column('target_id', sa.String(255), nullable=False),
        sa.Column('edge_type', sa.String(50), nullable=False),
        sa.Column('extra_data', sa.Text(), nullable=True),
        sa.Column('confidence', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('intelligence_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_symbol_edges_repository_id', 'intelligence_symbol_edges', ['repository_id'])
    op.create_index('ix_intelligence_symbol_edges_source_id', 'intelligence_symbol_edges', ['source_id'])
    op.create_index('ix_intelligence_symbol_edges_target_id', 'intelligence_symbol_edges', ['target_id'])
    op.create_index('ix_intelligence_symbol_edges_edge_type', 'intelligence_symbol_edges', ['edge_type'])
    op.create_index('ix_symbol_edge_repo_version', 'intelligence_symbol_edges', ['repository_id', 'intelligence_version'])
    op.create_index('ix_symbol_edge_source_target', 'intelligence_symbol_edges', ['source_id', 'target_id'])
    op.create_index('ix_symbol_edge_type_repo', 'intelligence_symbol_edges', ['edge_type', 'repository_id'])

    # Create intelligence_workflows table
    op.create_table(
        'intelligence_workflows',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('workflow_id', sa.String(255), nullable=False),
        sa.Column('name', sa.String(255), nullable=False),
        sa.Column('workflow_type', sa.String(50), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('entry_point', sa.String(255), nullable=False),
        sa.Column('exit_points', sa.Text(), nullable=True),
        sa.Column('confidence', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('evidence', sa.Text(), nullable=True),
        sa.Column('extra_data', sa.Text(), nullable=True),
        sa.Column('intelligence_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_workflows_repository_id', 'intelligence_workflows', ['repository_id'])
    op.create_index('ix_intelligence_workflows_workflow_id', 'intelligence_workflows', ['workflow_id'])
    op.create_index('ix_intelligence_workflows_workflow_type', 'intelligence_workflows', ['workflow_type'])
    op.create_index('ix_workflow_repo_version', 'intelligence_workflows', ['repository_id', 'intelligence_version'])
    op.create_index('ix_workflow_type_repo', 'intelligence_workflows', ['workflow_type', 'repository_id'])

    # Create intelligence_workflow_steps table
    op.create_table(
        'intelligence_workflow_steps',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('workflow_id', sa.String(36), nullable=False),
        sa.Column('symbol_id', sa.String(255), nullable=False),
        sa.Column('symbol_name', sa.String(255), nullable=False),
        sa.Column('symbol_type', sa.String(50), nullable=False),
        sa.Column('file_path', sa.Text(), nullable=False),
        sa.Column('line_number', sa.Integer(), nullable=False),
        sa.Column('step_type', sa.String(50), nullable=False),
        sa.Column('step_order', sa.Integer(), nullable=False),
        sa.Column('extra_data', sa.Text(), nullable=True),
        sa.Column('intelligence_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['workflow_id'], ['intelligence_workflows.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_workflow_steps_repository_id', 'intelligence_workflow_steps', ['repository_id'])
    op.create_index('ix_intelligence_workflow_steps_workflow_id', 'intelligence_workflow_steps', ['workflow_id'])
    op.create_index('ix_workflow_step_repo_version', 'intelligence_workflow_steps', ['repository_id', 'intelligence_version'])
    op.create_index('ix_workflow_step_workflow_order', 'intelligence_workflow_steps', ['workflow_id', 'step_order'])

    # Create intelligence_brain_summaries table
    op.create_table(
        'intelligence_brain_summaries',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('summary_type', sa.String(50), nullable=False),
        sa.Column('summary_data', sa.Text(), nullable=False),
        sa.Column('confidence', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('evidence', sa.Text(), nullable=True),
        sa.Column('intelligence_version', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_brain_summaries_repository_id', 'intelligence_brain_summaries', ['repository_id'])
    op.create_index('ix_intelligence_brain_summaries_summary_type', 'intelligence_brain_summaries', ['summary_type'])
    op.create_index('ix_brain_summary_repo_version', 'intelligence_brain_summaries', ['repository_id', 'intelligence_version'])
    op.create_index('ix_brain_summary_type_repo', 'intelligence_brain_summaries', ['summary_type', 'repository_id'])
    op.create_index('ix_brain_summary_unique', 'intelligence_brain_summaries', ['repository_id', 'summary_type', 'intelligence_version'], unique=True)

    # Create intelligence_versions table
    op.create_table(
        'intelligence_versions',
        sa.Column('id', sa.String(36), nullable=False),
        sa.Column('repository_id', sa.String(36), nullable=False),
        sa.Column('version_number', sa.Integer(), nullable=False),
        sa.Column('is_active', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('indexing_duration_seconds', sa.Integer(), nullable=False),
        sa.Column('total_size_bytes', sa.Integer(), nullable=False),
        sa.Column('components_stored', sa.String(255), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['repository_id'], ['repositories.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_intelligence_versions_repository_id', 'intelligence_versions', ['repository_id'])
    op.create_index('ix_intelligence_version_repo', 'intelligence_versions', ['repository_id', 'version_number'], unique=True)
    op.create_index('ix_intelligence_version_active', 'intelligence_versions', ['repository_id', 'is_active'])


def downgrade() -> None:
    # Drop tables in reverse order
    op.drop_index('ix_intelligence_version_active', 'intelligence_versions')
    op.drop_index('ix_intelligence_version_repo', 'intelligence_versions')
    op.drop_index('ix_intelligence_versions_repository_id', 'intelligence_versions')
    op.drop_table('intelligence_versions')

    op.drop_index('ix_brain_summary_unique', 'intelligence_brain_summaries')
    op.drop_index('ix_brain_summary_type_repo', 'intelligence_brain_summaries')
    op.drop_index('ix_brain_summary_repo_version', 'intelligence_brain_summaries')
    op.drop_index('ix_intelligence_brain_summaries_summary_type', 'intelligence_brain_summaries')
    op.drop_index('ix_intelligence_brain_summaries_repository_id', 'intelligence_brain_summaries')
    op.drop_table('intelligence_brain_summaries')

    op.drop_index('ix_workflow_step_workflow_order', 'intelligence_workflow_steps')
    op.drop_index('ix_workflow_step_repo_version', 'intelligence_workflow_steps')
    op.drop_index('ix_intelligence_workflow_steps_workflow_id', 'intelligence_workflow_steps')
    op.drop_index('ix_intelligence_workflow_steps_repository_id', 'intelligence_workflow_steps')
    op.drop_table('intelligence_workflow_steps')

    op.drop_index('ix_workflow_type_repo', 'intelligence_workflows')
    op.drop_index('ix_workflow_repo_version', 'intelligence_workflows')
    op.drop_index('ix_intelligence_workflows_workflow_type', 'intelligence_workflows')
    op.drop_index('ix_intelligence_workflows_workflow_id', 'intelligence_workflows')
    op.drop_index('ix_intelligence_workflows_repository_id', 'intelligence_workflows')
    op.drop_table('intelligence_workflows')

    op.drop_index('ix_symbol_edge_type_repo', 'intelligence_symbol_edges')
    op.drop_index('ix_symbol_edge_source_target', 'intelligence_symbol_edges')
    op.drop_index('ix_symbol_edge_repo_version', 'intelligence_symbol_edges')
    op.drop_index('ix_intelligence_symbol_edges_edge_type', 'intelligence_symbol_edges')
    op.drop_index('ix_intelligence_symbol_edges_target_id', 'intelligence_symbol_edges')
    op.drop_index('ix_intelligence_symbol_edges_source_id', 'intelligence_symbol_edges')
    op.drop_index('ix_intelligence_symbol_edges_repository_id', 'intelligence_symbol_edges')
    op.drop_table('intelligence_symbol_edges')

    op.drop_index('ix_symbol_node_type_repo', 'intelligence_symbol_nodes')
    op.drop_index('ix_symbol_node_repo_version', 'intelligence_symbol_nodes')
    op.drop_index('ix_intelligence_symbol_nodes_type', 'intelligence_symbol_nodes')
    op.drop_index('ix_intelligence_symbol_nodes_node_id', 'intelligence_symbol_nodes')
    op.drop_index('ix_intelligence_symbol_nodes_repository_id', 'intelligence_symbol_nodes')
    op.drop_table('intelligence_symbol_nodes')
